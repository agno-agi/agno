"""Manager Routines retain authority through the PostgreSQL durable queue."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from agno.company.execution import _call
from agno.company.manager import AsyncCompanyManager, CompanyManager
from agno.company.routines import _manager_call, _RoutineAuthorization
from agno.company.scheduler import CompanyScheduleExecutor
from agno.db.base import AsyncBaseDb
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.job_queue import QueueConfig
from agno.os import AgentOS, Authorization, CompanyConfig, OSManager
from agno.os.job_queue import QueueWorker, resolve_queue_store
from agno.registry._reserved import BUILDER_ID, MANAGER_TEAM_ID, MINI_AGENT_ID
from agno.run import RunContext
from agno.run.authorization import current_authorization
from tests.integration.db.test_company_execution_parity import SimpleClient, execute
from tests.integration.db.test_company_playbook_parity import db as company_db
from tests.unit.os.routers.test_company_manager_routines import (
    SECRET,
    ScriptedModel,
    declaration,
    headers,
    review_steps,
)

db = company_db


@pytest.mark.parametrize("backend", ["sqlite", "async_sqlite", "postgres", "async_postgres"])
@pytest.mark.parametrize("mode", ["standalone", "member"])
async def test_manager_review_through_durable_queue(tmp_path, backend, mode):
    schema = "manager_routine_" + uuid4().hex
    queue_db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai", db_schema=schema)
    if backend == "postgres":
        db = queue_db
    elif backend == "async_postgres":
        db = AsyncPostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai", db_schema=schema)
    else:
        cls = AsyncSqliteDb if backend == "async_sqlite" else SqliteDb
        db = cls(db_file=str(tmp_path / "company.db"))
    config = QueueConfig(durable=True, db=queue_db, max_attempts=1)
    os = AgentOS(
        id="routine-test",
        db=queue_db,
        company=CompanyConfig(db=db, model=ScriptedModel()),
        manager=OSManager(model=ScriptedModel(), access_docs=False, offload_tool_results=False)
        if mode != "standalone"
        else None,
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256", audience="routine-test"),
        user_isolation=True,
        queue=config,
        telemetry=False,
    )
    app = os.get_app()
    components = {
        (kind, component.id): component
        for kind, entries in (("agent", os._agents), ("team", os._teams))
        for component in entries
    }
    worker = QueueWorker(
        resolve_queue_store(config, queue_db),
        lambda kind, cid, scope=None: components.get((kind, cid)),
        config,
        authorization_app=app,
    )
    worker._company_db = db
    app.state.queue_worker = worker
    manager = AsyncCompanyManager(db) if isinstance(db, AsyncBaseDb) else CompanyManager(db)
    observed = []

    def observe_queue_authority(_agno_run_context: RunContext) -> str:
        authority = current_authorization()
        if not isinstance(authority, _RoutineAuthorization):
            raise RuntimeError("Routine authority lost at queue/delegation boundary")
        observed.append((_agno_run_context.user_id, authority.context.principal_id, authority.goal_id))
        return "Restored authority observed"

    os._mini_agent.tools.routine.append(observe_queue_authority)
    try:
        goal = await _call(manager, "create", name="Docs", user_id="alice")
        project = await _call(manager, "create_project", goal_id=goal["id"], name="Guides", user_id="alice")
        await _manager_call(manager, "transition_project", project_id=project["id"], target="active", reason="Approved")
        path = tmp_path / "source.md"
        path.write_text("The released API needs a guide.")
        source = await _call(manager, "create_source", goal_id=goal["id"], type="markdown", reference=str(path))
        os._mini_agent.model = ScriptedModel(
            [("observe_queue_authority", {})] + review_steps(goal, project, source, path)
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            jobs = []

            async def request_and_work(method, url, **kwargs):
                response = await client.request(method, url, **kwargs)
                if method == "POST" and response.status_code == 202:
                    job = await execute(worker)
                    jobs.append(job)
                return response

            executor = CompanyScheduleExecutor(
                company_db=db,
                schedule_db=queue_db,
                base_url="http://test",
                internal_service_token=os._internal_service_token,
                poll_interval=0.01,
                timeout=10,
            )
            executor._get_client = AsyncMock(return_value=SimpleClient(request_and_work))
            response = await client.post(
                "/company/routines",
                headers=headers(),
                json={"goal_id": goal["id"], **declaration().model_dump()},
            )
            assert response.status_code == 201, response.text
            row = queue_db.get_schedule(response.json()["id"])
            result = await executor.execute(row, queue_db, release_schedule=False)
            assert result["status"] == "success", result
            assert len(jobs) == 1 and jobs[0]["status"] == "completed"
            assert jobs[0]["user_id"] == "alice"
            assert observed == [("alice", "alice", goal["id"])]
            tasks, total = await _call(db, "get_tasks", goal_id=goal["id"])
            assert total == 1 and tasks[0]["status"] == "backlog"
            assert tasks[0]["user_id"] == "alice" and tasks[0]["routine_id"] == row["id"]
            assert tasks[0]["evidence"][0]["content_hash"]
            status = await _call(manager, "read_wiki", goal["id"], "status.md")
            assert "API guide proposed" in status.content
    finally:
        if db is not queue_db:
            if isinstance(db, AsyncBaseDb):
                await db.close()
            else:
                db.close()
        with queue_db.db_engine.begin() as connection:
            connection.execute(text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
        queue_db.close()


@pytest.mark.parametrize("mode", ["standalone", "member"])
@pytest.mark.parametrize("use_async", [False, True])
async def test_chat_declarations_name_mini_agent(db, use_async, mode, tmp_path):
    from agno.agent import Agent
    from agno.tools.company import CompanyTools
    from tests.integration.db.test_company_chat_goals import context, invoke

    if isinstance(db, AsyncBaseDb) and not use_async:
        pytest.skip("Sync tools require a sync database")
    # A person declares Routines in chat: with Super Agent, or with their own agent holding CompanyTools.
    chat = Agent(id="chat", model=ScriptedModel(), tools=[CompanyTools(db)]) if mode == "standalone" else None
    os = AgentOS(
        db=db if not isinstance(db, AsyncBaseDb) else SqliteDb(db_file=str(tmp_path / "schedules.db")),
        agents=[chat] if chat is not None else None,
        company=CompanyConfig(db=db, model=ScriptedModel()),
        manager=OSManager(model=ScriptedModel(), access_docs=False) if mode != "standalone" else None,
        telemetry=False,
    )
    holder = chat if chat is not None else os.manager
    tools = next(tool for tool in holder.tools if isinstance(tool, CompanyTools))
    super_agent = "/teams/" + MANAGER_TEAM_ID + "/runs"
    # Platform Builder runs no Routine. Super Agent runs one only where the AgentOS has it.
    refusals = [("agent", BUILDER_ID, "Among framework components, Routines run on")]
    if os.manager is None:
        refusals.append(("team", MANAGER_TEAM_ID, "Super Agent unavailable"))
    for kind, cid, refusal in refusals:
        with pytest.raises(ValueError, match=refusal):
            await invoke(
                tools,
                "create_company_goal",
                use_async,
                name="Coordinated",
                routines=[declaration(kind, cid).model_dump()],
                _agno_run_context=context(),
            )
    assert (await _call(db, "get_goals"))[1] == 0
    kind, cid = "agent", MINI_AGENT_ID
    routine = declaration(kind, cid).model_dump()
    goal = await invoke(
        tools, "create_company_goal", use_async, name="Docs", routines=[routine], _agno_run_context=context()
    )
    saved = os.db.get_schedule(goal["metadata"]["routine_ids"][0])
    assert saved["endpoint"] == "/agents/" + MINI_AGENT_ID + "/runs"
    # The stored row names the component that runs.
    assert saved["target_type"] == "agent" and saved["target_id"] == MINI_AGENT_ID and saved["user_id"] == "ana"
    second = await invoke(
        tools,
        "create_goal_routine",
        use_async,
        goal_id=goal["id"],
        **{**declaration(kind, cid).model_dump(exclude={"auto_accept"}), "name": "another-review"},
        _agno_run_context=context(),
    )
    assert second["target_type"] == kind and second["target_id"] == cid
    coordinated = {**declaration("team", MANAGER_TEAM_ID).model_dump(exclude={"auto_accept"}), "name": "coordinated"}
    built = {**declaration("agent", BUILDER_ID).model_dump(exclude={"auto_accept"}), "name": "built"}
    with pytest.raises(ValueError, match="Among framework components, Routines run on"):
        await invoke(tools, "create_goal_routine", use_async, goal_id=goal["id"], **built, _agno_run_context=context())
    goals = 1
    if os.manager is None:
        with pytest.raises(ValueError, match="Super Agent unavailable"):
            await invoke(
                tools, "create_goal_routine", use_async, goal_id=goal["id"], **coordinated, _agno_run_context=context()
            )
    else:
        # A configured Super Agent is accepted by both chat tools, and the stored row names it.
        third = await invoke(
            tools, "create_goal_routine", use_async, goal_id=goal["id"], **coordinated, _agno_run_context=context()
        )
        assert third["target_type"] == "team" and third["target_id"] == MANAGER_TEAM_ID
        assert third["endpoint"] == super_agent
        watched = await invoke(
            tools,
            "create_company_goal",
            use_async,
            name="Coordinated",
            routines=[declaration("team", MANAGER_TEAM_ID).model_dump()],
            _agno_run_context=context(),
        )
        saved = os.db.get_schedule(watched["metadata"]["routine_ids"][0])
        assert saved["endpoint"] == super_agent and saved["user_id"] == "ana"
        goals = 2
    os._mini_agent = None
    with pytest.raises(ValueError, match="Mini Agent unavailable"):
        await invoke(
            tools,
            "create_company_goal",
            use_async,
            name="Unavailable",
            routines=[routine],
            _agno_run_context=context(),
        )
    assert (await _call(db, "get_goals"))[1] == goals
    if os.db is not db:
        os.db.close()
