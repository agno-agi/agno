"""Goals declarations, legacy configuration and manager defaults."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from agno.company import CompanyConfig, Product
from agno.company.routines import _AUTOMATION_SCHEDULE_ID
from agno.db.sqlite import SqliteDb
from agno.goals import Goal, GoalsConfig, Routine, Source
from agno.os import AgentOS, OSManager
from agno.os.config import AgentOSConfig
from tests.unit.os.test_mini_agent_tasks import ScriptedModel


@pytest.fixture
def db(tmp_path):
    return SqliteDb(db_file=str(tmp_path / "os.db"))


def test_old_and_new_names_share_the_same_objects(db):
    from agno import company, os

    assert GoalsConfig is os.GoalsConfig is company.GoalsConfig is CompanyConfig is os.CompanyConfig
    assert GoalsConfig.__name__ == "GoalsConfig"
    assert Goal is Product is company.Goal
    assert Routine is company.Routine and Source is company.Source
    config = CompanyConfig(db, None, [Goal(name="Docs")], cron_expr="0 1 * * *")
    agent_os = AgentOS(company=config, telemetry=False)
    assert agent_os.goals is agent_os.company is config
    assert replace(config, products=[]).goals == []
    assert config.cron == "0 1 * * *" and config.goals[0].name == "Docs"


def test_goals_variable_accepts_a_list_or_config(db):
    goals = [Goal(id="docs", name="Docs")]
    simple = AgentOS(db=db, goals=goals, telemetry=False)
    assert isinstance(simple.goals, GoalsConfig)
    assert simple.goals.goals == goals

    configured = GoalsConfig(name="Acme", goals=goals)
    advanced = AgentOS(db=db, goals=configured, telemetry=False)
    assert advanced.goals is configured
    assert advanced.goals.goals == simple.goals.goals


@pytest.mark.parametrize("with_manager", [False, True])
def test_paused_mini_agent_review_keeps_its_activation_across_startups(db, with_manager):
    review = Routine(
        name="weekly-review",
        cron="0 9 * * 1",
        timezone="Europe/London",
        instructions="Review the documentation.",
        enabled=False,
        auto_accept=False,
    )
    goal = Goal(id="docs", name="Documentation", routines=[review])
    model = ScriptedModel()

    def start():
        return AgentOS(
            db=db,
            manager=OSManager(model=model, access_docs=False) if with_manager else None,
            goals=[goal] if with_manager else GoalsConfig(model=model, goals=[goal]),
            telemetry=False,
        )

    os = start()
    with TestClient(os.get_app()) as client:
        (routine,) = client.get("/company/routines").json()["data"]
        assert routine["enabled"] is False
        assert routine["endpoint"] == "/agents/miniagent/runs"
        assert routine["target_type"] == "agent" and routine["target_id"] == "miniagent"
        assert routine["payload"]["metadata"]["auto_accept"] is False
        assert os.registry.get_agent("miniagent") is None
        path = "/company/routines/" + routine["id"]
        resumed = client.post(path + "/resume")
        assert resumed.status_code == 200
        assert resumed.json()["enabled"] is True

    with TestClient(start().get_app()) as client:
        (saved,) = client.get("/company/routines").json()["data"]
        assert saved["id"] == routine["id"]
        assert saved["enabled"] is True
        assert client.get(path).json()["enabled"] is True
    assert model.turns == 0


def test_explicit_goals_without_a_manager(db, tmp_path):
    assert AgentOS(db=db, telemetry=False).goals is None
    assert AgentOS(db=db, goals=[], telemetry=False).goals.goals == []
    assert AgentOS(db=db, goals=False, telemetry=False).goals is None
    separate = SqliteDb(db_file=str(tmp_path / "goals.db"))
    config = GoalsConfig(db=separate, goals=[Goal(id="docs", name="Docs")])
    agent_os = AgentOS(db=db, goals=config, telemetry=False)
    assert agent_os.goals is agent_os.company is config
    assert agent_os._company_db is separate
    with TestClient(agent_os.get_app()) as client:
        assert client.get("/company/goals/docs").json()["name"] == "Docs"
        assert separate.get_goal("docs")["name"] == "Docs"
        assert db.get_goal("docs") is None


@pytest.mark.parametrize("key", ["goals:", "company:\n  goals:", "company:\n  products:"])
def test_yaml_declarations_use_python_resources(db, tmp_path, key):
    path = tmp_path / "config.yaml"
    path.write_text(key + "\n    - name: Docs\n      id: docs\n")
    from_yaml = AgentOS(db=db, config=str(path), telemetry=False)
    assert from_yaml.goals.goals == [Goal(id="docs", name="Docs")]
    config = GoalsConfig(name="Acme")
    agent_os = AgentOS(db=db, config=str(path), goals=config, telemetry=False)
    assert agent_os.goals.name == "Acme" and not config.goals
    assert agent_os.goals.goals == [Goal(id="docs", name="Docs")]
    with TestClient(agent_os.get_app()) as client:
        assert client.get("/company/goals/docs").status_code == 200
        response = client.get("/config").json()
        assert "goals" not in response and response["company"] is not None


def test_reject_conflicting_settings_before_startup(db):
    goal = Goal(name="Docs")
    with pytest.raises(ValueError, match="either goals"):
        AgentOS(db=db, company=CompanyConfig(), goals=[])
    with pytest.raises(ValueError, match="code or config"):
        AgentOS(db=db, goals=[goal], config=AgentOSConfig(goals=[goal]))
    with pytest.raises(ValueError, match="company.goals"):
        AgentOS(db=db, config=AgentOSConfig(goals=[goal], company={"goals": [goal]}))
    for config in (AgentOSConfig(goals=[]), AgentOSConfig(company={})):
        with pytest.raises(ValueError, match="goals=False"):
            AgentOS(db=db, goals=False, config=config)
    with pytest.raises(TypeError, match="AgentOS.goals"):
        AgentOS(db=db, goals=True)
    with pytest.raises(ValueError, match="supported database"):
        AgentOS(goals=[goal])


def test_manager_requires_its_own_database(db):
    for options in ({}, {"goals": GoalsConfig(db=db)}, {"goals": False}):
        with pytest.raises(ValueError, match="Set a database for the manager"):
            AgentOS(manager=OSManager(model=ScriptedModel()), **options)


def test_unsupported_storage_only_disables_implicit_goals(db, caplog):
    from agno.db.in_memory import InMemoryDb

    manager = OSManager(model=ScriptedModel(), access_docs=False)
    storage = InMemoryDb()
    agent_os = AgentOS(db=storage, manager=manager, telemetry=False)
    assert agent_os.manager and agent_os.goals is None
    assert "does not support Goals" in caplog.text
    assert agent_os._goals_disabled
    assert AgentOS(db=storage, manager=manager, goals=[])._goals_disabled
    with pytest.raises(ValueError, match="supported database"):
        AgentOS(db=storage, manager=manager, goals=GoalsConfig())
    explicit = AgentOS(db=storage, manager=manager, goals=GoalsConfig(db=db), telemetry=False)
    assert explicit._company_db is db


@pytest.mark.parametrize("mounted", [False, True])
@pytest.mark.parametrize("enabled", [False, True])
def test_manager_defaults_and_opt_out(db, mounted, enabled):
    from fastapi import FastAPI

    from agno.tools.company import CompanyTools

    manager = OSManager(model=ScriptedModel(), access_docs=False)
    agent_os = AgentOS(
        db=db,
        manager=manager,
        base_app=FastAPI() if mounted else None,
        telemetry=False,
        **({} if enabled else {"goals": False}),
    )
    tools = [tool for tool in agent_os.manager.tools if isinstance(tool, CompanyTools)]
    assert len(tools) == int(enabled)
    assert (agent_os.goals is not None) is enabled
    assert (agent_os._mini_agent is not None) is enabled
    if enabled:
        assert agent_os._mini_agent.model is manager.model
    with TestClient(agent_os.get_app()) as client:
        assert client.get("/company/goals").status_code == (200 if enabled else 404)
        assert not agent_os._scheduler_enabled
        assert db.get_schedule(_AUTOMATION_SCHEDULE_ID) is None


@pytest.mark.parametrize("setting", ["default", "empty", "yaml-empty", "goals", "company"])
def test_only_explicit_goals_mount_registry_executors(db, setting):
    from agno.agent import Agent
    from agno.registry import Registry
    from agno.team import Team
    from agno.workflow import Workflow

    model = ScriptedModel()
    internal = Agent(id="internal", model=model, telemetry=False)
    team = Team(id="internal-team", members=[internal], model=ScriptedModel(), telemetry=False)
    workflow = Workflow(id="internal-flow", name="Internal", steps=[internal], telemetry=False)
    registry = Registry(agents=[internal], teams=[team], workflows=[workflow])
    options = {"default": {}, "empty": {"goals": []}, "yaml-empty": {"config": AgentOSConfig(goals=[])}}.get(
        setting, {setting: GoalsConfig()}
    )
    implicit = setting in ("default", "empty", "yaml-empty")
    agent_os = AgentOS(
        db=db,
        agents=[Agent(id="public", model=ScriptedModel(), telemetry=False)],
        registry=registry,
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        telemetry=False,
        **options,
    )
    app = agent_os.get_app()
    with TestClient(app) as client:
        expected = 404 if implicit else 200
        assert client.get("/company/goals").status_code == 200
        assert client.get("/agents/public").status_code == 200
        assert (
            client.post("/agents/internal/runs", data={"message": "Hello", "stream": "false"}).status_code == expected
        )
        assert model.turns == (0 if implicit else 1)
        agent_os.resync(app)
        for path in ("/agents/internal", "/teams/internal-team", "/workflows/internal-flow"):
            assert client.get(path).status_code == expected
        assert registry.get_agent("internal") is internal


@pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
def test_registry_only_executor_is_rejected_before_saving_work(db, kind):
    from agno.agent import Agent
    from agno.registry import Registry
    from agno.team import Team
    from agno.workflow import Workflow

    writer = Agent(id="writer", db=db, model=ScriptedModel(), telemetry=False)
    team = Team(id="internal-team", members=[writer], db=db, model=ScriptedModel(), telemetry=False)
    flow = Workflow(id="internal-flow", name="Internal", steps=[writer], db=db, telemetry=False)
    executor = {"executor_type": kind, "executor_id": {"agent": writer, "team": team, "workflow": flow}[kind].id}
    os = AgentOS(
        db=db,
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        registry=Registry(agents=[writer], teams=[team], workflows=[flow]),
        telemetry=False,
    )
    with TestClient(os.get_app()) as client:
        goal = client.post("/company/goals", json={"name": "Docs"}).json()
        routine = {"name": "review", "goal_id": goal["id"], "instructions": "Review", "cron": "0 9 * * 1"}
        result = client.post("/company/routines", json={**routine, **executor})
        assert result.status_code == 422 and f"AgentOS({kind}s=" in result.text
        assert client.get("/company/routines").json()["data"] == []
        saved = client.post("/company/routines", json=routine).json()
        url = "/company/routines/" + saved["id"]
        result = client.patch(url, json=executor)
        assert result.status_code == 422 and "not served" in result.text
        assert client.get(url).json()["endpoint"] == "/agents/miniagent/runs"

        task = {"title": "Review docs", "brief": "Check the examples.", "goal_id": goal["id"]}
        result = client.post("/company/tasks", json={**task, **executor, "status": "ready"})
        assert result.status_code == 422 and "not served" in result.text
        assert db.get_tasks()[1] == 0
        backlog = client.post("/company/tasks", json={**task, **executor}).json()
        url = f"/company/tasks/{backlog['id']}"
        result = client.post(url + "/transitions", json={"target": "ready", "reason": "Approved"})
        assert result.status_code == 409 and "not served" in result.text
        assert db.get_task(backlog["id"])["status"] == "backlog"


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_chat_rejects_private_routines_and_async_task_acceptance(db, use_async):
    import asyncio

    from agno.agent import Agent
    from agno.registry import Registry

    executor = {"executor_type": "agent", "executor_id": "writer"}
    routine = {"name": "review", "instructions": "Review docs", "cron": "0 9 * * 1", **executor}
    model = ScriptedModel(
        [
            ("create_company_goal", {"name": "Docs", "routines": [routine]}),
            ("add_company_task", {"title": "Draft", "brief": "Write the notes", "start": False, **executor}),
        ]
    )
    writer = Agent(id="writer", db=db, model=ScriptedModel(), telemetry=False)
    os = AgentOS(
        db=db, registry=Registry(agents=[writer]), manager=OSManager(model=model, access_docs=False), telemetry=False
    )
    with TestClient(os.get_app()):
        if use_async:
            result = await os.manager.arun("Set up the work", user_id="ana")
        else:
            result = await asyncio.to_thread(os.manager.run, "Set up the work", user_id="ana")
            assert "Adding accepted work needs an asynchronous run" in result.content
        assert result.content.count("not served") == (2 if use_async else 1), result.content
        assert db.get_goals()[1] == db.get_tasks()[1] == db.get_schedules()[1] == 0
        assert writer.model.turns == 0


def test_saved_routine_reports_private_executor_and_can_be_repaired(db):
    from agno.agent import Agent
    from agno.registry import Registry

    writer = Agent(id="writer", db=db, model=ScriptedModel(), telemetry=False)
    manager = OSManager(model=ScriptedModel(), access_docs=False)
    registry = Registry(agents=[writer])
    original = AgentOS(db=db, manager=manager, registry=registry, company=CompanyConfig(), telemetry=False)
    with TestClient(original.get_app()) as client:
        goal = client.post("/company/goals", json={"name": "Docs"}).json()
        routine = client.post(
            "/company/routines",
            json={
                "name": "review",
                "goal_id": goal["id"],
                "instructions": "Review",
                "cron": "0 9 * * 1",
                "executor_type": "agent",
                "executor_id": "writer",
            },
        ).json()
        saved = db.get_schedule(routine["id"])
    url = f"/company/routines/{routine['id']}"
    implicit = AgentOS(db=db, manager=manager, registry=registry, telemetry=False)
    with TestClient(implicit.get_app()) as client:
        assert client.get("/agents/writer").status_code == 404
        row = client.get(url).json()
        assert row["enabled"] and "writer" in row["executor_unavailable_reason"]
        assert client.get("/company/routines").json()["data"][0]["executor_unavailable_reason"]
        assert client.post(url + "/trigger").status_code == 409
        assert db.get_schedule(routine["id"]) == saved
        assert db.get_schedule_runs(routine["id"])[1] == 0
        assert client.post(url + "/pause").status_code == 200
        assert client.post(url + "/resume").status_code == 409
        repaired = client.patch(url, json={"executor_id": "miniagent"})
        assert repaired.status_code == 200, repaired.text
        assert not repaired.json().get("executor_unavailable_reason")
        assert client.post(url + "/resume").status_code == 200


def test_manager_run_permission_does_not_grant_goals_access(db):
    from agno.os import Authorization
    from tests.unit.os.test_mini_agent_tasks import SECRET, headers

    model = ScriptedModel([("list_company_goals", {}), ("create_company_goal", {"name": "Forbidden"})])
    agent_os = AgentOS(
        id="mini-agent-tasks",
        db=db,
        manager=OSManager(model=model, access_docs=False),
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256"),
        user_isolation=True,
        telemetry=False,
    )
    limited = headers(["teams:superagent:run"])
    with TestClient(agent_os.get_app()) as client:
        admin = headers(["agent_os:admin"])
        assert client.post("/company/goals", headers=admin, json={"name": "Private docs"}).status_code == 201
        assert client.get("/company/goals", headers=limited).status_code == 403
        assert client.post("/company/goals", headers=limited, json={"name": "Forbidden"}).status_code == 403
        response = client.post(
            "/teams/superagent/runs", headers=limited, data={"message": "List and create Goals", "stream": "false"}
        )
        assert response.status_code == 200
        assert "Private docs" not in response.text
        assert [goal["name"] for goal in client.get("/company/goals", headers=admin).json()["data"]] == ["Private docs"]


@pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
@pytest.mark.parametrize("missing", [False, True])
def test_unserved_worker_leaves_due_routine_for_serving_worker(tmp_path, monkeypatch, kind, missing):
    import asyncio

    from agno.agent import Agent
    from agno.db.schemas.scheduler import Schedule
    from agno.registry import Registry
    from agno.scheduler import ScheduleExecutor, SchedulePoller
    from agno.team import Team
    from agno.workflow import Workflow

    def worker(*, served=False, legacy=False):
        db = SqliteDb(db_file=str(tmp_path / "shared.db"))
        writer = Agent(id="writer", db=db, model=ScriptedModel(), telemetry=False)
        team = Team(id="editors", members=[writer], db=db, model=ScriptedModel(), telemetry=False)
        flow = Workflow(id="publish", name="Publish", steps=[writer], db=db, telemetry=False)
        registry = Registry(agents=[writer], teams=[team], workflows=[flow])
        options = {kind + "s": getattr(registry, kind + "s")} if served else {}
        if legacy:
            options["company"] = CompanyConfig()
        return AgentOS(
            db=db,
            manager=OSManager(model=ScriptedModel(), access_docs=False),
            registry=Registry() if missing and not served and not legacy else registry,
            scheduler=not legacy,
            telemetry=False,
            **options,
        )

    executor_id = {"agent": "writer", "team": "editors", "workflow": "publish"}[kind]
    original = worker(legacy=True)
    with TestClient(original.get_app()) as client:
        goal = client.post("/company/goals", json={"name": "Docs"}).json()
        response = client.post(
            "/company/routines",
            json={
                "name": "review",
                "goal_id": goal["id"],
                "instructions": "Review",
                "cron": "0 9 * * 1",
                "executor_type": kind,
                "executor_id": executor_id,
            },
        )
        assert response.status_code == 201, response.text
        routine_id = response.json()["id"]

    private = worker()
    serving = worker(served=True)
    db = serving.db
    db.update_schedule(routine_id, next_run_at=1)
    due = db.get_schedule(routine_id)
    db.create_schedule(
        Schedule(id="regular", name="Regular", cron="0 9 * * 1", endpoint="/health", next_run_at=2).to_dict()
    )

    # Run one full poll on each worker in order. Stub only the final HTTP dispatch.
    async def poll_once(poller):
        poller._running = True
        await poller._poll_once()
        await asyncio.gather(*poller._in_flight)

    dispatched = []

    async def capture(self, schedule):
        dispatched.append(schedule.id)
        return {"status": "success", "status_code": 200, "output": {}}

    monkeypatch.setattr(SchedulePoller, "start", poll_once)
    monkeypatch.setattr(ScheduleExecutor, "_call_endpoint", capture)
    with TestClient(private.get_app()) as client:
        url = f"/company/routines/{routine_id}"
        assert "not served" in client.get(url).json()["executor_unavailable_reason"]
        assert client.post(url + "/trigger").status_code == 409
        assert dispatched == ["regular"]
        assert db.get_schedule(routine_id) == due
        assert db.get_schedule_runs(routine_id)[1] == 0
    with TestClient(serving.get_app()):
        assert dispatched == ["regular", routine_id]
        assert db.get_schedule_runs(routine_id)[0][0]["status"] == "success"
        assert db.get_schedule(routine_id)["next_run_at"] > due["next_run_at"]


def test_upgrade_preserves_manual_edits_and_paused_work(db, monkeypatch):
    from unittest.mock import AsyncMock

    from agno.scheduler import SchedulePoller

    # Exercise lifespan reconciliation without running any scheduled work.
    monkeypatch.setattr(SchedulePoller, "start", AsyncMock())
    manager = OSManager(model=ScriptedModel(), access_docs=False)
    routine = Routine(name="review", instructions="Review docs", cron="0 9 * * 1", enabled=False)
    goal = Goal(id="docs", name="Docs", routines=[routine])
    legacy = AgentOS(db=db, manager=manager, company=CompanyConfig(goals=[goal]), scheduler=True, telemetry=False)
    with TestClient(legacy.get_app()) as client:
        assert client.patch("/company/goals/docs", json={"objective": "Edited by operator"}).status_code == 200
        from agno.company import CompanyManager

        task = CompanyManager(db).create_task(goal_id="docs", title="Review examples", brief="Check the examples.")
        schedule = db.get_schedule_by_name("docs.review")
        assert not schedule["enabled"]
    automation = db.get_schedule(_AUTOMATION_SCHEDULE_ID)
    disabled = AgentOS(db=db, manager=manager, goals=False, scheduler=True, telemetry=False)
    with TestClient(disabled.get_app()):
        assert db.get_schedule(_AUTOMATION_SCHEDULE_ID) == automation
    upgraded = AgentOS(db=db, manager=manager, scheduler=True, telemetry=False)
    with TestClient(upgraded.get_app()) as client:
        assert db.get_schedule(_AUTOMATION_SCHEDULE_ID)["enabled"]
        assert client.get("/company/goals/docs").json()["objective"] == "Edited by operator"
        assert client.get(f"/company/tasks/{task['id']}").json()["title"] == "Review examples"
        assert len(client.get("/company/routines").json()["data"]) == 1
        assert not db.get_schedule(schedule["id"])["enabled"]


@pytest.mark.parametrize("conflict", ["goals-off", "notebook-conflict", "unsupported"])
def test_disabled_goals_skip_due_routines_without_blocking_ordinary_work(db, monkeypatch, conflict):
    import asyncio
    import threading

    from agno.agent import Agent
    from agno.db.schemas.scheduler import PROACTIVE_SCHEDULE_ID, Schedule
    from agno.fs import FileSystem
    from agno.os import Proactive
    from agno.os.manager.proactive import _ensure_proactive_schedule
    from agno.scheduler import ScheduleExecutor
    from tests.unit.os.test_super_agent_proactive import FakeSlack

    manager = OSManager(model=ScriptedModel(), access_docs=False)
    reader = Agent(id="reader", model=ScriptedModel(), telemetry=False)
    routine = Routine(
        name="review", instructions="Review docs", cron="0 9 * * 1", executor_type="agent", executor_id="reader"
    )
    docs = Goal(id="docs", name="Docs", routines=[routine])
    original = AgentOS(db=db, manager=manager, agents=[reader], goals=[docs], telemetry=False)
    with TestClient(original.get_app()):
        saved = db.get_schedule_by_name("docs.review")
        db.update_schedule(saved["id"], next_run_at=1)
        before = db.get_schedule(saved["id"])
        db.create_schedule(
            Schedule(id="regular", name="Regular", cron="0 9 * * 1", endpoint="/health", next_run_at=2).to_dict()
        )

    # Another scheduler worker owns the proactive Slack check on the same database.
    slack = AgentOS(
        db=db,
        manager=OSManager(model=ScriptedModel(), access_docs=False, proactive=Proactive(channel="#agentos")),
        scheduler=True,
        telemetry=False,
    )
    slack.interfaces.append(FakeSlack(slack.manager))
    asyncio.run(_ensure_proactive_schedule(slack))
    db.update_schedule(PROACTIVE_SCHEDULE_ID, next_run_at=1)
    proactive = db.get_schedule(PROACTIVE_SCHEDULE_ID)
    assert proactive["enabled"] and proactive["managed_by"] is None
    executed = []
    ready = threading.Event()

    async def capture(self, schedule):
        executed.append(schedule.id)
        ready.set()
        return {"status": "success", "status_code": 200, "output": {}}

    monkeypatch.setattr(ScheduleExecutor, "_call_endpoint", capture)
    options = {}
    if conflict == "unsupported":
        from agno.db.base import BaseDb

        monkeypatch.setattr(SqliteDb, "create_goal", BaseDb.create_goal)
    elif conflict == "notebook-conflict":
        options["filesystem"] = FileSystem(db, namespace="company")
    else:
        options["goals"] = False
    disabled = AgentOS(db=db, manager=manager, agents=[reader], scheduler=True, telemetry=False, **options)
    with TestClient(disabled.get_app()) as client:
        assert ready.wait(5)
        assert client.get("/company/goals").status_code == 404
        assert client.post(f"/schedules/{saved['id']}/trigger").status_code == 409
        assert client.post(f"/schedules/{PROACTIVE_SCHEDULE_ID}/trigger").status_code == 409
        assert executed == ["regular"]
        assert db.get_schedule(saved["id"]) == before
        assert db.get_schedule_runs(saved["id"])[1] == 0
    assert db.get_schedule(PROACTIVE_SCHEDULE_ID) == proactive
    assert db.get_schedule_runs(PROACTIVE_SCHEDULE_ID)[1] == 0
    assert {db.claim_due_schedule("enabled-worker")["id"] for _ in range(2)} == {saved["id"], PROACTIVE_SCHEDULE_ID}


def test_implicit_manager_startup_keeps_explicit_settings(db, monkeypatch):
    from unittest.mock import AsyncMock

    from agno.scheduler import SchedulePoller

    monkeypatch.setattr(SchedulePoller, "start", AsyncMock())
    manager = OSManager(model=ScriptedModel(), access_docs=False)
    options = dict(db=db, manager=manager, scheduler=True, telemetry=False)
    config = CompanyConfig(name="Acme", description="Books", cron="0 9 * * 1")
    with TestClient(AgentOS(company=config, **options).get_app()):
        initial = db.get_company()
    # Removing Company pauses the automation schedule without replacing its cadence.
    with TestClient(AgentOS(db=db, scheduler=True, telemetry=False).get_app()):
        disabled = db.get_schedule(_AUTOMATION_SCHEDULE_ID)
        assert not disabled["enabled"] and disabled["disabled_reason"] == "company_off"
        assert disabled["cron_expr"] == config.cron
    with TestClient(AgentOS(**options).get_app()) as client:
        assert db.get_company() == initial
        resumed = db.get_schedule(_AUTOMATION_SCHEDULE_ID)
        assert resumed["enabled"] and resumed["disabled_reason"] is None
        assert resumed["cron_expr"] == config.cron
        assert client.post(f"/schedules/{_AUTOMATION_SCHEDULE_ID}/disable").status_code == 200
        paused = db.get_schedule(_AUTOMATION_SCHEDULE_ID)
        assert not paused["enabled"] and paused["disabled_reason"] is None
    with TestClient(AgentOS(**options).get_app()):
        assert db.get_schedule(_AUTOMATION_SCHEDULE_ID) == paused
    with TestClient(AgentOS(goals=GoalsConfig(name="Updated"), **options).get_app()):
        assert db.get_company()["name"] == "Updated"
        assert not db.get_schedule(_AUTOMATION_SCHEDULE_ID)["enabled"]
        assert db.get_schedule(_AUTOMATION_SCHEDULE_ID)["cron_expr"] == "0 * * * *"


@pytest.mark.parametrize(
    "owner",
    ["notes", "declared", "agent", "tool", "stored", "shorthand", "template", "generated", "generated-template"],
)
def test_implicit_goals_never_take_over_a_shared_application_namespace(db, owner, caplog):
    from agno.agent import Agent
    from agno.fs import FileSystem

    files = FileSystem(db, namespace="company", user_scoped=False)
    manager = OSManager(model=ScriptedModel(), access_docs=False)
    options = {}
    if owner == "notes":
        manager.notes = files
    elif owner == "declared":
        options["filesystem"] = files
    elif owner == "agent":
        options["agents"] = [Agent(filesystem=files)]
    elif owner == "shorthand":
        options["agents"] = [Agent(id="company", filesystem=True)]
    elif owner == "template":
        options["agents"] = [Agent(id="company", filesystem=FileSystem(db, namespace="{agent_id}"))]
    elif owner in ("generated", "generated-template"):
        store = True if owner == "generated" else FileSystem(db, namespace="{agent_id}")
        options["agents"] = [Agent(name="Company", filesystem=store)]
    elif owner == "tool":
        options["agents"] = [Agent(tools=[files.tools()])]
    else:
        files.write("wiki/brief.md", "Private notes")

    os = AgentOS(db=db, manager=manager, telemetry=False, **options)
    assert os.goals is None and os.manager is not None
    assert caplog.text.count("Goals disabled: the 'company' file namespace") == 1
    assert files._resolve_from_context(agent=Agent(id="reader")).namespace == "company"
    with TestClient(os.get_app()) as client:
        assert client.get("/company/wiki/brief.md").status_code == 404
        assert db.get_company() is None
        if owner.startswith("generated"):
            agent = options["agents"][0]
            assert agent.id == "company"
            notebook = agent.filesystem_instance._resolve_from_context(agent=agent, user_id="alice")
            notebook.write("note.md", "Private")
            assert notebook.read("note.md") == "Private"
        if owner == "stored":
            assert files.read("wiki/brief.md") == "Private notes"


def test_implicit_goals_do_not_hide_a_user_scoped_store_in_the_file_browser(db):
    from agno.fs import FileSystem
    from agno.os import Authorization
    from tests.unit.os.routers.test_filesystem_router import JWT_SECRET, OS_ID, _headers

    private = FileSystem(db, namespace="company", user_scoped=True)
    private.resolve(user_id="alice").write("note.md", "Private")
    options = dict(
        db=db,
        id=OS_ID,
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        authorization=Authorization(verification_keys=[JWT_SECRET], algorithm="HS256"),
        filesystem=private,
        user_isolation=True,
        telemetry=False,
    )
    os = AgentOS(**options)
    assert os.goals is None
    with TestClient(os.get_app()) as client:

        def files(user):
            return client.get("/filesystem/files", headers=_headers(user)).json()["entries"]

        assert [entry["path"] for entry in files("alice")] == ["note.md"]
        assert files("bob") == []


def test_separate_notebook_and_unserved_private_files_do_not_collide(db, tmp_path):
    from agno.fs import FileSystem

    other = SqliteDb(db_file=str(tmp_path / "notes.db"))
    notes = FileSystem(other, namespace="company", user_scoped=False)
    private = FileSystem(db, namespace="company", user_scoped=True)
    manager = OSManager(model=ScriptedModel(), notes=notes, access_docs=False)
    private.resolve(user_id="alice").write("note.md", "Private")
    agent_os = AgentOS(db=db, manager=manager, telemetry=False)
    assert private.resolve(user_id="alice").read("note.md") == "Private"
    assert agent_os.goals is not None


@pytest.mark.parametrize("team_options", [{"id": "company"}, {"name": "Company"}])
def test_team_template_keeps_its_namespace(db, team_options):
    from agno.agent import Agent
    from agno.fs import FileSystem
    from agno.team import Team

    files = FileSystem(db, namespace="{team_id}", user_scoped=False)
    team = Team(**team_options, members=[Agent(id="writer")], model=ScriptedModel(), tools=[files.tools()])
    os = AgentOS(db=db, manager=OSManager(model=ScriptedModel(), access_docs=False), teams=[team], telemetry=False)
    assert os.goals is None
    assert files._resolve_from_context(team=team).namespace == "company"


def test_rejected_first_write_preserves_startup_rules(db):
    from agno.company.filesystem import company_folder
    from agno.fs.errors import VersionConflictError

    os = AgentOS(db=db, manager=OSManager(model=ScriptedModel(), access_docs=False), telemetry=False)
    wiki = company_folder(db, "wiki", config=os.company)
    with pytest.raises(VersionConflictError):
        wiki.write("x.md", "x", expected_version=42)
    assert db.get_company() is None
    with TestClient(os.get_app()) as client:
        assert client.get("/company/wiki/rules.md").status_code == 200


def test_direct_append_preserves_explicit_details(db):
    from agno.company.filesystem import company_folder

    owner = AgentOS(db=db, company=CompanyConfig(name="Acme", description="Books"), telemetry=False)
    AgentOS(db=db, manager=OSManager(model=ScriptedModel(), access_docs=False), telemetry=False)
    wiki = company_folder(db, "wiki", config=owner.company)
    wiki.append("x.md", "hello")
    assert db.get_company()["name"] == "Acme"
    assert wiki.read("x.md") == "hello\n"


def test_scheduler_refreshes_published_studio_routes(db, monkeypatch):
    from agno.company.execution import _served_routine_endpoints, _unserved_executor_reason
    from agno.db.base import ComponentType

    os = AgentOS(db=db, manager=OSManager(model=ScriptedModel(), access_docs=False), telemetry=False)
    with TestClient(os.get_app()):
        assert "/agents/miniagent/runs" in _served_routine_endpoints(os)["company"]
        for stage in ("draft", "published"):
            db.create_component_with_config(
                component_id=stage, component_type=ComponentType.AGENT, name=stage, config={}, stage=stage
            )
        endpoints = _served_routine_endpoints(os)["company"]
        assert "/agents/published/runs" in endpoints
        assert "/agents/published/runs/" in endpoints
        assert "/agents/draft/runs" not in endpoints
        assert _unserved_executor_reason(os, "agent", "published") is None
        assert _unserved_executor_reason(os, "agent", "draft")

        def unavailable(**kwargs):
            raise RuntimeError("Catalog unavailable")

        monkeypatch.setattr(db, "list_components", unavailable)
        endpoints = _served_routine_endpoints(os)["company"]
        assert "/agents/published/runs" not in endpoints
        assert "/agents/miniagent/runs" in endpoints


def test_direct_manager_files_use_the_writing_os_config(db):
    from agno.tools.company_files import CompanyFileTools

    first = AgentOS(
        db=db,
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        goals=GoalsConfig(name="First", description="First owner"),
        telemetry=False,
    )
    second = AgentOS(
        db=db,
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        goals=GoalsConfig(name="Second"),
        telemetry=False,
    )

    def files(os):
        return next(tool.files for tool in os.manager.tools if isinstance(tool, CompanyFileTools))

    assert db.get_company() is None
    files(first).write("wiki/a.md", "one", expected_version=0)
    files(second).write("wiki/b.md", "two", expected_version=0)
    assert db.get_company()["name"] == "First"
    assert db.get_company()["description"] == "First owner"


def test_standalone_append_does_not_inherit_an_unrelated_os(db):
    from agno.company.filesystem import company_folder

    AgentOS(db=db, goals=GoalsConfig(name="Unrelated"), telemetry=False)
    wiki = company_folder(db, "wiki")
    wiki.append("standalone.md", "hello")
    assert wiki.read("standalone.md") == "hello\n"
    assert db.get_company() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_standalone_task_write_keeps_application_notebook_private_after_restart(tmp_path, use_async):
    from agno.company import CompanyManager
    from agno.company.files import CompanyFiles
    from agno.db.sqlite import AsyncSqliteDb
    from agno.fs import FileSystem

    path = str(tmp_path / "notebook.db")
    db = SqliteDb(db_file=path)
    manager = OSManager(model=ScriptedModel(), access_docs=False)
    try:
        notebook = FileSystem(db, namespace="company", user_scoped=False)
        notebook.write("wiki/app.md", "Application notes")
        assert AgentOS(db=db, manager=manager, telemetry=False).goals is None
        task = CompanyManager(db).create_task(title="Review", brief="Check the examples.")
        output = f"tasks/{task['id']}/output.md"
        if use_async:
            async_db = AsyncSqliteDb(db_file=path)
            try:
                await CompanyFiles(async_db).awrite(output, "Done", expected_version=0)
            finally:
                await async_db.close()
        else:
            CompanyFiles(db).write(output, "Done", expected_version=0)
    finally:
        db.close()

    reopened = SqliteDb(db_file=path)
    try:
        restarted = AgentOS(db=reopened, manager=manager, telemetry=False)
        with TestClient(restarted.get_app()) as client:
            assert client.get("/company/wiki/app.md").status_code == 404
            assert restarted.goals is None
            assert reopened.get_company() is None
        assert FileSystem(reopened, namespace="company", user_scoped=False).read("wiki/app.md") == "Application notes"
        assert CompanyFiles(reopened).read(output)["content"] == "Done"
    finally:
        reopened.close()


def test_standalone_task_write_leaves_initialization_to_explicit_startup(db):
    from agno.company import CompanyManager
    from agno.company.files import CompanyFiles

    task = CompanyManager(db).create_task(title="Review", brief="Check the examples.")
    CompanyFiles(db).write(f"tasks/{task['id']}/output.md", "Done", expected_version=0)
    assert db.get_company() is None
    with TestClient(AgentOS(db=db, goals=GoalsConfig(name="Acme"), telemetry=False).get_app()) as client:
        assert client.get("/company/wiki/rules.md").status_code == 200
        assert db.get_company()["name"] == "Acme"


@pytest.mark.asyncio
async def test_direct_async_files_claim_only_successful_writes(tmp_path):
    from agno.company.files import CompanyFiles
    from agno.db.sqlite import AsyncSqliteDb
    from agno.fs.errors import VersionConflictError

    db = AsyncSqliteDb(db_file=str(tmp_path / "async.db"))
    try:
        files = CompanyFiles(db, config=GoalsConfig(name="Async owner"))
        with pytest.raises(VersionConflictError):
            await files.awrite("wiki/async.md", "x", expected_version=5)
        assert await db.get_company() is None
        await files.awrite("wiki/async.md", "x", expected_version=0)
        assert (await db.get_company())["name"] == "Async owner"
    finally:
        await db.close()


def test_company_insert_failure_rolls_back_first_file(db, monkeypatch):
    from agno.company.files import CompanyFiles
    from agno.company.filesystem import company_folder

    files = CompanyFiles(db, config=GoalsConfig(name="Acme"))

    def fail(*args, **kwargs):
        raise RuntimeError("Company insert failed")

    with monkeypatch.context() as patch:
        patch.setattr("agno.db.sql.company.insert_company_if_missing", fail)
        with pytest.raises(RuntimeError, match="Company insert failed"):
            files.write("wiki/notes.md", "hello", expected_version=0)
    assert db.get_company() is None
    assert company_folder(db, "wiki").list() == []
    files.write("wiki/notes.md", "retry", expected_version=0)
    assert db.get_company()["name"] == "Acme"


def test_concurrent_direct_writers_preserve_one_company(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from agno.company.files import CompanyFiles
    from agno.company.filesystem import company_folder

    path = str(tmp_path / "shared.db")
    handles = [SqliteDb(db_file=path), SqliteDb(db_file=path)]
    names = ["Acme", "Books"]
    ready = Barrier(2)

    def write(db, name):
        original = db.get_company

        def concurrent_read():
            row = original()
            ready.wait(timeout=10)
            return row

        monkeypatch.setattr(db, "get_company", concurrent_read)
        CompanyFiles(db, config=GoalsConfig(name=name, description=name)).write(
            f"wiki/{name}.md", name, expected_version=0
        )

    try:
        company_folder(handles[0], "wiki").list()
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(write, handles, names))
    finally:
        for db in handles:
            db.close()

    reopened = SqliteDb(db_file=path)
    try:
        row = reopened.get_company()
        assert row["name"] in names and row["description"] == row["name"]
        os = AgentOS(db=reopened, manager=OSManager(model=ScriptedModel(), access_docs=False), telemetry=False)
        assert os.goals is not None
        wiki = company_folder(reopened, "wiki")
        for name in names:
            assert wiki.read(name + ".md") == name
    finally:
        reopened.close()


def test_mini_agent_task_files_use_the_owning_goals(db):
    from agno.company import CompanyManager
    from agno.tools.company_files import CompanyFileTools

    owner = AgentOS(db=db, goals=GoalsConfig(name="Mini owner", model=ScriptedModel()), telemetry=False)
    task = CompanyManager(db).create_task(title="Review", brief="Check the examples.")
    files = next(tool.files for tool in owner._mini_agent.tools if isinstance(tool, CompanyFileTools))
    assert db.get_company() is None
    files.write(f"tasks/{task['id']}/notes.md", "review", expected_version=0)
    assert db.get_company()["name"] == "Mini owner"
