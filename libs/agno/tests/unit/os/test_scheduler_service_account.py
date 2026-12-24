"""A scheduler account limits dispatch independently of the person who owns a schedule."""

import asyncio
import time

import pytest
from httpx import ASGITransport, AsyncClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.authz import Authorization, Role

from .test_schedule_owner_firing import ENDPOINT, OS_ID, SECRET, _auth, _FixtureModel


@pytest.mark.asyncio
async def test_scheduler_true_provisions_a_revocable_role_for_dispatch(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "scheduler.db"))
    runner = Role("runner", scopes=["agents:read", "agents:run", "schedules:write"])
    authz = Authorization(roles=[runner], verification_keys=[SECRET], algorithm="HS256")
    owner = "operator@example.com"
    authz.assign(owner, "runner")
    os = AgentOS(
        id=OS_ID,
        agents=[Agent(id="research", name="Research", model=_FixtureModel())],
        db=db,
        authorization=authz,
        scheduler=True,
        scheduler_poll_interval=1,
        scheduler_base_url="http://test",
        telemetry=False,
    )
    app = os.get_app()
    async with app.router.lifespan_context(app):
        account = db.get_service_account_by_name("scheduler-worker")
        assert account is not None, "scheduler=True should provision the workspace scheduler account"

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/schedules",
                headers=_auth(owner),
                json={"name": "research", "cron": "0 0 1 1 *", "endpoint": ENDPOINT, "payload": {"message": "tick"}},
            )
            assert created.status_code == 201, created.text
            row = db.get_schedule(created.json()["id"])
            executor = app.state.scheduler_executor
            executor._client = client
            db.update_schedule(row["id"], next_run_at=int(time.time()) - 1)

            async def completed_run():
                while True:
                    latest = db.get_latest_schedule_runs([row["id"]]).get(row["id"])
                    if latest and latest["completed_at"] is not None:
                        return latest
                    await asyncio.sleep(0.05)

            allowed = await asyncio.wait_for(completed_run(), timeout=10)
            assert (allowed["status"], allowed["user_id"]) == ("success", owner)

            await authz.aset_role_scopes("scheduler", ["agents:research:read"])
            denied = await executor.execute(row, db, release_schedule=False)
            assert (denied["status_code"], denied["user_id"]) == (403, owner)


@pytest.mark.asyncio
async def test_default_scheduler_role_runs_an_eval_suite_schedule(tmp_path):
    from agno.eval import Case, EvalSuite
    from agno.scorer import CodeScorer

    db = SqliteDb(db_file=str(tmp_path / "suites.db"))
    runner = Role("runner", scopes=["agents:read", "agents:run", "evals:read", "evals:write", "schedules:write"])
    authz = Authorization(roles=[runner], verification_keys=[SECRET], algorithm="HS256")
    owner = "operator@example.com"
    authz.assign(owner, "runner")
    agent = Agent(id="research", model=_FixtureModel())
    os = AgentOS(
        id=OS_ID,
        agents=[agent],
        evals=[
            EvalSuite(
                id="smoke",
                name="smoke",
                cases=(Case(name="tick", input="tick", agent=agent, scorer=CodeScorer(lambda run, expected: True)),),
            )
        ],
        db=db,
        authorization=authz,
        scheduler=True,
        scheduler_base_url="http://test",
        telemetry=False,
    )
    app = os.get_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        created = await client.post(
            "/schedules",
            headers=_auth(owner),
            json={"name": "smoke", "cron": "0 0 1 1 *", "endpoint": "/eval-suites/smoke/runs"},
        )
        assert created.status_code == 201, created.text
        executor = app.state.scheduler_executor
        executor._client = client
        executor.poll_interval = 0.05
        run = await executor.execute(db.get_schedule(created.json()["id"]), db, release_schedule=False)
        assert (run["status"], run["user_id"]) == ("success", owner), run


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,component_id", [("agent", "research"), ("team", "support"), ("workflow", "report")])
@pytest.mark.parametrize("user_isolation", [False, True])
async def test_routine_polls_only_its_service_accounts_runs(tmp_path, kind, component_id, user_isolation):
    from agno.company import Goal, Routine
    from agno.os import CompanyConfig
    from agno.os.authz import ROUTINES, ServiceAccount
    from agno.team import Team
    from agno.workflow import Workflow

    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    role = Role("routines", scopes=ROUTINES)
    worker = ServiceAccount(name="routine-worker", role=role)
    routine = Routine(
        name="review", executor_type=kind, executor_id=component_id, instructions="Review.", service_account=worker
    )
    agent = Agent(id="research", model=_FixtureModel())
    os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[agent],
        teams=[Team(id="support", members=[agent], model=_FixtureModel())],
        workflows=[Workflow(id="report", name="Report", steps=[agent])],
        company=CompanyConfig(goals=[Goal(id="custom", name="Custom", routines=[routine])], model=_FixtureModel()),
        authorization=Authorization(
            roles=[role], service_accounts=[worker], verification_keys=[SECRET], algorithm="HS256"
        ),
        user_isolation=user_isolation,
        scheduler=True,
        scheduler_base_url="http://test",
        telemetry=False,
    )
    app = os.get_app()
    polls = []

    async def record_poll(request):
        if request.method == "GET":
            polls.append(request)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", event_hooks={"request": [record_poll]}
        ) as client,
    ):
        executor = app.state.scheduler_executor
        executor._client = client
        executor.poll_interval = 0.01
        row = db.get_schedule_by_name("custom.review")
        result = await executor.execute(row, db, release_schedule=False)
        assert result["status"] == "success", result.get("error")
        principal = "sa:routine-worker"
        assert result["user_id"] == principal
        poll = polls[-1]
        assert (await client.get("/sessions", headers=poll.headers)).status_code == 403
        assert db.reassign_session_owner(result["session_id"], previous_user_id=principal, user_id="alice")
        assert (await client.send(poll)).status_code == 404


@pytest.mark.asyncio
async def test_template_routine_and_scheduler_roles_are_both_required(tmp_path):
    from agno.company import Goal, Routine, Source
    from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID
    from agno.os import CompanyConfig, OSManager
    from agno.os.authz import ROUTINES, ServiceAccount
    from tests.unit.os.routers.test_company_manager_routines import ScriptedModel

    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    role = Role("routines", scopes=[*ROUTINES])
    worker = ServiceAccount(name="routine-worker", role=role)
    scheduler_role = Role("dispatch", scopes=["agents:miniagent:read", "agents:miniagent:run"])
    scheduler = ServiceAccount(name="scheduler-worker", role=scheduler_role)
    auth = Authorization(
        roles=[role, scheduler_role, Role("admin", scopes=["agent_os:admin"])],
        service_accounts=[worker],
        scheduler_service_account=scheduler,
        verification_keys=[SECRET],
        algorithm="HS256",
        trust_token_scopes=False,
    )
    auth.assign("operator@example.com", "admin")
    path = tmp_path / "issues.md"
    path.write_text("No open issues.")
    source = Source(id="issues", type="markdown", reference=str(path))
    model = ScriptedModel(
        [
            ("list_goal_sources", {"goal_id": "agno-issue-triage"}),
            ("read_goal_source", {"source_id": source.id}),
        ]
    )
    goal = Goal(
        id="agno-issue-triage",
        name="Agno issue triage",
        sources=[source],
        routines=[Routine(name="agno-issue-intake", template="intake", auto_accept=False, service_account=worker)],
    )
    os = AgentOS(
        id=OS_ID,
        db=db,
        company=CompanyConfig(goals=[goal], model=model),
        manager=OSManager(model=model, access_docs=False),
        authorization=auth,
        scheduler=True,
        scheduler_base_url="http://test",
        telemetry=False,
    )
    app = os.get_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        executor = app.state.scheduler_executor
        executor._client = client
        tick = db.get_schedule(COMPANY_AUTOMATION_SCHEDULE_ID)
        blocked = await executor.execute(tick, db, release_schedule=False)
        assert blocked["status"] == "failed" and "scheduler-worker" in blocked["error"]

        row = db.get_schedule_by_name("agno-issue-triage.agno-issue-intake")

        async def run():
            return await executor.execute(row, db, release_schedule=False)

        allowed = await run()
        assert (allowed["status"], allowed["user_id"]) == ("success", "sa:routine-worker"), allowed.get("error")
        assert allowed["output"]["outcome"] == "complete"
        await auth.aset_role_scopes("routines", ["agents:miniagent:read"])
        assert (await run())["status_code"] == 403
        await auth.aset_role_scopes("routines", [*ROUTINES])
        await auth.aset_role_scopes("dispatch", ["agents:miniagent:read"])
        assert (await run())["status_code"] == 403
        await auth.aset_role_scopes("dispatch", ["agents:miniagent:read", "agents:miniagent:run"])
        headers = {"Authorization": f"Bearer {executor.internal_service_token}"}
        for method, path in [("GET", "/sessions"), ("POST", "/teams/superagent/runs"), ("POST", ENDPOINT)]:
            response = await client.request(method, path, headers=headers)
            assert response.status_code == 403, response.text
        admin = _auth("operator@example.com")
        listing = await client.get("/service-accounts", headers=admin)
        assert listing.status_code == 200, listing.text
        account = next(item for item in listing.json()["data"] if item["name"] == scheduler.name)
        assert account["role"] == scheduler_role.id
        revoked = await client.delete(f"/service-accounts/{account['id']}", headers=admin)
        assert revoked.status_code == 204, revoked.text
        denied = await run()
        assert denied["status_code"] == 403 and "revoked" in denied["error"]


@pytest.mark.asyncio
async def test_api_replica_enforces_live_scheduler_account_without_a_poller(tmp_path):
    from agno.os.authz import SCHEDULER

    def replica(enabled):
        db = SqliteDb(db_file=str(tmp_path / "replicas.db"))
        auth = Authorization(verification_keys=[SECRET], algorithm="HS256")
        os = AgentOS(
            id=OS_ID,
            agents=[Agent(id="research", model=_FixtureModel())],
            db=db,
            authorization=auth,
            scheduler=enabled,
            scheduler_base_url="http://test",
            internal_service_token=SECRET,
            telemetry=False,
        )
        return os.get_app(), db, auth

    server, db, _ = replica(False)
    async with server.router.lifespan_context(server):
        assert db.get_service_account_by_name("scheduler-worker") is None
        worker, _, auth = replica(True)
        async with (
            worker.router.lifespan_context(worker),
            AsyncClient(transport=ASGITransport(app=server), base_url="http://test") as client,
        ):
            headers = {"Authorization": f"Bearer {worker.state.scheduler_executor.internal_service_token}"}
            assert (await client.get("/agents/research", headers=headers)).status_code == 200
            await auth.aset_role_scopes("scheduler", [*SCHEDULER, ("agents:research:read", "deny")])
            assert (await client.get("/agents/research", headers=headers)).status_code == 403
            await auth.aset_role_scopes("scheduler", [])
        restarted, _, _ = replica(True)
        async with (
            restarted.router.lifespan_context(restarted),
            AsyncClient(transport=ASGITransport(app=server), base_url="http://test") as client,
        ):
            assert (await client.get("/agents/research", headers=headers)).status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_empty_scheduler_role_survives_role_declaration_at_startup(tmp_path, use_async):
    from agno.db.sqlite import AsyncSqliteDb
    from agno.os.authz import SCHEDULER

    db = (AsyncSqliteDb if use_async else SqliteDb)(db_file=str(tmp_path / "restart.db"))

    def replica(roles=None):
        auth = Authorization(db=db, roles=roles, verification_keys=[SECRET], algorithm="HS256")
        app = AgentOS(id=OS_ID, db=db, authorization=auth, scheduler=True, telemetry=False).get_app()
        return app, auth

    first, auth = replica()
    async with first.router.lifespan_context(first):
        await auth.aset_role_scopes("scheduler", [])

    restarted, auth = replica([Role("scheduler", scopes=[*SCHEDULER])])
    async with restarted.router.lifespan_context(restarted):
        assert await auth.aget_role_scopes("scheduler") == []
        assert await auth.scheduler_service_account._status(db) == "active"


@pytest.mark.asyncio
async def test_account_adapter_with_original_contract_still_provisions(tmp_path, monkeypatch):
    db = SqliteDb(db_file=str(tmp_path / "custom-adapter.db"))
    monkeypatch.setattr(db, "_finish_scheduler_account_setup", None)
    auth = Authorization(db=db)
    auth._wire(db)
    account = auth._configure_scheduler_account(provision=True)
    await auth._aprovision_service_accounts(db)
    assert await account._status(db) == "active"
    assert await auth.aget_role_scopes("scheduler") == sorted(account.role.scopes)


@pytest.mark.asyncio
async def test_existing_scheduler_role_requires_explicit_selection(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "roles.db"))
    auth = Authorization(db=db, verification_keys=[SECRET], roles=[Role("scheduler", scopes=["sessions:read"])])
    auth.assign("operator", "scheduler")
    app = AgentOS(db=db, authorization=auth, scheduler=True, telemetry=False).get_app()
    async with app.router.lifespan_context(app):
        assert await auth.aget_role_scopes("scheduler") == ["sessions:read"]
        assert await auth.scheduler_service_account._status(db) == "unavailable"


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("directory_only", [False, True], ids=["assigned-subject", "directory-user"])
async def test_user_named_scheduler_keeps_api_available(tmp_path, use_async, directory_only, caplog):
    from agno.db.sqlite import AsyncSqliteDb
    from agno.os.authz import ServiceAccount, UserDirectory

    path = str(tmp_path / "upgrade.db")
    seed = SqliteDb(db_file=path)
    reader = Role("reader", scopes=["agents:read"])
    existing = Authorization(db=seed, roles=[reader])
    reading_user = "operator" if directory_only else "scheduler"
    existing.assign(reading_user, "reader")
    if directory_only:
        UserDirectory(db=seed).upsert("scheduler", name="Existing user")

    db = AsyncSqliteDb(db_file=path) if use_async else seed
    dispatch = Role("dispatch", scopes=["agents:read"])
    for selected in (None, ServiceAccount("scheduled-jobs", role=dispatch)):
        auth = Authorization(
            roles=[reader, dispatch], scheduler_service_account=selected, verification_keys=[SECRET], algorithm="HS256"
        )
        app = AgentOS(
            id=OS_ID,
            agents=[Agent(id="research", model=_FixtureModel())],
            db=db,
            authorization=auth,
            scheduler=True,
            telemetry=False,
        ).get_app()
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
        ):
            response = await client.get("/agents/research", headers=_auth(reading_user))
            assert response.status_code == 200, response.text
            assert await auth.aroles_of("scheduler") == ([] if directory_only else ["reader"])
            assert await auth.aget_role("scheduler") is None
            if directory_only:
                assert UserDirectory(db=seed).get("scheduler")["name"] == "Existing user"

            credential = app.state.scheduler_executor.internal_service_token
            response = await client.get("/agents/research", headers={"Authorization": f"Bearer {credential}"})
            assert response.status_code == (200 if selected else 403), response.text
            assert seed.get_service_account_by_name("scheduler-worker") is None
            if selected is None:
                assert "scheduler_service_account=" in caplog.text


@pytest.mark.parametrize("as_list", [False, True])
def test_provider_override_keeps_its_existing_scheduler_transport(tmp_path, as_list):
    from agno.os.authz import ScopeAuthorizationProvider

    db = SqliteDb(db_file=str(tmp_path / "override.db"))
    provider = ScopeAuthorizationProvider()
    auth = Authorization(
        roles=[Role("reader", scopes=["agents:read"])],
        verification_keys=[SECRET],
        authorization_provider=[provider] if as_list else provider,
    )
    os = AgentOS(db=db, authorization=auth, scheduler=True, internal_service_token=SECRET, telemetry=False)
    assert os._scheduler_account is None
    assert os._scheduler_token is None
    assert os._internal_service_token == SECRET


@pytest.mark.asyncio
async def test_mongo_schedule_store_uses_sql_account_store(tmp_path):
    from unittest.mock import MagicMock

    pytest.importorskip("pymongo")
    from agno.db.mongo import MongoDb

    db = MongoDb(db_client=MagicMock(), db_name="scheduler")
    sql = SqliteDb(db_file=str(tmp_path / "auth.db"))
    auth = Authorization(db=sql, verification_keys=[SECRET], algorithm="HS256")
    os = AgentOS(db=db, authorization=auth, scheduler=True, telemetry=False)
    app = os.get_app()
    await auth._aprovision_service_accounts(os._service_account_db)
    assert os.db is db
    assert app.state.scheduler_account_db is sql
    assert os._get_service_account_verifier().db is sql
    assert await auth.scheduler_service_account._status(sql) == "active"


@pytest.mark.asyncio
@pytest.mark.parametrize("registration", ["included", "mounted", "after_get_app", "included_mount"])
async def test_custom_schedule_fires_and_checks_live_role(tmp_path, registration):
    from fastapi import APIRouter, FastAPI

    base = FastAPI()
    router = APIRouter()
    calls = []

    @router.post("/jobs/{name}")
    async def job(name: str):
        calls.append(name)
        return {"name": name}

    if registration == "included":
        base.include_router(router, prefix="/custom")
    elif registration in ("mounted", "included_mount"):
        jobs = FastAPI()
        jobs.include_router(router)
        if registration == "mounted":
            base.mount("/custom", jobs)
        else:
            mounted = APIRouter()
            mounted.mount("/nested", jobs)
            base.include_router(mounted, prefix="/custom")

    db = SqliteDb(db_file=str(tmp_path / "custom.db"))
    auth = Authorization(verification_keys=[SECRET], algorithm="HS256")
    app = AgentOS(
        id=OS_ID,
        base_app=base if registration != "after_get_app" else None,
        db=db,
        authorization=auth,
        scheduler=True,
        telemetry=False,
    ).get_app()
    if registration == "after_get_app":
        app.post("/custom/jobs/{name}")(job)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        body = {"name": "nightly", "cron": "0 0 1 1 *", "endpoint": "/custom/jobs/nightly"}
        if registration == "included_mount":
            body["endpoint"] = "/custom/nested/jobs/nightly"
        admin = _auth("operator", ["agent_os:admin"])
        catalog = await client.get("/authz/scopes", headers=admin)
        assert catalog.status_code == 200, catalog.text
        assert "schedules:run" in {scope["raw"] for scope in catalog.json()}
        response = await client.post("/schedules", headers=admin, json=body)
        assert response.status_code == 201, response.text
        executor = app.state.scheduler_executor
        executor._client = client
        row = db.get_schedule(response.json()["id"])
        assert (await executor.execute(row, db, release_schedule=False))["status_code"] == 200
        await auth.aset_role_scopes("scheduler", [])
        assert (await executor.execute(row, db, release_schedule=False))["status_code"] == 403
        assert calls == ["nightly"]
        for method, endpoint in (
            ("POST", body["endpoint"].replace("/jobs/", "/missing/")),
            ("GET", body["endpoint"]),
            ("GET", "/agents/research/no-such-operation"),
        ):
            response = await client.post(
                "/schedules", headers=admin, json={**body, "endpoint": endpoint, "method": method}
            )
            assert response.status_code == 422, response.text


def test_company_http_scopes_are_limited_to_current_automatic_task():
    from fastapi import FastAPI

    from agno.company.execution import _automatic_task
    from agno.os.auth import scheduler_http_scopes

    app = FastAPI()

    @app.post("/company/tasks/{task_id}/runs")
    def run_task(task_id: str):
        return task_id

    scopes = ["tasks:write", "wiki:read"]
    token = _automatic_task.set({"id": "example"})
    try:
        assert scheduler_http_scopes(app, "POST", "/company/tasks/example/runs", scopes) == scopes
        assert scheduler_http_scopes(app, "POST", "/company/tasks", ["tasks:write"]) == []
        assert scheduler_http_scopes(app, "GET", "/company/goals", ["goals:read"]) == []
    finally:
        _automatic_task.reset(token)
    assert scheduler_http_scopes(app, "POST", "/company/tasks/example/runs", scopes) == []


@pytest.mark.asyncio
async def test_scheduler_checks_the_component_of_the_stored_run():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from agno.os.middleware.user_scope import verify_run_belongs_to_component

    request = SimpleNamespace(
        state=SimpleNamespace(authorization_enabled=True, is_internal_service=True, _agno_scheduler_account=True)
    )
    db = Mock()
    db.get_run.return_value = SimpleNamespace(agent_id="research")
    await verify_run_belongs_to_component(request, db, component_type="agents", component_id="research", run_id="run")
    db.get_run.assert_called_once_with(run_id="run")
