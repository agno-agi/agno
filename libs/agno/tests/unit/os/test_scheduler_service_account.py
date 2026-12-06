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
async def test_template_routine_and_scheduler_roles_are_both_required(tmp_path):
    from agno.company import Goal, Routine
    from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID
    from agno.os import CompanyConfig, OSManager
    from agno.os.authz import ROUTINES, ServiceAccount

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
    model = _FixtureModel()
    goal = Goal(
        id="agno-issue-triage",
        name="Agno issue triage",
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
