"""Knowledge management on the real AgentOS background route, without model or network calls."""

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
from agno.os.job_queue import QueueWorker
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


def test_strict_targets_and_small_index_guard():
    for invalid in [
        {"operation": "refresh_content"},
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
    import asyncio

    from agno.os.manager.knowledge import _ordinary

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
    stream = _ordinary(kb, request)
    assert (await stream.__anext__()).content == "Fetching pages"
    await stream.aclose()
    assert cancelled.is_set()
