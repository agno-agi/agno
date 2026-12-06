"""A deployment-declared Routine can start under sign-in using only its own run authority."""

import json

import pytest
from httpx import ASGITransport, AsyncClient

from agno.company import Goal, Routine
from agno.company.bootstrap import _start_company
from agno.company.manager import CompanyManager
from agno.company.routines import _CompanyScheduleExecutor, _require_routine_goal
from agno.db.schemas.scheduler import Schedule
from agno.os.authz import ROUTINES, Role, ServiceAccount
from agno.os.authz.run_context import restore_authorization
from agno.run import RunContext
from agno.run.authorization import AUTHORIZATION_KEY, authorization_scope, current_authorization
from agno.tools.company import CompanyTools

from .test_built_in_wildcards import _FixtureModel, _System

routines = Role("routines", scopes=[*ROUTINES])
routine_worker = ServiceAccount(name="routine-worker", role=routines)
research_role = Role("research-routines", scopes=[*ROUTINES, "agents:research:read", "agents:research:run"])
research_worker = ServiceAccount(name="research-worker", role=research_role)


def authorized_system(tmp_path, **options):
    return _System(
        tmp_path, extra_roles=[routines, research_role], service_accounts=[routine_worker, research_worker], **options
    )


@pytest.fixture
def goals():
    return [
        Goal(
            id="agno-issue-triage",
            name="Issue triage",
            routines=[
                Routine(
                    name="agno-issue-intake",
                    template="intake",
                    cron="0 * * * *",
                    auto_accept=False,
                    service_account=routine_worker,
                )
            ],
        ),
        Goal(
            id="this-agentos",
            name="Maintenance",
            routines=[
                Routine(
                    name="agentos-maintenance",
                    instructions="Compare the upstream release.",
                    cron="0 9 * * 1",
                    auto_accept=False,
                    service_account="routine-worker",
                )
            ],
        ),
        Goal(
            id="custom",
            name="Custom",
            routines=[
                Routine(
                    name="research",
                    executor_type="agent",
                    executor_id="research",
                    service_account=research_worker,
                    instructions="Review.",
                    cron="0 9 * * 1",
                )
            ],
        ),
    ]


def executor(system):
    return _CompanyScheduleExecutor(
        system.os,
        system.app,
        base_url="http://test",
        internal_service_token=system.os._internal_service_token,
        poll_interval=0.01,
        timeout=10,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name", ["agno-issue-triage.agno-issue-intake", "this-agentos.agentos-maintenance", "custom.research"]
)
async def test_existing_declared_routine_runs_under_sign_in(tmp_path, goals, name, monkeypatch):
    old = _System(tmp_path)
    old.os.company.goals = [
        g.model_copy(update={"routines": [r.model_copy(update={"service_account": None}) for r in g.routines]})
        for g in goals
    ]
    assert await _start_company(old.os)
    row = old.db.get_schedule_by_name(name)
    assert row["user_id"] is None and AUTHORIZATION_KEY not in row["payload"]

    system = authorized_system(tmp_path)
    await system.authz._aprovision_service_accounts(system.db)
    system.os.company.goals = goals
    assert await _start_company(system.os)
    assert system.client.get("/company/routines").status_code == 401
    assert system.db.get_schedule_by_name(name)["id"] == row["id"]
    seen = []
    invoke = _FixtureModel.ainvoke

    async def observe(model, *args, **kwargs):
        seen.append(current_authorization())
        return await invoke(model, *args, **kwargs)

    monkeypatch.setattr(_FixtureModel, "ainvoke", observe)
    worker = executor(system)
    async with AsyncClient(transport=ASGITransport(app=system.app), base_url="http://test") as client:
        worker._client = client
        result = await worker.execute(row, system.db, release_schedule=False)
    assert result["status"] == "success", result.get("error")
    principal = "sa:research-worker" if name == "custom.research" else "sa:routine-worker"
    assert result["user_id"] == principal
    assert AUTHORIZATION_KEY not in system.db.get_schedule(row["id"])["payload"]
    response = system.client.get(f"/company/routines/{row['id']}", headers=system.caller("platform", "role"))
    assert response.json()["last_run"]["status"] == "success"
    authority = restore_authorization(system.app, seen[0].snapshot())
    assert authority.context.principal_id == principal
    assert authority.routine_id == row["id"]
    goal_id = authority.goal_id
    path = tmp_path / "report.md"
    path.write_text("The upstream release changed.")
    source = CompanyManager(system.db).create_source(goal_id=goal_id, type="markdown", reference=str(path))
    tools = CompanyTools(system.db, user_isolation=True)
    context = RunContext(run_id=result["run_id"], session_id=result["session_id"])
    with authorization_scope(lambda: authority):
        evidence = json.loads(await tools.aread_goal_source(source["id"], path=path.name, _agno_run_context=context))
        task = json.loads(
            await tools.aintake_goal_source(
                source_id=source["id"],
                title="Review release",
                brief="Compare the changes.",
                proposal_key="release",
                evidence_links=[evidence["link"]],
                evidence_hashes={evidence["link"]: evidence["content_hash"]},
                _agno_run_context=context,
            )
        )
    assert task["status"] == "backlog" and task["goal_id"] == goal_id
    for resource, action, target in [
        ("teams", "run", "superagent"),
        ("schedules", "write", None),
        ("agent_os", "admin", None),
    ]:
        with pytest.raises(PermissionError):
            await authority.arequire(resource, action, target)
    with pytest.raises(PermissionError):
        _require_routine_goal("another-goal", authority)


@pytest.mark.asyncio
async def test_grant_stays_on_the_declared_request(tmp_path, goals):
    system = authorized_system(tmp_path)
    await system.authz._aprovision_service_accounts(system.db)
    system.os.company.goals = goals
    assert await _start_company(system.os)
    worker = executor(system)
    row = system.db.get_schedule_by_name("agno-issue-triage.agno-issue-intake")
    for change in (
        {"id": "unrelated"},
        {"user_id": "someone"},
        {"managed_by": None},
        {"method": "GET"},
        {"endpoint": "/agents/research/runs"},
        {"payload": {**row["payload"], "message": "Changed."}},
        {"payload": {**row["payload"], AUTHORIZATION_KEY: None}},
    ):
        schedule = Schedule.from_dict({**row, **change})
        assert worker._service_account_run(schedule) is schedule


async def fire(system, row):
    worker = executor(system)
    async with AsyncClient(transport=ASGITransport(app=system.app), base_url="http://test") as client:
        worker._client = client
        return await worker.execute(row, system.db, release_schedule=False)


@pytest.mark.asyncio
async def test_live_role_and_revocation_survive_restart(tmp_path, goals):
    system = authorized_system(tmp_path, trust_token_scopes=False)
    system.os.company.goals = goals
    async with system.app.router.lifespan_context(system.app):
        row = system.db.get_schedule_by_name("agno-issue-triage.agno-issue-intake")
        assert (await fire(system, row))["status"] == "success"
        system.authz.set_role_scopes("routines", ["sources:read"])
        denied = await fire(system, row)
        assert (denied["status_code"], denied["user_id"]) == (403, "sa:routine-worker")
        system.authz.set_role_scopes("routines", [*ROUTINES])
        assert (await fire(system, row))["status"] == "success"
        admin = system.caller("admin", "role")
        accounts = system.client.get("/service-accounts", headers=admin).json()["data"]
        account = next(account for account in accounts if account["name"] == routine_worker.name)
        assert account["role"] == "routines"
        assert system.client.delete(f"/service-accounts/{account['id']}", headers=admin).status_code == 204
    restarted = authorized_system(tmp_path)
    restarted.os.company.goals = goals
    async with restarted.app.router.lifespan_context(restarted.app):
        denied = await fire(restarted, row)
        assert denied["status"] == "failed" and "revoked" in denied["error"]
        assert denied["user_id"] == "sa:routine-worker"


@pytest.mark.asyncio
async def test_unknown_reference_fails_startup_and_auth_off_keeps_reference(tmp_path, goals):
    from agno.db.sqlite import SqliteDb
    from agno.os import AgentOS, CompanyConfig

    goals[0].routines[0].service_account = "missing-account"
    system = authorized_system(tmp_path)
    system.os.company.goals = goals
    with pytest.raises(ValueError, match="Issue triage.*agno-issue-intake.*missing-account"):
        await _start_company(system.os)
    db = SqliteDb(db_file=str(tmp_path / "dev.db"))
    dev = AgentOS(
        db=db, company=CompanyConfig(goals=goals[:1], model=_FixtureModel()), authorization=False, telemetry=False
    )
    app = dev.get_app()
    async with app.router.lifespan_context(app):
        row = db.get_schedule_by_name("agno-issue-triage.agno-issue-intake")
        assert row["payload"]["metadata"]["service_account"] == "missing-account"
        assert not db.get_service_account_by_name("missing-account")


@pytest.mark.asyncio
async def test_api_can_bind_registered_account_by_name(tmp_path, goals):
    system = authorized_system(tmp_path)
    system.os.company.goals = goals
    async with system.app.router.lifespan_context(system.app):
        body = dict(
            goal_id="agno-issue-triage",
            name="api-intake",
            cron="0 * * * *",
            template="intake",
            auto_accept=False,
            service_account="routine-worker",
        )
        assert (
            system.client.post("/company/routines", json=body, headers=system.caller("platform", "role")).status_code
            == 403
        )
        created = system.client.post("/company/routines", json=body, headers=system.caller("admin", "role"))
        assert created.status_code == 201, created.text
        assert created.json()["service_account"] == "routine-worker"
        row = system.db.get_schedule(created.json()["id"])
        assert row["user_id"] == "admin@example.com"
        result = await fire(system, row)
        assert result["status"] == "success" and result["user_id"] == "sa:routine-worker"


@pytest.mark.asyncio
async def test_provisioning_async_database(tmp_path):
    from agno.db.sqlite import AsyncSqliteDb
    from agno.os.authz import Authorization

    db = AsyncSqliteDb(db_file=str(tmp_path / "async.db"))
    auth = Authorization(roles=[routines], service_accounts=[routine_worker])
    auth._wire(db)
    await auth._aapply_pending_setup()
    await auth._aprovision_service_accounts(db)
    await auth._aprovision_service_accounts(db)
    await routine_worker._require_active(db)
    row = await db.get_service_account_by_name(routine_worker.name)
    assert row["id"] == routine_worker._id and row["scopes"] == []
    await db.close()


@pytest.mark.asyncio
async def test_manual_trigger_uses_bound_account(tmp_path, goals):
    system = authorized_system(tmp_path)
    goals[0].user_id = "platform@example.com"
    system.os.company.goals = goals
    async with system.app.router.lifespan_context(system.app):
        row = system.db.get_schedule_by_name("agno-issue-triage.agno-issue-intake", user_id="platform@example.com")
        worker = executor(system)
        system.app.state.scheduler_executor = worker
        async with AsyncClient(transport=ASGITransport(app=system.app), base_url="http://test") as client:
            worker._client = client
            response = await client.post(
                f"/company/routines/{row['id']}/trigger", headers=system.caller("admin", "role")
            )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "success", response.text
        assert system.db.get_latest_schedule_runs([row["id"]])[row["id"]]["user_id"] == "sa:routine-worker"


@pytest.mark.asyncio
async def test_custom_target_needs_explicit_role_permission(tmp_path, goals):
    system = authorized_system(tmp_path)
    goals[2].routines[0].service_account = routine_worker.name
    system.os.company.goals = goals
    async with system.app.router.lifespan_context(system.app):
        row = system.db.get_schedule_by_name("custom.research")
        result = await fire(system, row)
        assert (result["status_code"], result["user_id"]) == (403, "sa:routine-worker")


@pytest.mark.asyncio
async def test_changed_declaration_selects_new_account_on_existing_routine(tmp_path, goals):
    system = authorized_system(tmp_path)
    system.os.company.goals = goals
    async with system.app.router.lifespan_context(system.app):
        old = system.db.get_schedule_by_name("agno-issue-triage.agno-issue-intake")
        assert old["payload"]["metadata"]["service_account"] == "routine-worker"
    goals[0].routines[0].service_account = research_worker.name
    restarted = authorized_system(tmp_path)
    restarted.os.company.goals = goals
    async with restarted.app.router.lifespan_context(restarted.app):
        row = restarted.db.get_schedule_by_name(old["name"])
        assert row["id"] == old["id"]
        response = restarted.client.get(f"/company/routines/{row['id']}", headers=restarted.caller("admin", "role"))
        assert response.json()["service_account"] == research_worker.name
        run = await fire(restarted, row)
        assert (run["user_id"], run["status"]) == ("sa:research-worker", "success")
