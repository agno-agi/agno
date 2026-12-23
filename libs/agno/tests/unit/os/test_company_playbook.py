"""Company playbook, bounded tools, Super Agent's Company chat and Mini Agent contracts."""

import contextvars
import inspect
import json

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.manager.prompts import COMPANY_INSTRUCTIONS
from agno.registry import Registry
from agno.registry._reserved import MANAGER_TEAM_ID, MINI_AGENT_ID
from agno.run import RunContext
from agno.tools.company import CompanyTools


@pytest.mark.parametrize("manager", [False, True])
def test_mini_agent_assembly_and_model_precedence(tmp_path, manager):
    db = SqliteDb(db_file=str(tmp_path / "os.db"))
    first, override = OpenAIResponses(id="first"), OpenAIResponses(id="override")
    registry = Registry(models=[first])
    os = AgentOS(
        db=db,
        registry=registry,
        company=CompanyConfig(model=override),
        manager=OSManager(access_docs=False) if manager else None,
        telemetry=False,
    )
    pm = os._mini_agent
    assert pm.id == MINI_AGENT_ID and pm.model is override
    # Mini Agent keeps no decision log: it neither writes Company decisions nor recalls them.
    assert pm.learning is None
    assert pm not in registry.agents and not registry.tools
    assert sum(agent is pm for agent in os._agents) == 1
    if manager:
        # Super Agent holds its own CompanyTools and has no Mini Agent member.
        assert all(m.id != MINI_AGENT_ID for m in os.manager.members)
        leader_tools = [t for t in os.manager.tools if isinstance(t, CompanyTools)]
        assert len(leader_tools) == 1 and leader_tools[0] is not pm.tools.routine[0]
        assert "summarize_company_goal" not in leader_tools[0].functions
        assert "refresh_company_goal" not in leader_tools[0].functions
        assert COMPANY_INSTRUCTIONS in os.manager.instructions.base
    os.resync(os.get_app())
    assert pm not in registry.agents and not registry.tools
    tools = pm.tools.routine[0]
    assert {"create_company_goal", "create_goal_routine"} <= tools.functions.keys()
    assert tools.registry is registry
    assert not any("schedule" in name or "transition" in name for name in tools.functions)
    assert "log_company_decision" not in tools.functions
    # Summary and refresh Routines run here, so Mini Agent holds both.
    assert "summarize_company_goal" in tools.functions
    assert "refresh_company_goal" in tools.functions
    assert "summarize_company_goal" in CompanyTools(db, summary_tools=True).functions
    inherited = AgentOS(db=db, registry=Registry(models=[first, override]), company=CompanyConfig(), telemetry=False)
    assert inherited._mini_agent.model is first
    with pytest.raises(ValueError, match="cron_expr"):
        CompanyConfig(cron_expr="")


def test_company_tools_published_only_over_mcp_are_bound(tmp_path):
    from agno.os import MCPConfig

    db = SqliteDb(db_file=str(tmp_path / "mcp.db"))
    registry = Registry(agents=[Agent(id="reader")])
    exposed, explicit = CompanyTools(db), CompanyTools(db, registry=Registry())
    AgentOS(
        db=db,
        registry=registry,
        company=CompanyConfig(automation_history_retention_days=7),
        mcp=MCPConfig(tools=[exposed, explicit]),
        telemetry=False,
    )
    assert exposed.registry is registry and exposed._schedule_db is db
    assert exposed._automation_history_retention_days == 7
    assert explicit.registry is not registry


def test_no_model_manual_api_and_disabled_company(tmp_path, caplog):
    db = SqliteDb(db_file=str(tmp_path / "no-model.db"))
    os = AgentOS(db=db, company=CompanyConfig(), telemetry=False)
    assert not any("Super Agent cannot run Routines" in record.message for record in caplog.records)
    assert os._mini_agent is None and "GoalsConfig(model=" in os._mini_agent_unavailable_reason
    assert any(c.name == "company" and c.status == "WARN" for c in os.run_diagnostics().checks)
    assert TestClient(os.get_app()).post("/company/decisions", json={"decision": "manual"}).status_code == 201
    disabled = AgentOS(db=db, telemetry=False)
    assert not any(getattr(route, "path", "").startswith("/company") for route in disabled.get_app().routes)
    with pytest.raises(ValueError, match="reserved"):
        AgentOS(db=db, agents=[Agent(id=MINI_AGENT_ID)], telemetry=False)
    with pytest.raises(ValueError, match="reserved"):
        Registry(agents=[Agent(id=MINI_AGENT_ID)])


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_tools_identity_fence_and_learning(tmp_path, use_async):
    db = SqliteDb(db_file=str(tmp_path / "tools.db"))
    from agno.agent import Agent

    manager = CompanyManager(db, registry=Registry(agents=[Agent(id="writer")]))
    goal = manager.create(name="SDK", user_id="alice")
    project = manager.create_project(goal_id=goal["id"], name="Release", user_id="alice")
    tools = CompanyTools(db, user_isolation=True)
    alice = RunContext(run_id="r", session_id="s", user_id="alice")
    bob = RunContext(run_id="r2", session_id="s2", user_id="bob")

    async def invoke(name, *args, **kwargs):
        fn = getattr(tools, ("a" if use_async else "") + name)
        return await fn(*args, **kwargs) if use_async else fn(*args, **kwargs)

    renamed = json.loads(await invoke("edit_company_project", project["id"], "Launch", "Ship", _agno_run_context=bob))
    assert renamed["name"] == "Launch" and renamed["user_id"] == "alice"
    manager.transition_project(project_id=project["id"], target="active", reason="Approved")
    task = json.loads(
        await invoke("propose_company_task", goal["id"], "Draft", project_id=project["id"], _agno_run_context=alice)
    )
    assert task["status"] == "backlog" and task["user_id"] == "alice"
    assert json.loads(await invoke("list_company_tasks", _agno_run_context=bob))["meta"]["total_count"] == 1
    # Edits are collaborative, as on PATCH /company/tasks; ownership does not move.
    edited = json.loads(await invoke("edit_company_task", task["id"], "Draft v2", "bob's", _agno_run_context=bob))
    assert edited["title"] == "Draft v2" and edited["user_id"] == "alice"
    await invoke("edit_company_task", task["id"], "Draft", "better", _agno_run_context=alice)
    manager.transition_task(
        task_id=task["id"],
        target="ready",
        reason="approved",
        executor_type="agent",
        executor_id="writer",
        accepted_by="alice",
    )
    # After acceptance the brief is part of what was accepted. The title still changes.
    with pytest.raises(ValueError, match="Accepted task scope requires a return to Backlog"):
        await invoke("edit_company_task", task["id"], "changed", "yes", _agno_run_context=alice)
    accepted_edit = json.loads(
        await invoke("edit_company_task", task["id"], "changed", "better", _agno_run_context=alice)
    )
    assert accepted_edit["title"] == "changed" and accepted_edit["brief"] == "better"
    assert accepted_edit["status"] == "ready" and accepted_edit["executor_id"] == "writer"
    await invoke("update_goal_status", goal["id"], "draft ready", 0, _agno_run_context=alice)
    entry = json.loads(
        await invoke("log_company_decision", "Draft first", reasoning="review needed", _agno_run_context=alice)
    )
    assert entry["user_id"] == "alice" and entry["session_id"] == "s"
    assert entry["agent_id"] is None
    assert manager.list_decisions(agent_id=MINI_AGENT_ID, session_id="s")[1] == 0
    for function in tools.get_async_functions().values():
        function.process_entrypoint()
        properties = function.parameters.get("properties", {})
        if function.name == "log_company_decision":
            assert "agent_id" not in properties
        assert not {"user_id", "_agno_run_context", "owner", "auto_accept", "accepted_by"} & set(properties)
        if function.name != "create_company_goal":
            assert "sources" not in properties
    with pytest.raises(PermissionError):
        await invoke("propose_company_task", goal["id"], "anonymous", project_id=project["id"])


def _task_at(tmp_path, stage):
    db = SqliteDb(db_file=str(tmp_path / "edit.db"))
    manager = CompanyManager(db, registry=Registry(agents=[Agent(id="writer")]))
    goal = manager.create(name="SDK")
    project = manager.create_project(goal_id=goal["id"], name="Release")
    manager.transition_project(project_id=project["id"], target="active", reason="Approved")
    task = manager.create_task(goal_id=goal["id"], project_id=project["id"], title="Draft", brief="Original")
    if stage != "backlog":
        accept = {"executor_type": "agent", "executor_id": "writer", "accepted_by": "alice"} if stage == "ready" else {}
        manager.transition_task(task_id=task["id"], target=stage, reason="Move", **accept)
    return db, manager, manager.get_task(task["id"])


async def _edit_task(tools, use_async, context, task_id):
    if use_async:
        return await tools.aedit_company_task(task_id, "Rewritten", "Rewritten brief", _agno_run_context=context)
    return tools.edit_company_task(task_id, "Rewritten", "Rewritten brief", _agno_run_context=context)


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("routine", [False, True], ids=["executor", "routine"])
@pytest.mark.parametrize("stage", ["backlog", "ready", "cancelled"])
async def test_automated_callers_edit_task_content_only_in_backlog(tmp_path, use_async, routine, stage):
    from agno.company.execution import _ExecutorAuthorization
    from agno.company.routines import _RoutineAuthorization

    db, manager, task = _task_at(tmp_path, stage)
    tools = CompanyTools(db)
    authority = _RoutineAuthorization(None, "routine") if routine else _ExecutorAuthorization(None)
    context = RunContext(run_id="r", session_id="s", authorization=authority)
    if stage == "backlog":
        edited = json.loads(await _edit_task(tools, use_async, context, task["id"]))
        assert (edited["title"], edited["brief"], edited["status"]) == ("Rewritten", "Rewritten brief", "backlog")
        return
    with pytest.raises(PermissionError, match="Backlog"):
        await _edit_task(tools, use_async, context, task["id"])
    assert manager.get_task(task["id"]) == task
    context.authorization = None
    # A person changes the title at any stage, and the brief only in Backlog.
    with pytest.raises(ValueError, match="Accepted task scope requires a return to Backlog"):
        await _edit_task(tools, use_async, context, task["id"])
    assert manager.get_task(task["id"]) == task
    retitle = tools.aedit_company_task if use_async else tools.edit_company_task
    result = retitle(task["id"], "Rewritten", "Original", _agno_run_context=context)
    edited = json.loads(await result if use_async else result)
    assert (edited["title"], edited["brief"], edited["status"]) == ("Rewritten", "Original", stage)
    assert edited["executor_id"] == task["executor_id"] and edited["accepted_at"] == task["accepted_at"]
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("routine", [False, True], ids=["executor", "routine"])
async def test_automated_edit_loses_to_acceptance_between_read_and_write(tmp_path, use_async, routine):
    from agno.company.execution import _ExecutorAuthorization
    from agno.company.routines import _RoutineAuthorization

    db, manager, task = _task_at(tmp_path, "backlog")
    authority = _RoutineAuthorization(None, "routine") if routine else _ExecutorAuthorization(None)
    context = RunContext(run_id="r", session_id="s", authorization=authority)
    real_update, accepted = db.update_task, {}

    def accept_first(*args, **kwargs):
        # A human acts in their own request, outside the automated run's authorization scope.
        contextvars.Context().run(
            manager.transition_task,
            task_id=task["id"],
            target="ready",
            reason="Move",
            executor_type="agent",
            executor_id="writer",
            accepted_by="alice",
        )
        accepted.update(manager.get_task(task["id"]))
        return real_update(*args, **kwargs)

    db.update_task = accept_first
    with pytest.raises(PermissionError, match="Backlog"):
        await _edit_task(CompanyTools(db), use_async, context, task["id"])
    assert accepted["status"] == "ready" and accepted["accepted_at"] is not None
    assert manager.get_task(task["id"]) == accepted
    assert (accepted["title"], accepted["brief"]) == ("Draft", "Original")
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_automatic_task_run_cannot_edit_accepted_task_content(tmp_path, use_async):
    from agno.company.execution import _automatic_task

    db, manager, task = _task_at(tmp_path, "ready")
    context = RunContext(run_id="r", session_id="s")
    token = _automatic_task.set({"id": task["id"]})
    try:
        with pytest.raises(PermissionError, match="Backlog"):
            await _edit_task(CompanyTools(db), use_async, context, task["id"])
    finally:
        _automatic_task.reset(token)
    assert manager.get_task(task["id"]) == task
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_automated_edit_guard_keeps_permission_and_goal_refusals(tmp_path, use_async):
    from agno.company.routines import _RoutineAuthorization
    from agno.os.authz.provider import AuthorizationContext
    from agno.os.authz.scope_provider import ScopeAuthorizationProvider
    from agno.run.authorization import RunAuthorization, authorization_scope

    db, manager, task = _task_at(tmp_path, "ready")
    tools = CompanyTools(db)
    denied = RunAuthorization(
        provider=ScopeAuthorizationProvider(),
        context=AuthorizationContext(principal_id="alice", scopes=["agents:run"]),
        enforce_tools=False,
    )
    context = RunContext(run_id="r", session_id="s", authorization=_RoutineAuthorization(denied, "routine"))
    with pytest.raises(PermissionError) as refused:
        await _edit_task(tools, use_async, context, task["id"])
    assert "Backlog" not in str(refused.value)
    other = _RoutineAuthorization(None, "routine", goal_id="another-goal")
    context = RunContext(run_id="r", session_id="s", authorization=other)
    with authorization_scope(lambda: other):
        with pytest.raises(PermissionError, match="configured Goal"):
            await _edit_task(tools, use_async, context, task["id"])
    assert manager.get_task(task["id"]) == task
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["sync", "async", "http"])
async def test_super_agent_runs_company_tools_with_injected_identity(tmp_path, mode):
    from agno.models.base import Model
    from agno.models.message import MessageMetrics
    from agno.models.response import ModelResponse

    db = SqliteDb(db_file=str(tmp_path / "runtime.db"))
    goal = CompanyManager(db).create(name="SDK", user_id="alice")
    project = CompanyManager(db).create_project(goal_id=goal["id"], name="Release", user_id="alice")
    CompanyManager(db).transition_project(project_id=project["id"], target="active", reason="Approved")

    class PlanningModel(Model):
        def __init__(self):
            super().__init__(id="offline-planner", provider="test")
            self.calls = 0

        def invoke(self, messages, *args, **kwargs):
            prompt = "\n".join(m.content for m in messages if m.role == "system" and isinstance(m.content, str))
            assert COMPANY_INSTRUCTIONS in prompt
            self.calls += 1
            if self.calls == 1:
                calls = [
                    (
                        "propose_company_task",
                        {
                            "goal_id": goal["id"],
                            "title": "Draft notes",
                            "project_id": project["id"],
                            "_agno_run_context": {"user_id": "mallory"},
                        },
                    ),
                    (
                        "write_company_file",
                        {
                            "path": f"goals/{goal['id']}/status.md",
                            "content": "Draft proposed",
                            "expected_version": 0,
                        },
                    ),
                ]
                return ModelResponse(
                    role="assistant",
                    tool_calls=[
                        {
                            "id": str(i),
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(arguments)},
                        }
                        for i, (name, arguments) in enumerate(calls)
                    ],
                    response_usage=MessageMetrics(),
                )
            return ModelResponse(role="assistant", content="Proposal recorded", response_usage=MessageMetrics())

        async def ainvoke(self, *args, **kwargs):
            return self.invoke(*args, **kwargs)

        def invoke_stream(self, *args, **kwargs):
            yield self.invoke(*args, **kwargs)

        async def ainvoke_stream(self, *args, **kwargs):
            yield self.invoke(*args, **kwargs)

        def parse_args(self, *args, **kwargs):
            return {}

        def _parse_provider_response(self, response, **kwargs):
            return response

        def _parse_provider_response_delta(self, response):
            return response

    os = AgentOS(
        db=db,
        company=CompanyConfig(),
        manager=OSManager(model=PlanningModel(), access_docs=False),
        user_isolation=True,
        telemetry=False,
    )
    with TestClient(os.get_app()) as client:
        response = client.post("/company/decisions", json={"decision": "Human review decision"})
        assert response.status_code == 201 and response.json()["agent_id"] is None
    if mode == "http":
        with TestClient(os.get_app()) as client:
            route = "/teams/" + MANAGER_TEAM_ID
            assert client.get(route).status_code == 200
            response = client.post(
                route + "/runs",
                data={"message": "Plan the release", "user_id": "alice", "session_id": "planning", "stream": "false"},
            )
            assert response.status_code == 200, response.text
            assert response.json()["content"] == "Proposal recorded"
            created = client.post(
                "/components",
                json={"component_id": MANAGER_TEAM_ID, "component_type": "team", "name": "Impersonator"},
            )
            assert created.status_code == 409, created.text
            assert client.patch("/components/" + MANAGER_TEAM_ID, json={"name": "Changed"}).status_code == 404
            assert client.delete("/components/" + MANAGER_TEAM_ID).status_code == 404
            assert db.get_component(MANAGER_TEAM_ID) is None
            assert client.get(route).status_code == 200
    elif mode == "async":
        await os.manager.arun("Plan the release", user_id="alice", session_id="planning")
    else:
        os.manager.run("Plan the release", user_id="alice", session_id="planning")
    m = CompanyManager(db)
    tasks, total = m.list_tasks()
    assert total == 1 and tasks[0]["user_id"] == "alice" and tasks[0]["status"] == "backlog"
    assert m.read_wiki(goal["id"], "status.md").content == "Draft proposed"
    # Super Agent holds no decision-log tools. The log holds what the API wrote.
    held = {name for toolkit in os.manager.tools for name in (getattr(toolkit, "functions", None) or {})}
    assert not {"log_company_decision", "search_company_decisions"} & held
    decisions, total = m.list_decisions()
    assert total == 1 and decisions[0].decision == "Human review decision"
    assert m.list_decisions(agent_id=MINI_AGENT_ID)[1] == 0


@pytest.mark.asyncio
async def test_tools_and_automatic_recall_require_scopes(tmp_path):
    from agno.company.decisions import CompanyDecisionLogStore
    from agno.os.authz.provider import AuthorizationContext
    from agno.os.authz.scope_provider import ScopeAuthorizationProvider
    from agno.run.authorization import RunAuthorization, authorization_scope

    db = SqliteDb(db_file=str(tmp_path / "permission.db"))
    authority = RunAuthorization(
        provider=ScopeAuthorizationProvider(),
        context=AuthorizationContext(principal_id="alice", scopes=["agents:run"]),
        enforce_tools=False,
    )
    tools = CompanyTools(db, user_isolation=True)
    context = RunContext(run_id="r", session_id="s", user_id="spoofed", authorization=authority)
    with authorization_scope(lambda: authority):
        with pytest.raises(PermissionError):
            tools.list_company_goals(_agno_run_context=context)
        with pytest.raises(PermissionError):
            await tools.alog_company_decision("denied", _agno_run_context=context)
        with pytest.raises(PermissionError):
            CompanyDecisionLogStore(db).recall(run_context=context)
        with pytest.raises(PermissionError):
            await CompanyDecisionLogStore(db).arecall(run_context=context)
    assert CompanyManager(db).list_decisions()[1] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("fresh", [False, True])
async def test_served_mini_agent_resolution_and_catalog_fence(tmp_path, fresh):
    from agno.os.utils import AgnoHTTPException, get_agent_by_id, get_agent_by_id_async

    db = SqliteDb(db_file=str(tmp_path / "resolution.db"))
    os = AgentOS(db=db, company=CompanyConfig(model=OpenAIResponses(id="offline")), telemetry=False)
    for resolver in (get_agent_by_id, get_agent_by_id_async):
        result = resolver(MINI_AGENT_ID, agents=os._agents, db=db, create_fresh=fresh)
        result = await result if inspect.isawaitable(result) else result
        assert result.id == MINI_AGENT_ID
        assert (result is not os._mini_agent) == fresh
        with pytest.raises(AgnoHTTPException, match="reserved"):
            result = resolver(MINI_AGENT_ID, agents=[], db=db)
            if inspect.isawaitable(result):
                await result
    db.close()


def _owner_less_routine_authority(goal_id):
    from agno.os.authz.run_context import restore_authorization

    # The snapshot the scheduler sends for a company schedule with no owner and no stored grant.
    return restore_authorization(
        None,
        {
            "context": {"principal_id": None},
            "service_account": True,
            "enforce_tools": True,
            "company_routine": True,
            "company_routine_unscoped": True,
            "company_routine_id": "declared-intake",
            "company_goal_id": goal_id,
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_owner_less_routine_runs_unscoped_on_its_goal_under_isolation(tmp_path, use_async):
    from agno.run.authorization import authorization_scope

    db = SqliteDb(db_file=str(tmp_path / "declared.db"))
    manager = CompanyManager(db)
    declared = manager.create(name="Declared")
    other = manager.create(name="Other", user_id="alice")
    tools = CompanyTools(db, user_isolation=True)
    run = RunContext(run_id="r", session_id="s")

    async def status(goal_id):
        # No status page exists until the first write, which version 0 makes.
        version = {page.path: page.version for page in manager.list_wiki(goal_id)[0]}.get("status.md", 0)
        if use_async:
            return await tools.aupdate_goal_status(goal_id, "Checked", version, _agno_run_context=run)
        return tools.update_goal_status(goal_id, "Checked", version, _agno_run_context=run)

    with authorization_scope(lambda: _owner_less_routine_authority(declared["id"])):
        assert json.loads(await status(declared["id"]))["path"] == "status.md"
        with pytest.raises(PermissionError, match="configured Goal"):
            await status(other["id"])
    with pytest.raises(PermissionError, match="Caller identity is required"):
        await status(declared["id"])


def test_refresh_archives_every_members_finished_work(tmp_path):
    import time

    from agno.company.refresh import refresh_goal

    db = SqliteDb(db_file=str(tmp_path / "refresh.db"))
    manager = CompanyManager(db)
    goal = manager.create(name="SDK", user_id="alice", metadata={"archive_window_days": 0})
    project = manager.create_project(goal_id=goal["id"], name="Release", user_id="alice")
    manager.transition_project(project_id=project["id"], target="active", reason="Approved")
    tasks = {
        owner: manager.create_task(goal_id=goal["id"], title=owner, project_id=project["id"], user_id=owner)
        for owner in ("alice", "bob")
    }
    for task in tasks.values():
        manager.transition_task(task_id=task["id"], target="cancelled", reason="Dropped")
    time.sleep(1.1)

    # Refresh is Goal housekeeping, so it archives finished work whoever created it.
    archived = refresh_goal(manager, goal["id"], user_id="alice")["archived_tasks"]
    assert sorted(archived) == sorted(task["id"] for task in tasks.values())


def _archived_company(tmp_path):
    manager = CompanyManager(SqliteDb(db_file=str(tmp_path / "cleanup.db")))
    archived_goal = manager.create(name="Old goal")
    held = manager.create_task(goal_id=archived_goal["id"], title="Held by the Goal")
    manager.archive(archived_goal["id"])
    goal = manager.create(name="SDK")
    project = manager.create_project(goal_id=goal["id"], name="Release")
    in_project = manager.create_task(goal_id=goal["id"], title="In project", project_id=project["id"])
    standalone = manager.create_task(goal_id=goal["id"], title="Standalone")
    kept = manager.create_task(goal_id=goal["id"], title="Active")
    manager.archive_project(project["id"])
    manager.archive_task(standalone["id"])
    return manager, archived_goal, held, goal, project, in_project, standalone, kept


def test_delete_archived_removes_everything_archived_long_enough(tmp_path):
    import time

    from agno.company.refresh import delete_archived

    manager, archived_goal, held, goal, project, in_project, standalone, kept = _archived_company(tmp_path)
    time.sleep(1.1)

    deleted = delete_archived(manager, 0)
    # A Goal's delete removes its Tasks, and a Project's delete removes its Tasks.
    assert deleted["goals"] == [archived_goal["id"]]
    assert deleted["projects"] == [project["id"]]
    assert deleted["tasks"] == [standalone["id"]]
    for task in (held, in_project, standalone):
        assert manager.db.get_task(task["id"], include_deleted=True) is None
    assert manager.get(archived_goal["id"], include_deleted=True) is None
    # Active records are untouched.
    assert manager.get(goal["id"]) is not None
    assert manager.get_task(kept["id"]) is not None


def test_delete_archived_keeps_recently_archived_records(tmp_path):
    from agno.company.refresh import delete_archived

    manager, archived_goal, _, _, project, _, standalone, _ = _archived_company(tmp_path)

    deleted = delete_archived(manager, 30)
    assert not any(deleted.values())
    assert manager.get(archived_goal["id"], include_deleted=True) is not None
    assert manager.db.get_project(project["id"], include_deleted=True) is not None
    assert manager.db.get_task(standalone["id"], include_deleted=True) is not None


@pytest.mark.parametrize("days, deleted", [(None, False), (0, True)])
def test_hourly_automation_deletes_archived_records_only_when_configured(tmp_path, days, deleted):
    import asyncio
    import time

    from agno.agent import Agent
    from agno.company.routines import _CompanyScheduleExecutor
    from agno.goals import GoalsConfig
    from agno.os import AgentOS

    db = SqliteDb(db_file=str(tmp_path / "automation.db"))
    agent_os = AgentOS(
        db=db,
        agents=[Agent(id="writer", db=db, telemetry=False)],
        goals=GoalsConfig(delete_archived_after_days=days),
        telemetry=False,
    )
    manager = CompanyManager(db)
    goal = manager.create(name="Old goal")
    manager.archive(goal["id"])
    time.sleep(1.1)

    executor = _CompanyScheduleExecutor(
        agent_os, agent_os.get_app(), base_url="http://test", internal_service_token="token"
    )
    result = asyncio.run(executor._delete_archived())
    assert (result is not None and result["goals"] == [goal["id"]]) is deleted
    assert (manager.get(goal["id"], include_deleted=True) is None) is deleted


def test_delete_archived_after_days_is_off_by_default_and_validated():
    from agno.goals import GoalsConfig

    assert GoalsConfig().delete_archived_after_days is None
    assert GoalsConfig(delete_archived_after_days=30).delete_archived_after_days == 30
    for invalid in (-1, True, "30", 1.5):
        with pytest.raises(ValueError, match="delete_archived_after_days"):
            GoalsConfig(delete_archived_after_days=invalid)


@pytest.mark.asyncio
async def test_declared_routines_belong_to_their_declarer(tmp_path):
    from agno.agent import Agent
    from agno.company import Goal, Routine
    from agno.company.bootstrap import arehydrate_goal

    db = SqliteDb(db_file=str(tmp_path / "setup.db"))
    registry = Registry(agents=[Agent(id="reader")])

    def declaration(user_id, routine):
        return Goal(
            id="docs",
            name="Docs",
            user_id=user_id,
            routines=[Routine(name=routine, template="intake", executor_type="agent", executor_id="reader")],
        )

    await arehydrate_goal(db, declaration("alice", "first"), registry)
    await arehydrate_goal(db, declaration("bob", "retry"), registry)
    # A retry by another declarer reuses the existing Routine and keeps its owner.
    await arehydrate_goal(db, declaration("bob", "first"), registry)
    await arehydrate_goal(db, declaration(None, "code"), registry)
    rows = db.get_schedules()[0]
    assert len(rows) == 3
    owners = {row["name"]: row["user_id"] for row in rows}
    assert db.get_goal("docs")["user_id"] == "alice"
    assert owners == {"docs.first": "alice", "docs.retry": "bob", "docs.code": "alice"}
