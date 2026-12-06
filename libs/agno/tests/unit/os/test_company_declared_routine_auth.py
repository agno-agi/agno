"""A deployment-declared Routine can start under sign-in using only its own run authority."""

import json

import pytest
from httpx import ASGITransport, AsyncClient

from agno.company import Goal, Routine
from agno.company.bootstrap import _start_company
from agno.company.manager import CompanyManager
from agno.company.routines import _CompanyScheduleExecutor, _require_routine_goal
from agno.db.schemas.scheduler import Schedule
from agno.os.authz.run_context import restore_authorization
from agno.run import RunContext
from agno.run.authorization import AUTHORIZATION_KEY, authorization_scope, current_authorization
from agno.tools.company import CompanyTools

from .test_built_in_surfaces import _Surfaces
from .test_built_in_wildcards import _FixtureModel


@pytest.fixture
def goals():
    return [
        Goal(
            id="agno-issue-triage",
            name="Issue triage",
            routines=[Routine(name="agno-issue-intake", template="intake", cron="0 * * * *", auto_accept=False)],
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
    old = _Surfaces(tmp_path)
    old.os.company.goals = goals
    assert await _start_company(old.os)
    row = old.db.get_schedule_by_name(name)
    assert row["user_id"] is None and AUTHORIZATION_KEY not in row["payload"]

    system = _Surfaces(tmp_path)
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
    assert AUTHORIZATION_KEY not in system.db.get_schedule(row["id"])["payload"]
    response = system.client.get(f"/company/routines/{row['id']}", headers=system.caller("platform", "role"))
    assert response.json()["last_run"]["status"] == "success"
    authority = restore_authorization(system.app, seen[0].snapshot())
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
    system = _Surfaces(tmp_path)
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
        assert worker._declared_run(schedule) is schedule
