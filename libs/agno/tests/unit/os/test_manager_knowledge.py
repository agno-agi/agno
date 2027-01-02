"""Knowledge management on the real AgentOS background route, without model or network calls."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.job_queue.store import InMemoryQueueStore
from agno.knowledge import IngestionReport, Knowledge
from agno.os import AgentOS, OSManager, QueueConfig
from agno.os.authz import Authorization
from agno.os.authz.provider import AuthorizationContext
from agno.os.authz.scope_provider import ScopeAuthorizationProvider
from agno.os.job_queue import QueueWorker, queue_lifespan
from agno.os.manager.background_runs import BackgroundRunTools
from agno.os.manager.knowledge import _Request, _validate_discovery
from agno.run import RunContext
from agno.run.authorization import RunAuthorization, authorization_scope
from agno.tools.knowledge import KnowledgeManagementTools

MODEL = "openai:gpt-5.6-luna"


def _manager(enabled=True):
    return OSManager(model=MODEL, manage_knowledge=enabled, access_docs=False, report_finished_work=False)


def _tools(server, cls=KnowledgeManagementTools):
    return next(t for t in server.manager.tools if isinstance(t, cls))


def test_removed_knowledge_keyword_explains_search_and_management(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    with pytest.raises(TypeError, match="search_knowledge_content.*manage_knowledge=True"):
        OSManager(knowledge=kb)
    search = KnowledgeManagementTools(knowledge=kb, include_tools=["search_knowledge_content"])
    config = _manager(False)
    config.tools = [search]
    server = AgentOS(db=db, manager=config, telemetry=False)
    assert set(_tools(server).functions) == set(search.async_functions) == {"search_knowledge_content"}
    assert not search.instructions
    assert not server._workflows
    with pytest.raises(TypeError, match="manage_knowledge must be a bool"):
        OSManager(manage_knowledge="yes")


def test_management_cannot_shadow_a_published_workflow(tmp_path):
    from agno.workflow import Step, Workflow

    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    stored = Workflow(name="Manage Knowledge", steps=[Step(name="Review", agent=Agent(name="Reviewer", model=MODEL))])
    assert stored.save(db=db) == 1
    assert stored.id == "manage-knowledge"
    config = _manager(False)
    server = AgentOS(db=db, manager=config, telemetry=False)
    app = server.get_app()
    config.manage_knowledge = True
    with pytest.raises(ValueError, match="manage-knowledge.*already in use"):
        server.resync(app)
    assert not server.workflows
    with pytest.raises(ValueError, match="manage-knowledge.*already in use"):
        AgentOS(db=db, manager=_manager(), telemetry=False)


def test_resync_updates_knowledge_instructions(tmp_path):
    from agno.os.manager.prompts import MANAGE_KNOWLEDGE, REMEMBER_KNOWLEDGE

    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    config = _manager(False)
    server = AgentOS(db=db, knowledge=[Knowledge(db=db, name="Docs")], manager=config, telemetry=False)
    app = server.get_app()
    for enabled in (True, False):
        config.manage_knowledge = enabled
        server.resync(app)
        prompt = "\n".join(server.manager.instructions())
        assert (MANAGE_KNOWLEDGE in prompt) == enabled
        assert (REMEMBER_KNOWLEDGE in prompt) != enabled


def test_opt_in_and_inventory_resync(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs")
    disabled = AgentOS(db=db, knowledge=[kb], manager=_manager(False), telemetry=False)
    assert not OSManager().manage_knowledge
    assert not any(isinstance(t, KnowledgeManagementTools) for t in disabled.manager.tools)
    assert not disabled._workflows
    server = AgentOS(db=db, agents=[Agent(id="docs", knowledge=kb, model=MODEL)], manager=_manager(), telemetry=False)
    app = server.get_app()
    ctx = RunContext(run_id="r", session_id="s")
    tools = _tools(server)
    assert len(json.loads(tools.list_knowledge_bases(ctx))["knowledge_bases"]) == 1
    server.knowledge = [Knowledge(db=db, name="Website")]
    server.resync(app)
    assert len(json.loads(tools.list_knowledge_bases(ctx))["knowledge_bases"]) == 2
    assert not json.loads(_tools(server).remove_content(ctx, "missing"))["ok"]
    assert sum(isinstance(t, KnowledgeManagementTools) for t in server.manager.tools) == 1


def test_resync_preserves_builtin_workflow_identity(tmp_path):
    from agno.workflow import Workflow

    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    server = AgentOS(db=db, knowledge=[Knowledge(db=db, name="Docs")], manager=_manager(), telemetry=False)
    app = server.get_app()
    original = server._workflows[0]
    server.workflows = []
    server.resync(app)
    assert server._workflows == [original]
    assert not server.registry.workflows
    server.workflows = [Workflow(id="manage-knowledge", name="Application workflow")]
    with pytest.raises(ValueError, match="already in use"):
        server.resync(app)


def test_sync_manager_never_submits_to_a_temporary_loop(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    server = AgentOS(db=db, knowledge=[kb], manager=_manager(), telemetry=False)
    runner = _tools(server, BackgroundRunTools)
    runner.astart_background_run = AsyncMock(return_value='{"started": true}')
    ctx = RunContext(run_id="r", session_id="s")
    assert "asynchronous" in _tools(server).refresh_knowledge(ctx)
    runner.astart_background_run.assert_not_awaited()


def test_custom_tool_cannot_shadow_managed_operations(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    manager = _manager()
    manager.tools = [KnowledgeManagementTools(kb)]
    with pytest.raises(ValueError, match="manage_knowledge"):
        AgentOS(db=db, knowledge=[kb], manager=manager, telemetry=False)


@pytest.mark.asyncio
async def test_manager_denies_unattributed_calls_and_automatic_removal(tmp_path):
    from agno.db.schemas.scheduler import SCHEDULED_RUN_METADATA_KEY

    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs")
    server = AgentOS(
        db=db,
        knowledge=[kb],
        manager=_manager(),
        telemetry=False,
        authorization=Authorization(
            verification_keys=["temporary-secret-for-local-only-mocked-checks"], algorithm="HS256"
        ),
    )
    ctx = RunContext(run_id="r", session_id="s")
    tools = _tools(server)
    with pytest.raises(PermissionError):
        await tools.alist_knowledge_bases(ctx)
    ctx.authorization = RunAuthorization(
        ScopeAuthorizationProvider(), AuthorizationContext(principal_id="alice", scopes=["knowledge:delete"])
    )
    ctx.metadata = {SCHEDULED_RUN_METADATA_KEY: True}
    with pytest.raises(PermissionError, match="scheduled"):
        await tools.aremove_content(ctx, "missing")


@pytest.mark.asyncio
async def test_resync_revokes_manager_access_for_existing_tools_and_queued_jobs(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    kb.arefresh = AsyncMock(return_value=IngestionReport())
    config = _manager()
    server = AgentOS(db=db, knowledge=[kb], manager=config, telemetry=False)
    app = server.get_app()
    tools, workflow = _tools(server), server._workflows[0]
    ctx = RunContext(run_id="test", user_id="alice", session_id="s")
    key = json.loads(await tools.alist_knowledge_bases(ctx))["knowledge_bases"][0]["id"]
    config.manage_knowledge = False
    server.resync(app)
    assert not server._workflows
    assert not any(isinstance(t, KnowledgeManagementTools) for t in server.manager.tools)
    assert not json.loads(await tools.alist_knowledge_bases(ctx)).get("knowledge_bases")
    with pytest.raises(PermissionError, match="disabled"):
        await workflow.arun(input={"knowledge_id": key, "operation": "refresh_knowledge"})
    kb.arefresh.assert_not_awaited()
    config.manage_knowledge = True
    server.resync(app)
    assert server._workflows == [workflow]
    assert json.loads(await _tools(server).alist_knowledge_bases(ctx))["knowledge_bases"][0]["id"] == key


@pytest.mark.asyncio
async def test_disabling_management_settles_queued_work_without_running_it(tmp_path, monkeypatch):
    from agno.os.utils import enter_run_route

    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    kb.arefresh = AsyncMock(return_value=IngestionReport())
    config = _manager()
    queue = QueueConfig(durable=True, db=InMemoryQueueStore(), max_attempts=3)
    server = AgentOS(db=db, knowledge=[kb], manager=config, queue=queue, telemetry=False)
    app = server.get_app()
    server._manager_app = app
    ctx = RunContext(run_id="test", user_id="alice", session_id="s", session_state={})
    runner = _tools(server, BackgroundRunTools)
    # Use the production resolver, but control when the worker claims each job.
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    async with queue_lifespan(app, server):
        worker = app.state.queue_worker
        tools = _tools(server)
        key = json.loads(await tools.alist_knowledge_bases(ctx))["knowledge_bases"][0]["id"]
        receipt = json.loads(await tools.arefresh_knowledge(ctx))
        run_id = receipt["run_id"]
        config.manage_knowledge = False
        server.resync(app)
        refused = await enter_run_route(
            app,
            None,
            "POST",
            "/workflows/manage-knowledge/runs",
            owner="alice",
            form={
                "message": json.dumps({"knowledge_id": key, "operation": "refresh_knowledge"}),
                "background": "true",
                "stream": "false",
            },
        )
        assert refused.status_code == 404
        job = await worker.store.claim_job(worker.worker_id, queue.lock_grace_seconds)
        await worker._execute_claimed(job)
        assert (await worker.store.get_job(run_id))["status"] == "failed"
        result = json.loads(await runner.acheck_background_run(run_id, _agno_run_context=ctx))
        assert result["status"] == "ERROR" and "disabled" in result["content"]
        history = await enter_run_route(
            app,
            None,
            "GET",
            f"/workflows/manage-knowledge/runs/{run_id}",
            owner="alice",
            session_id=receipt["session_id"],
        )
        assert history.status_code == 200 and history.json()["run_id"] == run_id
        kb.arefresh.assert_not_awaited()

        config.manage_knowledge = True
        server.resync(app)
        retry = json.loads(await _tools(server).arefresh_knowledge(ctx))
        assert retry.get("started"), retry
        job = await worker.store.claim_job(worker.worker_id, queue.lock_grace_seconds)
        await worker._execute_claimed(job)
        kb.arefresh.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["partial", "retry", "error"])
async def test_knowledge_job_failure_and_retry(tmp_path, monkeypatch, outcome):
    from agno.os.manager.linked_work import LinkedWork

    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    url = "https://docs.example.org/tools"
    if outcome == "partial":
        kb.arefresh = AsyncMock(return_value=IngestionReport(failed={url: "HTTP 503"}))
    else:
        kb.arefresh = AsyncMock(side_effect=RuntimeError("private driver details"))
    queue = QueueConfig(durable=True, db=InMemoryQueueStore(), max_attempts=1 if outcome == "error" else 3)
    server = AgentOS(db=db, knowledge=[kb], manager=_manager(), queue=queue, telemetry=False)
    app = server.get_app()
    server._manager_app = app
    ctx = RunContext(run_id="test", user_id="alice", session_id="s", session_state={})
    tools, runner = _tools(server), _tools(server, BackgroundRunTools)
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    async with queue_lifespan(app, server):
        worker = app.state.queue_worker
        run_id = json.loads(await tools.arefresh_knowledge(ctx))["run_id"]
        job = await worker.store.claim_job(worker.worker_id, queue.lock_grace_seconds)
        await worker._execute_claimed(job)
        ticket = await worker.store.get_job(run_id)
        result = json.loads(await runner.acheck_background_run(run_id, _agno_run_context=ctx))
        assert "private driver details" not in str(result)
        if outcome == "retry":
            assert ticket["status"] == "queued"
            assert result["status"] == "PENDING" and "content" not in result
            assert json.loads(runner.check_background_run(run_id, _agno_run_context=ctx))["status"] == "PENDING"
            work = LinkedWork(queue_worker=lambda: worker, run_db=runner._run_stores)
            assert "queued" in await work.aread(ctx)
            assert "still has background run" in await tools.arefresh_knowledge(ctx)
            stopped = json.loads(await runner.astop_background_run(run_id, _agno_run_context=ctx))
            assert stopped["status"] == "CANCELLED"
            assert (await worker.store.get_job(run_id))["status"] == "cancelled"
        else:
            assert ticket["status"] == "failed" and result["status"] == "ERROR"
            if outcome == "partial":
                assert "HTTP 503" in result["content"] and url in result["content"]
            else:
                assert "RuntimeError" in result["content"]
        assert json.loads(await tools.arefresh_knowledge(ctx)).get("started")
        kb.arefresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_refused_background_submission_does_not_spend_budget(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    server = AgentOS(db=db, knowledge=[kb], manager=_manager(), telemetry=False)
    tools = _tools(server)
    runner = _tools(server, BackgroundRunTools)
    runner.astart_background_run = AsyncMock(
        side_effect=['{"error": "already running"}', '{"started": true, "run_id": "next"}']
    )
    ctx = RunContext(run_id="r", session_id="s")
    url = "https://docs.example.org/tools"
    error = json.loads(await tools.aingest_url(ctx, url, instructions="x" * 2001))["error"]
    assert "instructions" in error and "2000" in error
    runner.astart_background_run.assert_not_awaited()
    assert "already running" in await tools.aingest_url(ctx, url)
    assert json.loads(await tools.aingest_url(ctx, url)).get("started")
    assert "budget" in await tools.aingest_pages(ctx, [url])
    assert runner.astart_background_run.await_count == 2


def test_incomplete_discovery_does_not_hide_failed_repairs_or_partial_full_syncs():
    from agno.knowledge.page import SyncReport
    from agno.os.job_queue import NonRetryableJobError
    from agno.os.manager.knowledge import _output

    report = SyncReport(status="partial", errors=("incomplete_discovery",))
    repair = _Request(operation="refresh_content", knowledge_id="docs", content_ids=["/agent.md"])
    assert json.loads(_output(repair, report).content)["status"] == "unchanged"
    with pytest.raises(NonRetryableJobError, match="incomplete_discovery"):
        _output(_Request(operation="refresh_knowledge", knowledge_id="docs"), report)
    with pytest.raises(NonRetryableJobError, match="page_sync_failed"):
        _output(repair, SyncReport(status="partial", failed=1, errors=("page_sync_failed", "incomplete_discovery")))


def test_strict_targets_and_small_index_guard():
    for invalid in [
        {"operation": "refresh_content"},
        {"operation": "ingest_url", "url": ""},
        {"operation": "refresh_content", "content_ids": [" "]},
        {"operation": "refresh_knowledge", "content_ids": []},
        {"operation": "refresh_knowledge", "force": True},
        {"operation": "ingest_pages", "urls": ["x"] * 26},
        {"operation": "ingest_url", "url": "https://example.org", "user_id": "alice"},
    ]:
        with pytest.raises(ValueError):
            _Request.model_validate({"knowledge_id": "docs", **invalid})
    with pytest.raises(ValueError):
        _validate_discovery(1, 3)
    _validate_discovery(2, 4)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "op", ["refresh_knowledge", "refresh_content", "ingest_pages", "ingest_url", "denied", "partial"]
)
async def test_background_route_and_worker(tmp_path, op):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    url = "https://docs.example.org/tools"
    kb.arefresh = AsyncMock(return_value=IngestionReport(updated=[url]))
    if op == "partial":
        kb.arefresh = AsyncMock(return_value=IngestionReport(failed={url: "HTTP 503"}))
    kb.aingest = AsyncMock(return_value=IngestionReport(indexed=[url]))
    server = AgentOS(
        db=db,
        knowledge=[kb],
        manager=_manager(),
        telemetry=False,
        authorization=Authorization(
            verification_keys=["temporary-secret-for-local-only-mocked-checks"], algorithm="HS256"
        ),
    )
    app = server.get_app()
    server._manager_app = app
    workflow = server._workflows[0]
    q = QueueWorker(
        InMemoryQueueStore(), lambda kind, cid, *a, **kw: workflow, QueueConfig(durable=True), authorization_app=app
    )
    app.state.queue_worker = q
    runner = _tools(server, BackgroundRunTools)
    tools = _tools(server)
    scopes = ["workflows:manage-knowledge:run", "teams:superagent:run", "knowledge:read"]
    if op != "denied":
        scopes.append("knowledge:write")
    auth = RunAuthorization(
        ScopeAuthorizationProvider(), AuthorizationContext(principal_id="alice", scopes=scopes, claims={"sub": "alice"})
    )
    ctx = RunContext(run_id="test", user_id="alice", session_id="s", authorization=auth, session_state={})
    with authorization_scope(lambda: auth):
        if op == "denied":
            with pytest.raises(PermissionError):
                await tools.arefresh_knowledge(ctx)
            # Even a direct workflow submission with workflows:run must not grant knowledge:write.
            key = json.loads(tools.list_knowledge_bases(ctx))["knowledge_bases"][0]["id"]
            receipt = json.loads(
                await runner.astart_background_run(
                    "workflow",
                    workflow.id,
                    json.dumps(dict(operation="refresh_knowledge", knowledge_id=key)),
                    _agno_run_context=ctx,
                    _agno_team=server.manager,
                )
            )
        elif op == "partial":
            receipt = json.loads(await tools.arefresh_knowledge(ctx))
        else:
            args = {"refresh_knowledge": [], "refresh_content": [["abc"]], "ingest_url": [url], "ingest_pages": [[url]]}
            receipt = json.loads(await getattr(tools, "a" + op)(ctx, *args[op]))
        assert receipt.get("started"), receipt
        kb.arefresh.assert_not_awaited()
        kb.aingest.assert_not_awaited()
        job = await q.store.claim_job(q.worker_id, q.config.lock_grace_seconds)
        assert job
        await q._execute_claimed(job)
        result = await runner.acheck_background_run(receipt["run_id"], _agno_run_context=ctx)
        if op == "denied":
            kb.arefresh.assert_not_awaited()
            assert "fail" in result.lower() or "error" in result.lower(), result
        elif op == "partial":
            assert "HTTP 503" in result and url in result, result
        else:
            assert url in result, result
            if op.startswith("refresh"):
                kb.arefresh.assert_awaited_once()
                assert kb.arefresh.await_args.kwargs["content_ids"] == (["abc"] if op == "refresh_content" else None)
            else:
                kb.aingest.assert_awaited_once()
                assert kb.aingest.await_args.kwargs["urls"] == ([url] if op == "ingest_pages" else None)
    db.close()


@pytest.mark.asyncio
async def test_closing_progress_stops_ingestion():
    from agno.os.manager.knowledge import _run_operation

    cancelled = asyncio.Event()

    async def ingest(*, on_progress, **kwargs):
        try:
            on_progress("Fetching pages")
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    kb = MagicMock()
    kb.aingest = ingest
    request = _Request(knowledge_id="docs", operation="ingest_pages", urls=["https://docs.example.com/page"])
    stream = _run_operation(kb, request, RunContext(run_id="test", session_id="s"), None)
    assert (await stream.__anext__()).content == "Fetching pages"
    await stream.aclose()
    assert cancelled.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize("queued,disable", [(False, False), (True, False), (False, True)])
async def test_check_progress_and_stop_during_a_silent_fetch(tmp_path, monkeypatch, queued, disable):
    db = SqliteDb(db_file=str(tmp_path / "local.db"))
    kb = Knowledge(db=db, name="Docs", vector_db=MagicMock())
    started, stopped = [], []

    async def fetch(url, max_bytes):
        started.append(url)
        try:
            await asyncio.Event().wait()
        finally:
            stopped.append(url)

    monkeypatch.setattr("agno.knowledge.reader.utils.public_fetch._fetch", fetch)
    server = AgentOS(db=db, knowledge=[kb], manager=_manager(), telemetry=False)
    app = server.get_app()
    server._manager_app = app
    runner = _tools(server, BackgroundRunTools)
    ctx = RunContext(run_id="test", user_id="alice", session_id="s", session_state={})
    if queued:
        worker = QueueWorker(
            InMemoryQueueStore(),
            lambda *a, **kw: server._workflows[0],
            QueueConfig(durable=True),
            authorization_app=app,
        )
        app.state.queue_worker = worker
    urls = [f"https://docs.example.org/page-{i}" for i in range(12)]
    receipt = json.loads(await _tools(server).aingest_pages(ctx, urls))
    run_id = receipt["run_id"]
    if queued:
        job = await worker.store.claim_job(worker.worker_id, worker.config.lock_grace_seconds)
        execution = asyncio.create_task(worker._execute_claimed(job))
    try:
        for _ in range(60):
            check = json.loads(await runner.acheck_background_run(run_id, _agno_run_context=ctx))
            if check.get("progress"):
                break
            await asyncio.sleep(0.05)
        assert check.get("progress") == "Selected 12 pages (explicit)", check
        assert 0 < len(started) < len(urls)
        in_flight = set(started)
        if disable:
            server._manager.config.manage_knowledge = False
            server.resync(app)
    finally:
        result = json.loads(await runner.astop_background_run(run_id, _agno_run_context=ctx))
        if queued:
            await asyncio.wait_for(execution, 5)
    assert result["status"] == "CANCELLED", result
    assert set(stopped) == set(started) == in_flight
    assert kb.get_status().content_count == 0
    assert "progress" not in json.loads(await runner.acheck_background_run(run_id, _agno_run_context=ctx))
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "schema, table, moved", [("ai", "docs", False), ("ai", "new_docs", True), ("new", "docs", True)]
)
async def test_queued_refresh_stays_on_the_original_vector_table(tmp_path, monkeypatch, schema, table, moved):
    from agno.vectordb.pgvector import PgVector

    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))
    monkeypatch.setattr(PgVector, "exists", lambda self: True)

    def collection(schema, table):
        vector = PgVector(id="stable", db_url="postgresql+psycopg://localhost/offline", schema=schema, table_name=table)
        kb = Knowledge(name="Docs", db=db, vector_db=vector)
        kb.arefresh = AsyncMock(return_value=IngestionReport())
        return kb

    queue = QueueConfig(durable=True, db=InMemoryQueueStore(), max_attempts=1)
    server = AgentOS(db=db, knowledge=[collection("ai", "docs")], manager=_manager(), queue=queue, telemetry=False)
    app = server.get_app()
    server._manager_app = app
    ctx = RunContext(run_id="test", user_id="alice", session_id="s", session_state={})
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    async with queue_lifespan(app, server):
        worker = app.state.queue_worker
        run_id = json.loads(await _tools(server).arefresh_knowledge(ctx))["run_id"]
        replacement = collection(schema, table)
        server.knowledge = [replacement]
        server.resync(app)
        job = await worker.store.claim_job(worker.worker_id, queue.lock_grace_seconds)
        await worker._execute_claimed(job)
        if moved:
            replacement.arefresh.assert_not_awaited()
            assert (await worker.store.get_job(run_id))["status"] == "failed"
        else:
            replacement.arefresh.assert_awaited_once()


def test_conflicting_collections_keep_agentos_available_without_manager_tools(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))
    docs = Knowledge(name="Agno Docs", db=db)
    notes = Knowledge(name="AGNO_Docs", db=db)
    server = AgentOS(db=db, knowledge=[docs, notes], manager=_manager(), telemetry=False)
    app = server.get_app()
    assert not any(isinstance(t, KnowledgeManagementTools) for t in server.manager.tools)
    server.knowledge = [docs, Knowledge(name=notes.name, db=db, id="notes")]
    server.resync(app)
    assert _tools(server)._resolve("notes", "list_content") is server.knowledge[1]


def test_failed_manager_resync_preserves_live_inventory(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))
    other = SqliteDb(db_file=str(tmp_path / "other.db"))
    vector = MagicMock()
    docs = Knowledge(name="Docs", db=db, vector_db=vector)
    server = AgentOS(db=db, knowledge=[docs], manager=_manager(), telemetry=False)
    app = server.get_app()
    server.knowledge = [docs, Knowledge(id="archive", name="Docs", db=other, vector_db=vector)]
    with pytest.raises(ValueError, match="sharing a vector store"):
        server.resync(app)
    assert server.knowledge_instances == [docs]
    assert [kb.id for kb in server._get_knowledge_config().knowledge_instances] == ["docs"]
    assert _tools(server)._resolve("docs", "list_content") is docs


@pytest.mark.parametrize("enable_manager", [False, True])
def test_lifespan_can_add_agent_with_colliding_knowledge(tmp_path, enable_manager):
    from contextlib import asynccontextmanager

    from fastapi.testclient import TestClient

    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))
    other = SqliteDb(db_file=str(tmp_path / "catalog.db"), knowledge_table="archive")
    handbook = Knowledge(name="Handbook", db=db)
    archive = Agent(id="archive", model=MODEL, knowledge=Knowledge(name="kb", db=other))

    @asynccontextmanager
    async def lifespan(app, agent_os):
        agent_os.agents = [archive]
        agent_os.resync(app)
        yield

    server = AgentOS(
        db=db,
        knowledge=[Knowledge(name="KB", db=db), handbook],
        manager=_manager() if enable_manager else None,
        lifespan=lifespan,
        telemetry=False,
    )
    with TestClient(server.get_app()) as client:
        assert client.get("/agents").status_code == 200
        entries = client.get("/config").json()["knowledge"]["knowledge_instances"]
        assert [item["id"] for item in entries] == ["handbook"]
        assert client.get("/knowledge/content", params={"knowledge_id": "kb"}).status_code == 409
        assert client.get("/knowledge/content", params={"knowledge_id": "handbook"}).status_code == 200
        if enable_manager:
            assert _tools(server)._resolve("handbook", "list_content") is handbook


def test_explicit_vector_id_cannot_hide_lancedb_directory_change(tmp_path):
    from agno.os.services.knowledge import _target

    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))

    def target(directory):
        vector = MagicMock(id="stable", table_name="pages", uri=directory)
        return _target(Knowledge(name="Docs", db=db, vector_db=vector))

    assert target(tmp_path / "blue") == target(str(tmp_path / "blue"))
    assert target(tmp_path / "blue") != target(tmp_path / "green")
