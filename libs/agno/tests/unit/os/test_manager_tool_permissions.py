"""Every tool Super Agent holds directly checks the caller's own permission, in sync and async runs."""

import asyncio
import json
import threading

import pytest

from agno.agent import Agent
from agno.company.manager import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.authz import PLATFORM, READ, RUN
from agno.os.authz.provider import AuthorizationContext
from agno.os.authz.scope_provider import ScopeAuthorizationProvider
from agno.registry._reserved import BUILDER_ID, MANAGER_TEAM_ID, MINI_AGENT_ID
from agno.run.authorization import RunAuthorization, authorization_scope
from agno.tools.agentos import AgentOSTools
from agno.tools.company import CompanyTools
from agno.tools.studio_runner import StudioRunnerTools

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

RUN_ONLY = [f"teams:{MANAGER_TEAM_ID}:run"]
# What Role("platform", scopes=READ + RUN + PLATFORM) holds.
PLATFORM_USER = READ + RUN + PLATFORM

# One call per tool, with the permission its first check asks for. Ids in braces are filled from the
# seeded records.
MOVED_TOOLS = {
    "get_run_activity": ({}, "agent_os:admin"),
    "list_schedules": ({}, "agent_os:admin"),
    "run_diagnostics": ({}, "config:read"),
    "list_files": ({}, "filesystem:read"),
    "read_file": ({"path": "example.py"}, "filesystem:read"),
    "search_content": ({"query": "SENTINEL"}, "filesystem:read"),
    "update_company_details": ({"description": "Makes robots"}, "company:write"),
    "list_company_goals": ({}, "goals:read"),
    "get_company_goal": ({"goal_id": "{goal}"}, "goals:read"),
    "create_company_goal": ({"name": "Second"}, "goals:write"),
    "create_goal_routine": (
        {
            "goal_id": "{goal}",
            "name": "review",
            "executor_type": "agent",
            "executor_id": "reader",
            "instructions": "Review the Goal.",
        },
        "goals:write",
    ),
    "list_company_projects": ({}, "projects:read"),
    "propose_company_project": ({"goal_id": "{goal}", "name": "Second project"}, "projects:write"),
    "edit_company_project": ({"project_id": "{project}", "name": "Renamed", "outcome": "Done"}, "projects:write"),
    "list_company_tasks": ({}, "tasks:read"),
    "propose_company_task": ({"goal_id": "{goal}", "title": "Second", "project_id": "{project}"}, "tasks:write"),
    "edit_company_task": ({"task_id": "{task}", "title": "Renamed", "brief": "New brief"}, "tasks:write"),
    # Removing asks for tasks:write alone; attaching also asks for the permission that reads the reference.
    "update_company_task_context": ({"task_id": "{task}", "remove": []}, "tasks:write"),
    "list_goal_findings": ({"goal_id": "{goal}"}, "findings:read"),
    "acknowledge_goal_findings": ({"goal_id": "{goal}", "all_findings": True}, "findings:write"),
    "report_finding": (
        {
            "goal_id": "{goal}",
            "key": "pilot",
            "title": "Pilot access",
            "finding": "Testing can start.",
            "why_it_matters": "We can start earlier.",
            "evidence_links": ["notes.md"],
        },
        "findings:write",
    ),
    "list_goal_sources": ({"goal_id": "{goal}"}, "sources:read"),
    "add_goal_source": ({"goal_id": "{goal}", "reference": "https://example.com/docs"}, "sources:write"),
    "read_goal_source": ({"source_id": "{source}"}, "sources:read"),
    "intake_goal_source": (
        {
            "source_id": "{source}",
            "title": "From source",
            "brief": "Do it",
            "proposal_key": "key",
            "evidence_links": ["notes.md"],
            "evidence_hashes": {"notes.md": "0"},
            "project_id": "{project}",
        },
        "sources:read",
    ),
    "list_company_files": ({"folder": "wiki"}, "wiki:read"),
    "read_company_file": ({"path": "goals/{goal}/status.md"}, "wiki:read"),
    "search_company_files": ({"query": "Company"}, "wiki:read"),
    "write_company_file": (
        {"path": "goals/{goal}/research.md", "content": "Research", "expected_version": 0},
        "wiki:write",
    ),
}
# Pauses for the person before it runs, so its refusal is asserted after the confirmation.
CONFIRMED_TOOL = "confirm_company_details"
# Pauses for the person too. What it asks for and what it saves are asserted after the confirmation.
OBJECTIVE_TOOL = "update_goal_objective"
# test_company_file_tree.py checks the confirmed page save.
FILE_TREE_TOOLS = {"save_company_page"}
# Async only. test_company_task_tools.py checks the two run tools with the Task start route's grants,
# test_company_decision_tools.py checks the three decision tools, test_company_chat_acceptance.py
# checks adding work a person asked for, and test_company_task_reassign_cancel.py checks giving a Task
# to another executor, cancelling it and bringing it back.
TASK_RUN_TOOLS = {
    "add_company_task",
    "move_company_task",
    "start_company_task",
    "message_company_task",
    "get_company_task_status",
    "approve_company_project",
    "accept_company_task",
    "review_company_task",
    "reassign_company_task",
    "confirm_reassign_company_task",
    "cancel_company_task",
    "restore_company_task",
    "turn_on_routine_auto_accept",
    "turn_off_routine_auto_accept",
}


# Async only. test_super_agent_schedule_control.py checks each with the permissions of the API route it uses.
SCHEDULE_TOOLS = {"pause_schedule", "resume_schedule", "delete_schedule", "run_routine"}
# They read the whole platform, so a caller without administrator authority is not offered them.
PLATFORM_REPORTS = {"get_run_activity", "list_schedules"}


class OneToolModel(Model):
    """Call one tool, then return the tool result as the reply."""

    def __init__(self, tool, arguments):
        super().__init__(id="fixture", provider="test")
        self.tool = tool
        self.arguments = arguments
        self.offered: set = set()

    def invoke(self, messages, **kwargs):
        self.offered = {tool["function"]["name"] for tool in kwargs.get("tools") or []}
        if messages[-1].role != "tool":
            call = {
                "id": "call",
                "type": "function",
                "function": {"name": self.tool, "arguments": json.dumps(self.arguments)},
            }
            return ModelResponse(role="assistant", tool_calls=[call], response_usage=MessageMetrics())
        return ModelResponse(role="assistant", content=str(messages[-1].content), response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


def authority(scopes):
    # The shape an HTTP caller has: operation checks start only inside a framework-owned component.
    return RunAuthorization(
        ScopeAuthorizationProvider(),
        AuthorizationContext(principal_id="alice", scopes=scopes, claims={"sub": "alice"}),
        enforce_tools=False,
    )


@pytest.fixture
def platform(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / "example.py").write_text("READABLE_SOURCE_SENTINEL = 42\n")
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "notes.md").write_text("Notes\n")
    db = SqliteDb(db_file=str(tmp_path / "os.db"))
    model = OneToolModel("list_agents", {})
    os = AgentOS(
        db=db,
        agents=[Agent(id="reader", model=model, db=db)],
        manager=OSManager(model=model, root=root),
        company=CompanyConfig(model=model),
        telemetry=False,
    )
    db.initialize_company("Acme", "Makes things")
    company = CompanyManager(db)
    goal = company.create(name="SDK")
    project = company.create_project(goal_id=goal["id"], name="Release")
    task = company.create_task(goal_id=goal["id"], title="First", project_id=project["id"])
    source = company.create_source(goal_id=goal["id"], type="markdown", reference=str(notes))
    ids = {"goal": goal["id"], "project": project["id"], "task": task["id"], "source": source["id"]}
    return os, ids


def held_tools(os):
    """Function names on Super Agent, without the run tools and the application's own tools."""
    names = set()
    for tool in os.manager.tools:
        if not isinstance(tool, StudioRunnerTools):
            names |= set(getattr(tool, "functions", {}))
    return names


def run_tool(os, ids, tool, arguments, scopes, use_async):
    filled = {
        key: value.format(**ids) if isinstance(value, str) and "{" in value else value
        for key, value in arguments.items()
    }
    os.manager.model = OneToolModel(tool, filled)
    with authorization_scope(lambda: authority(scopes)):
        if use_async:
            return asyncio.run(os.manager.arun("Execute", user_id="alice", session_id=f"s-{tool}-{use_async}"))
        return os.manager.run("Execute", user_id="alice", session_id=f"s-{tool}-{use_async}")


def company_records(os):
    company = CompanyManager(os.db)
    goals, goal_count = company.list()
    return (
        goal_count,
        company.list_projects()[1],
        company.list_tasks()[1],
        sum(company.list_sources(goal_id=goal["id"])[1] for goal in goals),
        os.db.get_company()["description"],
    )


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("super_agent", [False, True])
def test_agent_reports_a_finding_directly_from_a_goal_source(platform, use_async, super_agent):
    from tests.unit.os.routers.test_company_manager_routines import ScriptedModel

    os, ids = platform

    def finding(results):
        doc = json.loads(results[-1].content)
        return dict(MOVED_TOOLS["report_finding"][0], goal_id=ids["goal"], evidence_links=[doc["link"]])

    model = ScriptedModel(
        [
            ("read_goal_source", {"source_id": ids["source"], "path": "notes.md"}),
            ("report_finding", finding),
        ]
    )
    if super_agent:
        reporter = os.manager
        reporter.model = model
    else:
        reporter = Agent(id="researcher", model=model, tools=[CompanyTools(os.db)])
    with authorization_scope(lambda: authority(["findings:write", "sources:read"])):
        run = asyncio.run(reporter.arun("Check pilot access")) if use_async else reporter.run("Check pilot access")
    rows, total = os.db.get_findings(goal_id=ids["goal"])
    assert total == 1, run.tools
    row = rows[0]
    assert row["routine_id"] is None and row["schedule_run_id"] is None
    assert row["run_id"] == run.run_id
    assert row["agent_id"] == (None if super_agent else "researcher")
    assert row["team_id"] == (reporter.id if super_agent else None)
    assert row["evidence"][0]["source_id"] == ids["source"]


@pytest.mark.parametrize("use_async", [False, True])
def test_super_agent_reports_company_observation_without_source_access(platform, use_async):
    os, ids = platform
    args = dict(
        key="exports",
        title="Repeated export requests",
        finding="Three customers asked for exports.",
        why_it_matters="This changes our priorities.",
    )
    result = run_tool(os, ids, "report_finding", args, [*RUN_ONLY, "findings:write"], use_async)
    (row,), _ = os.db.get_findings(company_only=True)
    assert row["run_id"] == result.run_id and row["team_id"] == os.manager.id
    assert row["goal_id"] is None and row["evidence"] == []


@pytest.mark.parametrize("use_async", [False, True])
def test_finding_writer_still_needs_source_access_to_report(platform, use_async):
    os, ids = platform
    args, _ = MOVED_TOOLS["report_finding"]
    result = run_tool(os, ids, "report_finding", args, [*RUN_ONLY, "findings:write"], use_async)
    assert "Permission required: sources:read" in str(result.content)
    assert os.db.get_findings()[1] == 0


def test_matrix_covers_every_tool_super_agent_holds(platform):
    os, _ = platform
    confirmed = {CONFIRMED_TOOL, OBJECTIVE_TOOL}
    assert held_tools(os) == set(MOVED_TOOLS) | confirmed | TASK_RUN_TOOLS | FILE_TREE_TOOLS | SCHEDULE_TOOLS
    assert [member.id for member in os.manager.members] == [BUILDER_ID]
    # The platform read tools left off Super Agent stay in the toolkit.
    left_off = set(AgentOSTools(db=os.db).functions) - held_tools(os)
    assert left_off == {
        "get_platform_metrics",
        "get_tool_activity",
        "get_eval_history",
        "get_schedule_history",
        "list_platform_components",
        "list_pending_approvals",
    }
    company = next(tool for tool in os.manager.tools if isinstance(tool, CompanyTools))
    assert not {"refresh_company_goal", "summarize_company_goal"} & set(company.functions)


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("tool", sorted(set(MOVED_TOOLS) - PLATFORM_REPORTS))
def test_tool_is_refused_without_its_permission(platform, tool, use_async):
    os, ids = platform
    arguments, permission = MOVED_TOOLS[tool]
    before = company_records(os)
    result = run_tool(os, ids, tool, arguments, RUN_ONLY, use_async)
    assert "Permission required: " + permission in str(result.content), result.content
    assert company_records(os) == before


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("tool", sorted(MOVED_TOOLS))
def test_tool_runs_with_its_permission(platform, tool, use_async):
    os, ids = platform
    arguments, _ = MOVED_TOOLS[tool]
    result = run_tool(os, ids, tool, arguments, [*RUN_ONLY, "agent_os:admin"], use_async)
    assert "Permission required" not in str(result.content), result.content


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("tool", sorted(set(MOVED_TOOLS) - PLATFORM_REPORTS))
def test_the_platform_role_holds_what_each_tool_asks_for(platform, tool, use_async):
    # The platform reports are an administrator's. Every other tool is a platform user's to call.
    os, ids = platform
    arguments, _ = MOVED_TOOLS[tool]
    result = run_tool(os, ids, tool, arguments, PLATFORM_USER, use_async)
    assert "Permission required" not in str(result.content), result.content


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("admin", [False, True])
def test_platform_reports_are_offered_only_to_an_administrator(platform, admin, use_async):
    # A paused run gathers its tools again when it continues.
    os, ids = platform
    scopes = [*RUN_ONLY, "agent_os:admin"] if admin else RUN_ONLY
    offered = PLATFORM_REPORTS if admin else set()
    arguments = {"expected_updated_at": os.db.get_company()["updated_at"], "description": "Replaced"}
    paused = run_tool(os, ids, CONFIRMED_TOOL, arguments, scopes, use_async)
    assert paused.is_paused and os.manager.model.offered & PLATFORM_REPORTS == offered
    for requirement in paused.requirements:
        requirement.confirm()
    os.manager.model.offered = set()
    with authorization_scope(lambda: authority(scopes)):
        if use_async:
            asyncio.run(os.manager.acontinue_run(run_response=paused, user_id="alice"))
        else:
            os.manager.continue_run(run_response=paused, user_id="alice")
    assert os.manager.model.offered & PLATFORM_REPORTS == offered


@pytest.mark.parametrize("use_async", [False, True])
def test_confirmed_company_edit_is_refused_without_its_permission(platform, use_async):
    os, ids = platform
    arguments = {"expected_updated_at": os.db.get_company()["updated_at"], "description": "Replaced"}
    before = company_records(os)
    paused = run_tool(os, ids, CONFIRMED_TOOL, arguments, RUN_ONLY, use_async)
    assert paused.is_paused and company_records(os) == before
    for requirement in paused.requirements:
        requirement.confirm()
    with authorization_scope(lambda: authority(RUN_ONLY)):
        if use_async:
            result = asyncio.run(os.manager.acontinue_run(run_response=paused, user_id="alice"))
        else:
            result = os.manager.continue_run(run_response=paused, user_id="alice")
    assert "Permission required: company:write" in str(result.content), result.content
    assert company_records(os) == before


OBJECTIVE_REPLIES = {
    "confirmed": [*RUN_ONLY, "goals:write"],
    "rejected": [*RUN_ONLY, "goals:write"],
    "confirmed without goals:write": RUN_ONLY,
    # Before agno 3.3.1 the objective was a page of the Goal, which wiki:write changed.
    "confirmed with wiki:write alone": [*RUN_ONLY, "wiki:write"],
}


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("reply", sorted(OBJECTIVE_REPLIES))
def test_a_goals_objective_changes_on_its_record_only_after_the_person_confirms(platform, reply, use_async):
    os, ids = platform
    company = CompanyManager(os.db)
    scopes = OBJECTIVE_REPLIES[reply]
    # The Goal has no objective yet, which the call says with null.
    arguments = {"goal_id": ids["goal"], "current_objective": None, "new_objective": "Ship the SDK every week."}
    before = company.get(ids["goal"])
    assert before["objective"] is None

    paused = run_tool(os, ids, OBJECTIVE_TOOL, arguments, scopes, use_async)

    # The confirmation shows the Goal, the objective read and the complete new one, and nothing has changed.
    assert paused.is_paused and len(paused.requirements) == 1
    shown = paused.requirements[0].tool_execution
    assert (shown.tool_name, shown.tool_args) == (OBJECTIVE_TOOL, arguments)
    assert company.get(ids["goal"]) == before
    requirement = paused.requirements[0]
    requirement.reject("Not now") if reply == "rejected" else requirement.confirm()
    with authorization_scope(lambda: authority(scopes)):
        if use_async:
            result = asyncio.run(os.manager.acontinue_run(run_response=paused, user_id="alice"))
        else:
            result = os.manager.continue_run(run_response=paused, user_id="alice")

    after = company.get(ids["goal"])
    if reply == "confirmed":
        assert after["objective"] == "Ship the SDK every week." and after["name"] == before["name"]
        assert json.loads(str(result.content))["objective"] == "Ship the SDK every week."
    else:
        assert after == before, result.content
    if "without" in reply or "alone" in reply:
        assert "Permission required: goals:write" in str(result.content), result.content
    # The objective is a field of the Goal. No file holds it.
    assert company.list_wiki(ids["goal"]) == ([], 0)


# What a person who changes objectives holds: they can read the Goal they change.
OBJECTIVE_SCOPES = [*RUN_ONLY, "goals:read", "goals:write"]


def _confirm(os, paused, use_async, scopes=OBJECTIVE_SCOPES):
    paused.requirements[0].confirm()
    with authorization_scope(lambda: authority(scopes)):
        if use_async:
            return asyncio.run(os.manager.acontinue_run(run_response=paused, user_id="alice"))
        return os.manager.continue_run(run_response=paused, user_id="alice")


@pytest.mark.parametrize("use_async", [False, True])
def test_an_objective_changed_while_the_confirmation_was_open_is_not_overwritten(platform, use_async):
    os, ids = platform
    company = CompanyManager(os.db)
    scopes = OBJECTIVE_SCOPES
    company.update(ids["goal"], objective="Ship the SDK.")
    arguments = {
        "goal_id": ids["goal"],
        "current_objective": "Ship the SDK.",
        "new_objective": "Ship the SDK every Friday.",
    }

    paused = run_tool(os, ids, OBJECTIVE_TOOL, arguments, scopes, use_async)

    # The person is shown a change from one text to another.
    assert paused.is_paused and paused.requirements[0].tool_execution.tool_args == arguments
    # Someone changes the objective through the API while the confirmation is open.
    company.update(ids["goal"], objective="Ship the SDK with updated docs.")
    edited = company.get(ids["goal"])
    result = _confirm(os, paused, use_async)

    # Nothing is written, and the answer gives the objective the Goal holds now.
    assert company.get(ids["goal"]) == edited
    answer = str(result.content)
    assert "changed after it was read, so nothing was saved" in answer, answer
    assert '"Ship the SDK with updated docs."' in answer and "ask whether they still want the change" in answer

    # Asked again with the objective as it is now, the change is saved and keeps the other edit.
    again = {
        **arguments,
        "current_objective": edited["objective"],
        "new_objective": "Ship the SDK with updated docs every Friday.",
    }
    os.manager.model = OneToolModel(OBJECTIVE_TOOL, again)
    with authorization_scope(lambda: authority(scopes)):
        if use_async:
            paused = asyncio.run(os.manager.arun("Execute", user_id="alice", session_id=f"again-{use_async}"))
        else:
            paused = os.manager.run("Execute", user_id="alice", session_id=f"again-{use_async}")
    _confirm(os, paused, use_async)
    assert company.get(ids["goal"])["objective"] == "Ship the SDK with updated docs every Friday."


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize(
    "stored, read",
    [
        ("Ship the SDK.", "Ship the SDK."),
        # Spacing is not compared: a line break the model dropped does not refuse the change.
        ("Ship the SDK.\n", "Ship  the SDK."),
        # A Goal with no objective is read as null or as empty text.
        (None, None),
        (None, ""),
    ],
)
def test_an_objective_nobody_changed_in_between_is_saved(platform, use_async, stored, read):
    os, ids = platform
    company = CompanyManager(os.db)
    if stored is not None:
        company.update(ids["goal"], objective=stored)
    arguments = {"goal_id": ids["goal"], "current_objective": read, "new_objective": "Ship the SDK every Friday."}

    paused = run_tool(os, ids, OBJECTIVE_TOOL, arguments, [*RUN_ONLY, "goals:write"], use_async)
    assert paused.is_paused and company.get(ids["goal"])["objective"] == stored
    result = _confirm(os, paused, use_async)

    assert company.get(ids["goal"])["objective"] == "Ship the SDK every Friday."
    assert json.loads(str(result.content))["objective"] == "Ship the SDK every Friday."


@pytest.mark.parametrize("use_async", [False, True])
def test_an_objective_removed_while_the_confirmation_was_open_is_said_to_be_gone(platform, use_async):
    os, ids = platform
    company = CompanyManager(os.db)
    company.update(ids["goal"], objective="Ship the SDK.")
    arguments = {"goal_id": ids["goal"], "current_objective": "Ship the SDK.", "new_objective": "Ship weekly."}

    paused = run_tool(os, ids, OBJECTIVE_TOOL, arguments, OBJECTIVE_SCOPES, use_async)
    company.update(ids["goal"], objective=None)
    result = _confirm(os, paused, use_async)

    assert company.get(ids["goal"])["objective"] is None
    assert "The Goal has no objective now." in str(result.content), result.content


ROUTINE_WRITE = ["goals:write", "schedules:write", "routines:write"]
MINI_AGENT_ROUTINE = {
    "goal_id": "{goal}",
    "name": "review",
    "executor_type": "agent",
    "executor_id": MINI_AGENT_ID,
    "instructions": "Review the Goal.",
}


def routine_names(os):
    return sorted(row["name"] for row in os.db.get_schedules()[0] if row.get("managed_by") == "company")


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("nested", [False, True])
def test_finding_routine_checks_the_creators_permissions_before_saving(platform, use_async, nested):
    os, ids = platform
    scopes = [*ROUTINE_WRITE, f"agents:{MINI_AGENT_ID}:run", "sources:read"]
    routine = dict(name="watch", skills=["scan-sources", "report-finding"])
    tool = "create_company_goal" if nested else "create_goal_routine"
    args = dict(name="Pilots", routines=[routine]) if nested else dict(goal_id="{goal}", **routine)

    def prompt():
        with authorization_scope(lambda: authority(scopes)):
            instructions = os.manager.instructions
            return " ".join(asyncio.run(instructions.__acall__()) if use_async else instructions())

    before = company_records(os), routine_names(os)
    for missing in ("findings:read", "findings:write"):
        assert "choose scan-sources and propose-task" in prompt()
        result = run_tool(os, ids, tool, args, scopes, use_async)
        assert f"Permission required: {missing}" in str(result.content), result.content
        assert (company_records(os), routine_names(os)) == before
        scopes.append(missing)

    assert "choose skills scan-sources, report-finding" in prompt()
    result = run_tool(os, ids, tool, args, scopes, use_async)
    assert len(routine_names(os)) == len(before[1]) + 1, result.content


@pytest.mark.parametrize("use_async", [False, True])
def test_routine_tool_needs_run_permission_on_mini_agent(platform, use_async):
    # Running Super Agent in chat is not permission to run Mini Agent unattended.
    os, ids = platform
    before = routine_names(os)
    scopes = [*ROUTINE_WRITE, f"agents:{MINI_AGENT_ID}:run"]
    result = run_tool(os, ids, "create_goal_routine", MINI_AGENT_ROUTINE, scopes, use_async)
    assert "Permission required" not in str(result.content), result.content
    assert routine_names(os) == sorted([*before, ids["goal"] + ".review"])


@pytest.mark.parametrize("use_async", [False, True])
def test_routine_tool_is_refused_without_run_permission_on_mini_agent(platform, use_async):
    os, ids = platform
    before = routine_names(os)
    scopes = [*ROUTINE_WRITE, *RUN_ONLY]
    result = run_tool(os, ids, "create_goal_routine", MINI_AGENT_ROUTINE, scopes, use_async)
    assert f"Permission required: agents:{MINI_AGENT_ID}:run" in str(result.content), result.content
    assert routine_names(os) == before


def test_platform_reports_are_not_offered_when_authority_cannot_be_read(monkeypatch, tmp_path):
    # A roles database read only asynchronously cannot answer the synchronous check. Each report asks that same
    # check when called, an async report through its sync variant, so offered it would fail for every caller.
    import agno.os.manager.manager as manager_module

    class Unreadable:
        enforce_tools = True

        async def arequire(self, *args):
            return None

        def require(self, *args):
            raise RuntimeError("the authorization database is async")

    monkeypatch.setattr(manager_module, "_caller_authorization", lambda *args: Unreadable())
    assert manager_module._caller_administers() is False
    report = AgentOSTools(db=SqliteDb(db_file=str(tmp_path / "os.db")), include_tools=["get_run_activity"])
    with authorization_scope(lambda: Unreadable()):
        with pytest.raises(RuntimeError, match="async"):
            asyncio.run(report.get_async_functions()["get_run_activity"].entrypoint(days=1))


@pytest.mark.parametrize("use_async", [False, True])
def test_a_caller_who_may_not_read_goals_is_told_of_the_change_without_the_objective(platform, use_async):
    os, ids = platform
    company = CompanyManager(os.db)
    # goals:write changes an objective. Reading one asks for goals:read, as get_company_goal does.
    write_only = [*RUN_ONLY, "goals:write"]
    company.update(ids["goal"], objective="Ship the SDK.")
    arguments = {"goal_id": ids["goal"], "current_objective": "Ship the SDK.", "new_objective": "Ship weekly."}

    paused = run_tool(os, ids, OBJECTIVE_TOOL, arguments, write_only, use_async)
    company.update(ids["goal"], objective="Ship the SDK with updated docs.")
    answer = str(_confirm(os, paused, use_async, write_only).content)

    assert company.get(ids["goal"])["objective"] == "Ship the SDK with updated docs."
    assert "changed after it was read, so nothing was saved" in answer, answer
    assert "ask them to give the change again" in answer
    assert "updated docs" not in answer and "It is now" not in answer

    # With nothing changed in between, the same caller's change is saved: writing needs no read.
    again = {**arguments, "current_objective": "Ship the SDK with updated docs."}
    paused = run_tool(os, {**ids, "x": "2"}, OBJECTIVE_TOOL, again, write_only, not use_async)
    _confirm(os, paused, not use_async, write_only)
    assert company.get(ids["goal"])["objective"] == "Ship weekly."


@pytest.mark.parametrize("use_async", [False, True])
def test_two_approvals_at_the_same_moment_save_one_change_and_refuse_the_other(platform, use_async):
    os, ids = platform
    company = CompanyManager(os.db)
    # Repeated: before the comparison and the write were one transaction, both approvals reported
    # success and one edit was lost in most runs, not in every one.
    for round in range(8):
        original = f"Ship the SDK, plan {round}."
        company.update(ids["goal"], objective=original)
        edits = [f"{original} Every Friday.", f"{original} With updated docs."]
        waiting = []
        for chat, new in enumerate(edits):
            # Two chat sessions, each with a confirmation open against the same objective.
            os.manager.model = OneToolModel(
                OBJECTIVE_TOOL, {"goal_id": ids["goal"], "current_objective": original, "new_objective": new}
            )
            session = f"both-{use_async}-{round}-{chat}"
            with authorization_scope(lambda: authority(OBJECTIVE_SCOPES)):
                if use_async:
                    paused = asyncio.run(os.manager.arun("Execute", user_id="alice", session_id=session))
                else:
                    paused = os.manager.run("Execute", user_id="alice", session_id=session)
            assert paused.is_paused
            paused.requirements[0].confirm()
            waiting.append(paused)
        assert company.get(ids["goal"])["objective"] == original

        if use_async:

            async def approve_both():
                with authorization_scope(lambda: authority(OBJECTIVE_SCOPES)):
                    return await asyncio.gather(
                        *(os.manager.acontinue_run(run_response=paused, user_id="alice") for paused in waiting)
                    )

            answers = [str(result.content) for result in asyncio.run(approve_both())]
        else:
            start = threading.Barrier(len(waiting))
            answers = [""] * len(waiting)

            def approve(index):
                with authorization_scope(lambda: authority(OBJECTIVE_SCOPES)):
                    start.wait()
                    result = os.manager.continue_run(run_response=waiting[index], user_id="alice")
                    answers[index] = str(result.content)

            threads = [threading.Thread(target=approve, args=(index,)) for index in range(len(waiting))]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)

        stored = company.get(ids["goal"])["objective"]
        refused = [answer for answer in answers if "changed after it was read, so nothing was saved" in answer]
        saved = [answer for answer in answers if answer not in refused]
        # Exactly one change is saved. The other approval is told what the Goal holds now.
        assert len(saved) == 1 and len(refused) == 1, (round, answers)
        assert json.loads(saved[0])["objective"] == stored and stored in edits
        assert json.dumps(stored) in refused[0]
