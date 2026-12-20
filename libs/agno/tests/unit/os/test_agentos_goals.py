"""Goals declarations, legacy configuration and manager defaults."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from agno.company import CompanyConfig, Product
from agno.company.routines import _AUTOMATION_SCHEDULE_ID
from agno.db.sqlite import SqliteDb
from agno.goals import Goal, Goals, Routine, Source
from agno.os import AgentOS, OSManager
from agno.os.config import AgentOSConfig
from tests.unit.os.test_mini_agent_tasks import ScriptedModel


@pytest.fixture
def db(tmp_path):
    return SqliteDb(db_file=str(tmp_path / "os.db"))


def test_old_and_new_names_share_the_same_objects(db):
    from agno import company, os

    assert Goals is os.Goals is CompanyConfig is os.CompanyConfig
    assert Goal is Product is company.Goal
    assert Routine is company.Routine and Source is company.Source
    config = CompanyConfig(db, None, [Goal(name="Docs")], cron_expr="0 1 * * *")
    agent_os = AgentOS(company=config, telemetry=False)
    assert agent_os.goals is agent_os.company is config
    assert replace(config, products=[]).goals == []
    assert config.cron == "0 1 * * *" and config.goals[0].name == "Docs"


def test_explicit_goals_without_a_manager(db, tmp_path):
    assert AgentOS(db=db, telemetry=False).goals is None
    assert AgentOS(db=db, goals=[], telemetry=False).goals.goals == []
    assert AgentOS(db=db, goals=False, telemetry=False).goals is None
    separate = SqliteDb(db_file=str(tmp_path / "goals.db"))
    config = Goals(db=separate, goals=[Goal(id="docs", name="Docs")])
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
    config = Goals(name="Acme")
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
    for options in ({}, {"goals": Goals(db=db)}, {"goals": False}):
        with pytest.raises(ValueError, match="Set a database for the manager"):
            AgentOS(manager=OSManager(model=ScriptedModel()), **options)


def test_unsupported_storage_only_disables_implicit_goals(db, caplog):
    from agno.db.in_memory import InMemoryDb

    manager = OSManager(model=ScriptedModel(), access_docs=False)
    storage = InMemoryDb()
    agent_os = AgentOS(db=storage, manager=manager, telemetry=False)
    assert agent_os.manager and agent_os.goals is None
    assert "does not support Goals" in caplog.text
    with pytest.raises(ValueError, match="supported database"):
        AgentOS(db=storage, manager=manager, goals=[])
    explicit = AgentOS(db=storage, manager=manager, goals=Goals(db=db), telemetry=False)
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


@pytest.mark.parametrize("setting", ["default", "goals", "company"])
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
    options = {} if setting == "default" else {setting: Goals()}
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
        expected = 404 if setting == "default" else 200
        assert client.get("/company/goals").status_code == 200
        assert client.get("/agents/public").status_code == 200
        assert (
            client.post("/agents/internal/runs", data={"message": "Hello", "stream": "false"}).status_code == expected
        )
        assert model.turns == (0 if setting == "default" else 1)
        agent_os.resync(app)
        for path in ("/agents/internal", "/teams/internal-team", "/workflows/internal-flow"):
            assert client.get(path).status_code == expected
        assert registry.get_agent("internal") is internal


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


@pytest.mark.parametrize("conflict", [False, True], ids=["goals-off", "notebook-conflict"])
def test_disabled_goals_skip_due_routines_without_blocking_ordinary_work(db, monkeypatch, conflict):
    import threading

    from agno.agent import Agent
    from agno.db.schemas.scheduler import Schedule
    from agno.fs import FileSystem
    from agno.scheduler import ScheduleExecutor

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

    executed = []
    ready = threading.Event()

    async def capture(self, schedule):
        executed.append(schedule.id)
        ready.set()
        return {"status": "success", "status_code": 200, "output": {}}

    monkeypatch.setattr(ScheduleExecutor, "_call_endpoint", capture)
    options = {"filesystem": FileSystem(db, namespace="company")} if conflict else {"goals": False}
    disabled = AgentOS(db=db, manager=manager, agents=[reader], scheduler=True, telemetry=False, **options)
    with TestClient(disabled.get_app()) as client:
        assert ready.wait(5)
        assert client.get("/company/goals").status_code == 404
        assert client.post(f"/schedules/{saved['id']}/trigger").status_code == 409
        assert executed == ["regular"]
        assert db.get_schedule(saved["id"]) == before
        assert db.get_schedule_runs(saved["id"])[1] == 0
    assert db.claim_due_schedule("enabled-worker")["id"] == saved["id"]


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
    with TestClient(AgentOS(goals=Goals(name="Updated"), **options).get_app()):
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
