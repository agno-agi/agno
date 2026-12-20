"""A deployment-declared Routine can start under sign-in using only its own run authority."""

import json

import pytest
from httpx import ASGITransport, AsyncClient

from agno.company import Goal, Routine, Source
from agno.company.bootstrap import _start_company
from agno.company.manager import CompanyManager
from agno.company.routines import _CompanyScheduleExecutor, _require_routine_goal
from agno.db.schemas.scheduler import Schedule
from agno.os.authz import ROUTINES, Role, ServiceAccount
from agno.os.authz.run_context import restore_authorization
from agno.run import RunContext
from agno.run.authorization import AUTHORIZATION_KEY, authorization_scope, current_authorization
from agno.tools.company import CompanyTools

from .routers.test_company_manager_routines import ScriptedModel
from .test_built_in_wildcards import _FixtureModel, _System

routines = Role("routines", scopes=[*ROUTINES])
routine_worker = ServiceAccount(name="routine-worker", role=routines)
research_role = Role("research-routines", scopes=[*ROUTINES])
research_worker = ServiceAccount(name="research-worker", role=research_role)


def authorized_system(tmp_path, **options):
    return _System(
        tmp_path, extra_roles=[routines, research_role], service_accounts=[routine_worker, research_worker], **options
    )


@pytest.fixture
def goals(tmp_path, monkeypatch):
    path = tmp_path / "issues.md"
    path.write_text("No open issues.")
    source = Source(id="issue-feed", type="markdown", reference=str(path))
    scan = ScriptedModel([("read_goal_source", {"source_id": source.id})])
    original = _FixtureModel.invoke

    def invoke(model, messages, **kwargs):
        if getattr(current_authorization(), "goal_id", None) == "agno-issue-triage":
            return scan.invoke(messages, **kwargs)
        return original(model, messages, **kwargs)

    monkeypatch.setattr(_FixtureModel, "invoke", invoke)
    return [
        Goal(
            id="agno-issue-triage",
            name="Issue triage",
            sources=[source],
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
    row = system.db.get_schedule(row["id"])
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
    assert row["payload"][AUTHORIZATION_KEY]["routine_binding"]["source"] == "deployment"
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
        ("sessions", "read", None),
        ("sessions", "write", None),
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
@pytest.mark.parametrize("user_isolation", [False, True])
async def test_live_role_and_revocation_survive_restart(tmp_path, goals, user_isolation):
    system = authorized_system(tmp_path, trust_token_scopes=False, user_isolation=user_isolation)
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
        system.authz.set_role_scopes("member", ["service_accounts:delete"])
        ordinary = system.client.delete(f"/service-accounts/{account['id']}", headers=system.caller("member", "role"))
        assert ordinary.status_code == 403, ordinary.text
        scope = f"/company/routines/{row['id']}"
        assert system.client.get(scope, headers=admin).json()["service_account_status"] == "active"
        account_path = f"/service-accounts/{account['id']}"
        assert system.client.patch(account_path, json={"disabled": True}, headers=admin).status_code == 204
        routines = system.client.get("/company/routines", headers=admin).json()["data"]
        assert next(r for r in routines if r["id"] == row["id"])["service_account_status"] == "disabled"
        assert system.client.get(scope, headers=admin).json()["service_account_status"] == "disabled"
        assert system.client.patch(account_path, json={"disabled": False}, headers=admin).status_code == 204
        assert system.client.delete(f"/service-accounts/{account['id']}", headers=admin).status_code == 204
        assert system.client.get(scope, headers=admin).json()["service_account_status"] == "revoked"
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
        last = system.db.get_latest_schedule_runs([row["id"]])[row["id"]]
        assert response.json()["user_id"] == last["user_id"] == "sa:routine-worker"


@pytest.mark.asyncio
async def test_custom_target_needs_role_permission(tmp_path, goals):
    system = authorized_system(tmp_path)
    goals[2].routines[0].service_account = routine_worker.name
    system.os.company.goals = goals
    async with system.app.router.lifespan_context(system.app):
        system.authz.set_role_scopes("routines", ["agents:miniagent:read", "agents:miniagent:run"])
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


def system_at(path, account="routine-worker", instructions="Review."):
    system = authorized_system(path)
    system.os.company.goals = [
        Goal(
            id="docs",
            name="Docs",
            routines=[Routine(name="review", cron="0 * * * *", instructions=instructions, service_account=account)],
        )
    ]
    return system


def routine(system):
    row = system.db.get_schedule_by_name("docs.review")
    return row, "/company/routines/" + row["id"], system.caller("admin", "role")


@pytest.mark.asyncio
async def test_restored_after_restart(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert system.client.post(url + "/archive", headers=admin).status_code == 200
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        for action in ("restore", "resume"):
            response = system.client.post(url + "/" + action, headers=admin)
            assert response.status_code == 200, response.text
        result = await fire(system, routine(system)[0])
        assert result["status"] == "success", result.get("error")


@pytest.mark.asyncio
async def test_rotation_while_goal_is_archived(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert system.client.delete("/company/goals/docs", headers=admin).status_code == 204
    system = system_at(tmp_path, "research-worker")
    system.os.company.goals[0].routines.append(Routine(name="extra", cron="0 * * * *", instructions="Review."))
    async with system.app.router.lifespan_context(system.app):
        assert system.db.get_schedule_by_name("docs.extra") is None
        assert system.client.post("/company/goals/docs/restore", headers=admin).status_code == 200
        # The Routine returns with its Goal under the same id, paused for a person to resume.
        assert routine(system)[0]["id"] == row["id"]
        assert system.client.post(url + "/resume", headers=admin).status_code == 200
        run = await fire(system, routine(system)[0])
        assert (run["user_id"], run["status"]) == ("sa:research-worker", "success")


@pytest.mark.asyncio
async def test_account_after_rotation_then_edit(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
    system = system_at(tmp_path, "research-worker")
    async with system.app.router.lifespan_context(system.app):
        assert system.client.get(url, headers=admin).json()["service_account"] == "research-worker"
        refused = system.client.patch(
            url, headers=system.caller("platform", "role"), json={"instructions": "Review releases."}
        )
        assert refused.status_code == 403
        response = system.client.patch(url, headers=admin, json={"instructions": "Review releases."})
        assert response.status_code == 200, response.text
        result = await fire(system, routine(system)[0])
        assert (result["status"], result["user_id"]) == ("success", "sa:research-worker")


@pytest.mark.asyncio
async def test_adopting_declared_account_follows_deployment_rotation(tmp_path):
    system = system_at(tmp_path, account=None)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
    system = system_at(tmp_path, instructions="Review releases.")
    async with system.app.router.lifespan_context(system.app):
        assert system.client.get(url, headers=admin).json()["service_account_needs_adoption"] is True
        assert (await fire(system, routine(system)[0]))["status"] == "failed"
        response = system.client.patch(url, headers=admin, json={"service_account": "routine-worker"})
        assert response.status_code == 200, response.text
        run = await fire(system, routine(system)[0])
        assert run["status"] == "success", run.get("error")
    system = system_at(tmp_path, "research-worker")
    async with system.app.router.lifespan_context(system.app):
        current = system.client.get(url, headers=admin).json()
        assert (current["service_account_source"], current["service_account"]) == ("deployment", "research-worker")
        assert (await fire(system, routine(system)[0]))["user_id"] == "sa:research-worker"


@pytest.mark.asyncio
async def test_clear_binding(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        response = system.client.patch(url, headers=admin, json={"service_account": None})
        assert response.status_code == 200, response.text
        assert response.json()["service_account"] is None
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        current = system.client.get(url, headers=admin).json()
        assert current["service_account"] is None and current["service_account_source"] == "api"
        assert (await fire(system, routine(system)[0]))["status"] == "failed"


@pytest.mark.asyncio
async def test_disable_auto_accept(tmp_path):
    system = system_at(tmp_path)
    system.os.company.goals[0].routines = [
        Routine(
            name="review", cron="0 * * * *", instructions="Review.", service_account="routine-worker", auto_accept=True
        )
    ]
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert system.client.get(url, headers=admin).json()["service_account"] == "routine-worker"
        response = system.client.patch(url, headers=admin, json={"auto_accept": False})
        assert response.status_code == 200, response.text
        result = await fire(system, routine(system)[0])
        assert result["status"] == "success", result.get("error")

        platform = system.caller("platform", "role")
        response = system.client.patch(url, headers=platform, json={"auto_accept": True})
        assert response.status_code == 200, response.text
        row = routine(system)[0]
        assert row["payload"]["_agno_company_acceptance"]["user_id"] == "platform@example.com"
        assert (await fire(system, row))["user_id"] == "sa:routine-worker"


@pytest.mark.asyncio
async def test_declaration_rotates_only_its_owners_routine(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        original, _, admin = routine(system)
        other = system.client.post(
            "/company/routines",
            headers=admin,
            json={"name": "review", "goal_id": "docs", "instructions": "Personal review."},
        )
        assert other.status_code == 201, other.text
        other_id = other.json()["id"]
        assert other_id != original["id"]
        other_payload = system.db.get_schedule(other_id)["payload"]
    system = system_at(tmp_path, "research-worker")
    async with system.app.router.lifespan_context(system.app):
        assert (await fire(system, system.db.get_schedule(original["id"])))["user_id"] == "sa:research-worker"
        assert system.db.get_schedule(other_id)["payload"] == other_payload


@pytest.mark.asyncio
async def test_explicit_api_override_and_clear_permissions(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        _, url, admin = routine(system)
        for name in ("routine-worker", None):
            assert (
                system.client.patch(
                    url, headers=system.caller("platform", "role"), json={"service_account": name}
                ).status_code
                == 403
            )
        assert system.client.patch(url, headers=admin, json={"service_account": "unknown"}).status_code == 422
        assert (
            system.client.patch(url, headers=admin, json={"service_account": "research-worker"}).json()[
                "service_account_source"
            ]
            == "api"
        )
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        assert (await fire(system, routine(system)[0]))["user_id"] == "sa:research-worker"


@pytest.mark.asyncio
@pytest.mark.parametrize("revoked", [False, True])
async def test_conflicting_account_leaves_other_routines_available(tmp_path, revoked):
    from agno.db.schemas.service_accounts import ServiceAccount as AccountRecord

    system = system_at(tmp_path)
    system.db.create_service_account(
        AccountRecord(
            id="existing-token",
            name="routine-worker",
            token_hash="existing",
            token_prefix="existing",
            revoked_at=1 if revoked else None,
        ).to_dict()
    )
    system.os.company.goals[0].routines.append(
        Routine(name="other", instructions="Review.", service_account="research-worker")
    )
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert system.db.get_service_account_by_name("routine-worker", include_revoked=True)["id"] == "existing-token"
        assert system.client.get(url, headers=admin).json()["service_account_status"] == "unavailable"
        assert (await fire(system, row))["status"] == "failed"
        other = system.db.get_schedule_by_name("docs.other")
        assert (await fire(system, other))["status"] == "success"


@pytest.mark.asyncio
async def test_archive_conflict_leaves_routine_enabled(tmp_path, monkeypatch):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        update = system.db.update_schedule

        def edit_during_archive(schedule_id, **kwargs):
            if (kwargs.get("payload", {}).get("metadata") or {}).get("deleted_at"):
                update(schedule_id, payload={**row["payload"], "message": "Edited during archive."})
            return update(schedule_id, **kwargs)

        monkeypatch.setattr(system.db, "update_schedule", edit_during_archive)
        assert system.client.post(url + "/archive", headers=admin).status_code == 409
        saved = system.db.get_schedule(row["id"])
        assert saved["enabled"] and not saved["payload"]["metadata"].get("deleted_at")


@pytest.mark.asyncio
async def test_administrative_approval_to_replace_personal_grant(tmp_path):
    system = system_at(tmp_path, account=None)
    system.os.company.goals[0].user_id = "admin@example.com"
    async with system.app.router.lifespan_context(system.app):
        row = system.db.get_schedule_by_name("docs.review", user_id="admin@example.com")
        url = "/company/routines/" + row["id"]
        admin = system.caller("admin", "role")
        response = system.client.patch(url, headers=admin, json={"instructions": "Review releases."})
        assert response.status_code == 200, response.text
        run = await fire(system, system.db.get_schedule(row["id"]))
        assert (run["status"], run["user_id"]) == ("success", "admin@example.com")
    system = system_at(tmp_path, instructions="Review releases.")
    system.os.company.goals[0].user_id = "admin@example.com"
    async with system.app.router.lifespan_context(system.app):
        assert system.client.get(url, headers=admin).json()["service_account_needs_adoption"]
        response = system.client.patch(url, headers=admin, json={"service_account": "routine-worker"})
        assert response.status_code == 200, response.text
        assert response.json()["service_account_source"] == "deployment"
        run = await fire(system, system.db.get_schedule(row["id"]))
        assert (run["status"], run["user_id"]) == ("success", "sa:routine-worker")


@pytest.mark.asyncio
@pytest.mark.parametrize("auth_on", [False, True])
async def test_changing_declared_goal_owner_keeps_one_routine(tmp_path, auth_on):
    from agno.db.sqlite import SqliteDb
    from agno.os import AgentOS, CompanyConfig

    for owner, account in [(None, "routine-worker"), ("platform@example.com", "research-worker")]:
        system = system_at(tmp_path, account)
        declaration = system.os.company.goals[0]
        declaration.user_id = owner
        os = (
            system.os
            if auth_on
            else AgentOS(
                db=SqliteDb(db_file=str(tmp_path / "dev.db")),
                company=CompanyConfig(goals=[declaration], model=_FixtureModel()),
                authorization=False,
                telemetry=False,
            )
        )
        app = system.app if auth_on else os.get_app()
        async with app.router.lifespan_context(app):
            row = os.db.get_schedule_by_name("docs.review")
            linked = os.db.get_goal("docs")["metadata"]["routine_ids"]
            if owner is None:
                original_id = row["id"]
            assert linked == [original_id]
            assert (
                row["id"] == original_id
                and os.db.get_schedule_by_name("docs.review", user_id="platform@example.com") is None
            )
            if owner and auth_on:
                assert (await fire(system, row))["user_id"] == "sa:research-worker"


@pytest.mark.asyncio
async def test_upgrade_reuses_personal_routine_for_ownerless_declaration(tmp_path):
    system = system_at(tmp_path, account=None)
    system.os.company.goals[0].routines = []
    async with system.app.router.lifespan_context(system.app):
        response = system.client.post(
            "/company/routines",
            headers=system.caller("admin", "role"),
            json={"name": "review", "goal_id": "docs", "instructions": "Review.", "cron": "0 * * * *"},
        )
        assert response.status_code == 201, response.text
        ident = response.json()["id"]
        old_run = await fire(system, system.db.get_schedule(ident))
        assert old_run["user_id"] == "admin@example.com" and old_run["status"] == "success"
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        assert system.db.get_schedule_by_name("docs.review") is None
        assert system.db.get_goal("docs")["metadata"]["routine_ids"] == [ident]
        assert system.db.get_schedule_run(old_run["id"])["user_id"] == "admin@example.com"
        url = "/company/routines/" + ident
        admin = system.caller("admin", "role")
        assert system.client.get(url, headers=admin).json()["service_account_needs_adoption"]
        assert (await fire(system, system.db.get_schedule(ident)))["status"] == "failed"
        assert system.client.patch(url, headers=admin, json={"service_account": "routine-worker"}).status_code == 200
        assert (await fire(system, system.db.get_schedule(ident)))["user_id"] == "sa:routine-worker"
        assert system.client.post(url + "/archive", headers=admin).status_code == 200
        personal = system.client.post(
            "/company/routines",
            headers=system.caller("platform", "role"),
            json={"name": "review", "goal_id": "docs", "instructions": "Personal review."},
        )
        assert personal.status_code == 201, personal.text
        other_id = personal.json()["id"]
        other_payload = system.db.get_schedule(other_id)["payload"]
    system = system_at(tmp_path, "research-worker")
    async with system.app.router.lifespan_context(system.app):
        assert system.db.get_schedule_by_name("docs.review") is None
        assert not system.db.get_schedule(ident)["enabled"]
        assert system.client.post(url + "/restore", headers=admin).json()["service_account"] == "research-worker"
        assert system.client.post(url + "/resume", headers=admin).status_code == 200
        assert (await fire(system, system.db.get_schedule(ident)))["user_id"] == "sa:research-worker"
        assert system.db.get_schedule(other_id)["payload"] == other_payload


@pytest.mark.asyncio
@pytest.mark.parametrize("override", [None, "research-worker"])
async def test_hand_binding_back_to_deployment(tmp_path, override):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert (
            system.client.patch(url, headers=admin, json={"service_account": override}).json()["service_account_source"]
            == "api"
        )
    # Another worker can handle the PATCH without local Goal declarations.
    system = authorized_system(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        assert (
            system.client.patch(url, headers=admin, json={"service_account": "routine-worker"}).json()[
                "service_account_source"
            ]
            == "deployment"
        )
    system = system_at(tmp_path, "research-worker")
    async with system.app.router.lifespan_context(system.app):
        assert (await fire(system, system.db.get_schedule(row["id"])))["user_id"] == "sa:research-worker"


@pytest.mark.asyncio
async def test_renaming_declared_routine_reports_conflict(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert system.client.patch(url, headers=admin, json={"name": "review"}).status_code == 200
        for fields in ({"name": "other"}, {"name": "other", "service_account": None}):
            assert system.client.patch(url, headers=admin, json=fields).status_code == 409
        assert system.db.get_schedule(row["id"])["name"] == "docs.review"


@pytest.mark.asyncio
async def test_archive_wins_before_resume_write(tmp_path, monkeypatch):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert system.client.post(url + "/pause", headers=admin).status_code == 200
        update = system.db.update_schedule

        def archive_before_resume(schedule_id, **kwargs):
            if kwargs.get("enabled") is True:
                archived = system.client.post(url + "/archive", headers=admin)
                assert archived.status_code == 200, archived.text
            return update(schedule_id, **kwargs)

        monkeypatch.setattr(system.db, "update_schedule", archive_before_resume)
        assert system.client.post(url + "/resume", headers=admin).status_code == 409
        saved = system.db.get_schedule(row["id"])
        assert not saved["enabled"] and saved["payload"]["metadata"]["deleted_at"]
        assert row["id"] not in system.db.get_goal("docs")["metadata"]["routine_ids"]


@pytest.mark.asyncio
async def test_ambiguous_personal_routines_do_not_create_a_third_copy(tmp_path):
    system = system_at(tmp_path, account=None)
    system.os.company.goals[0].routines = []
    personal_ids = []
    async with system.app.router.lifespan_context(system.app):
        for owner in ("platform", "admin"):
            response = system.client.post(
                "/company/routines",
                headers=system.caller(owner, "role"),
                json={"name": "review", "goal_id": "docs", "instructions": "Review."},
            )
            assert response.status_code == 201, response.text
            personal_ids.append(response.json()["id"])
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        assert system.db.get_schedule_by_name("docs.review") is None
        assert set(system.db.get_goal("docs")["metadata"]["routine_ids"]) == set(personal_ids)
        for ident in personal_ids:
            assert not system.db.get_schedule(ident)["payload"][AUTHORIZATION_KEY].get("routine_binding")


@pytest.mark.asyncio
async def test_rotation_updates_declaration_behind_clear(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        _, url, admin = routine(system)
        assert system.client.patch(url, headers=admin, json={"service_account": None}).status_code == 200
    system = system_at(tmp_path, "research-worker")
    async with system.app.router.lifespan_context(system.app):
        assert system.client.get(url, headers=admin).json()["service_account"] is None
        old = system.client.patch(url, headers=admin, json={"service_account": "routine-worker"})
        assert old.json()["service_account_source"] == "api"
        current = system.client.patch(url, headers=admin, json={"service_account": "research-worker"})
        assert current.json()["service_account_source"] == "deployment"


@pytest.mark.asyncio
@pytest.mark.parametrize("account", [None, "routine-worker"])
@pytest.mark.parametrize(
    ("original_owner", "declaring_owner", "legacy_disabled"),
    [
        (None, None, False),
        ("admin@example.com", "platform@example.com", False),
        ("admin@example.com", "platform@example.com", True),
    ],
)
async def test_archived_personal_routine_does_not_consume_new_declaration(
    tmp_path, account, original_owner, declaring_owner, legacy_disabled
):
    system = system_at(tmp_path)
    system.os.company.goals[0].user_id = original_owner
    system.os.company.goals[0].routines = []
    async with system.app.router.lifespan_context(system.app):
        admin = system.caller("admin", "role")
        personal = system.client.post(
            "/company/routines",
            headers=admin,
            json={"name": "review", "goal_id": "docs", "instructions": "Personal.", "enabled": not legacy_disabled},
        )
        assert personal.status_code == 201, personal.text
        ident = personal.json()["id"]
        if legacy_disabled:
            payload = system.db.get_schedule(ident)["payload"]
            assert payload["metadata"]["initial_enabled"] is False
            payload["metadata"].pop("routine_origin")
            system.db.update_schedule(ident, payload=payload)
        assert system.client.post(f"/company/routines/{ident}/archive", headers=admin).status_code == 200
        stored = system.db.get_schedule(ident)
    system = system_at(tmp_path, account)
    system.os.company.goals[0].user_id = declaring_owner
    async with system.app.router.lifespan_context(system.app):
        row = system.db.get_schedule_by_name("docs.review", user_id=declaring_owner)
        assert row["id"] != ident and row["enabled"]
        assert system.db.get_goal("docs")["metadata"]["routine_ids"] == [row["id"]]
        assert system.db.get_schedule(ident) == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("archived", [False, True])
async def test_retired_declaration_releases_name_and_preserves_saved_account(tmp_path, archived):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        before = await fire(system, row)
        if archived:
            assert system.client.post(url + "/archive", headers=admin).status_code == 200
    system = system_at(tmp_path)
    system.os.company.goals[0].routines = []
    async with system.app.router.lifespan_context(system.app):
        if archived:
            assert system.client.post(url + "/restore", headers=admin).status_code == 200
            assert system.client.post(url + "/resume", headers=admin).status_code == 200
        renamed = system.client.patch(url, headers=admin, json={"name": "retired"})
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["service_account_source"] == "deployment"
        assert (await fire(system, system.db.get_schedule(row["id"])))["user_id"] == "sa:routine-worker"
        assert system.db.get_schedule_run(before["id"])["schedule_id"] == row["id"]
        for name in (None, "routine-worker"):
            chosen = system.client.patch(url, headers=admin, json={"service_account": name})
            assert chosen.json()["service_account_source"] == "api"


@pytest.mark.asyncio
async def test_restore_detects_cadence_edit_before_enable(tmp_path, monkeypatch):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert system.client.patch(url, headers=admin, json={"cron": None}).status_code == 200
        assert system.client.post(url + "/archive", headers=admin).status_code == 200
        update = system.db.update_schedule

        def edit_cadence(schedule_id, **kwargs):
            if kwargs.get("enabled") is True:
                changed = system.client.patch(
                    url, headers=admin, json={"cron": "0 * * * *", "timezone": "Europe/London"}
                )
                assert changed.status_code == 200, changed.text
            return update(schedule_id, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(system.db, "update_schedule", edit_cadence)
            result = system.client.post(url + "/restore", headers=admin)
        assert result.status_code == 409, result.text
        assert not system.db.get_schedule(row["id"])["enabled"]
        resumed = system.client.post(url + "/resume", headers=admin)
        assert resumed.status_code == 200, resumed.text
        assert system.db.get_schedule(row["id"])["next_run_at"] is not None


@pytest.mark.asyncio
async def test_new_routine_on_existing_goal_uses_declaring_owner(tmp_path):
    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        original, _, _ = routine(system)
    system = system_at(tmp_path)
    declaration = system.os.company.goals[0]
    declaration.user_id = "platform@example.com"
    declaration.routines.append(Routine(name="new", instructions="New work."))
    async with system.app.router.lifespan_context(system.app):
        assert system.db.get_schedule_by_name("docs.new", user_id="platform@example.com") is not None
        assert system.db.get_schedule_by_name("docs.review")["id"] == original["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("old_owner", [None, "admin@example.com"])
@pytest.mark.parametrize("edited", [False, True])
async def test_owner_change_keeps_unmarked_archived_declaration(tmp_path, old_owner, edited):
    system = system_at(tmp_path, account=None)
    goal = system.os.company.goals[0]
    goal.user_id = old_owner
    async with system.app.router.lifespan_context(system.app):
        old = system.db.get_schedule_by_name("docs.review", user_id=old_owner)
        url = "/company/routines/" + old["id"]
        admin = system.caller("admin", "role")
        # Tagged 3.3.0 stored no creation origin. A later API edit stamps the editor's grant.
        metadata = dict(old["payload"]["metadata"])
        metadata.pop("routine_origin")
        system.db.update_schedule(old["id"], payload={**old["payload"], "metadata": metadata})
        if edited:
            assert (
                system.client.patch(url, headers=admin, json={"instructions": "Review the release notes."}).status_code
                == 200
            )
        stored_message = system.db.get_schedule(old["id"])["payload"]["message"]
        assert system.client.post(url + "/archive", headers=admin).status_code == 200
        goal.user_id = "platform@example.com"
        goal.routines[0].service_account = "routine-worker"
        assert await _start_company(system.os)
        assert system.db.get_schedule_by_name("docs.review", user_id=goal.user_id) is None
        saved = system.db.get_schedule(old["id"])
        assert saved["payload"]["message"] == stored_message
        assert not saved["enabled"] and saved["payload"]["metadata"]["deleted_at"]
        assert old["id"] not in system.db.get_goal("docs")["metadata"]["routine_ids"]
        assert system.client.post(url + "/restore", headers=admin).json()["service_account_needs_adoption"]


@pytest.mark.asyncio
@pytest.mark.parametrize("selection", ["deployment", "routine-worker", None])
async def test_returning_declaration_respects_who_selected_account(tmp_path, selection):
    system = system_at(tmp_path)
    goal = system.os.company.goals[0]
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        declaration = goal.routines.pop()
        assert await _start_company(system.os)
        if selection != "deployment":
            assert system.client.patch(url, headers=admin, json={"service_account": selection}).status_code == 200
        declaration.service_account = "research-worker"
        goal.routines.append(declaration)
        assert await _start_company(system.os)
        current = system.client.get(url, headers=admin).json()
        if selection == "deployment":
            assert (current["service_account_source"], current["service_account"]) == ("deployment", "research-worker")
            assert (await fire(system, system.db.get_schedule(row["id"])))["user_id"] == "sa:research-worker"
        else:
            assert (current["service_account_source"], current["service_account"]) == ("api", selection)


@pytest.mark.asyncio
async def test_split_goal_declarations_rotate_both_routines(tmp_path):
    system = system_at(tmp_path)
    second = Goal(
        id="docs",
        name="Docs",
        routines=[Routine(name="summary", instructions="Summarize.", service_account="routine-worker")],
    )
    system.os.company.goals.append(second)
    async with system.app.router.lifespan_context(system.app):
        assert await _start_company(system.os)
        for goal in system.os.company.goals:
            goal.routines[0].service_account = "research-worker"
        assert await _start_company(system.os)
        for name in ("docs.review", "docs.summary"):
            row = system.db.get_schedule_by_name(name)
            binding = row["payload"][AUTHORIZATION_KEY]["routine_binding"]
            assert (binding["source"], binding["account"], binding["declared_account"]) == (
                "deployment",
                "research-worker",
                "research-worker",
            )


@pytest.mark.asyncio
async def test_unrelated_schedule_under_original_owner_allows_new_routine(tmp_path):
    from agno.scheduler import ScheduleManager

    system = system_at(tmp_path)
    goal = system.os.company.goals[0]
    declaration = goal.routines.pop()
    async with system.app.router.lifespan_context(system.app):
        old = await ScheduleManager(system.db).acreate(
            name="docs.review", endpoint="/agents/research/runs", cron="0 * * * *"
        )
        original = system.db.get_schedule(old.id)
        goal.user_id = "platform@example.com"
        goal.routines.append(declaration)
        assert await _start_company(system.os)
        new = system.db.get_schedule_by_name("docs.review", user_id=goal.user_id)
        assert new["managed_by"] == "company" and new["enabled"]
        assert system.db.get_goal("docs")["metadata"]["routine_ids"] == [new["id"]]
        assert system.db.get_schedule(old.id) == original


@pytest.mark.asyncio
async def test_archive_after_startup_indexes_bindings_keeps_routine_unlinked(tmp_path, monkeypatch):
    from agno.company import bootstrap

    system = system_at(tmp_path)
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        index = bootstrap._deployment_routines

        async def archive_after_index(db):
            marked = await index(db)
            assert system.client.post(url + "/archive", headers=admin).status_code == 200
            return marked

        monkeypatch.setattr(bootstrap, "_deployment_routines", archive_after_index)
        assert await _start_company(system.os)
        assert row["id"] not in system.db.get_goal("docs")["metadata"]["routine_ids"]
        assert not system.db.get_schedule(row["id"])["enabled"]


@pytest.mark.asyncio
async def test_sync_renews_deployment_work_but_preserves_an_api_grant(tmp_path):
    def deploy(instructions, cron, sync=True):
        system = system_at(tmp_path, instructions=instructions)
        declared = system.os.company.goals[0]
        declared.sync_on_deploy = sync
        declared.routines[0].cron = cron
        return system

    system = deploy("Review.", "0 * * * *", sync=False)
    async with system.app.router.lifespan_context(system.app):
        first_id = routine(system)[0]["id"]
    system = deploy("Review regressions.", "15 * * * *")
    async with system.app.router.lifespan_context(system.app):
        row, url, admin = routine(system)
        assert row["id"] == first_id and row["payload"]["message"].endswith("Review regressions.")
        result = await fire(system, row)
        assert (result["status"], result["user_id"]) == ("success", "sa:routine-worker")
        assert system.client.patch(url, headers=admin, json={"service_account": "research-worker"}).status_code == 200
        authorized = routine(system)[0]["payload"]
    system = deploy("Review security regressions.", "30 * * * *")
    async with system.app.router.lifespan_context(system.app):
        row = routine(system)[0]
        assert row["cron_expr"] == "30 * * * *"
        assert row["payload"] == authorized
        assert (await fire(system, row))["user_id"] == "sa:research-worker"


@pytest.mark.asyncio
async def test_inflight_executor_change_retries_all_deployment_approved_work(tmp_path):
    import time

    from agno.company.routine_binding import bound_account
    from agno.db.schemas.scheduler import ScheduleRun

    system = system_at(tmp_path, account="research-worker")
    goal = system.os.company.goals[0]
    goal.sync_on_deploy = True
    assert await _start_company(system.os)
    row = routine(system)[0]
    run = ScheduleRun(id="in-flight", schedule_id=row["id"], triggered_at=int(time.time()))
    system.db.create_schedule_run(run.to_dict())
    goal.routines[0] = goal.routines[0].model_copy(
        update={"executor_id": "research", "instructions": "Check citations."}
    )
    assert await _start_company(system.os)
    waiting = routine(system)[0]
    assert (waiting["endpoint"], waiting["payload"]) == (row["endpoint"], row["payload"])
    system.db.update_schedule_run(run.id, status="success")
    assert await _start_company(system.os)
    updated = routine(system)[0]
    assert updated["endpoint"] == "/agents/research/runs" and updated["payload"]["message"].endswith("Check citations.")
    assert bound_account(Schedule.from_dict(updated)) == "research-worker"
