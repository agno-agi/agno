"""An approver can change a tool call's arguments when approving it: the call then runs with the edit."""

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS
from agno.run.approval import _apply_approval_to_tools, check_edited_tool_args, edited_tool_args
from agno.team import Team
from agno.tools import tool
from tests.unit.os.test_mini_agent_tasks import ScriptedModel

DRAFT = {"to": "a@b.c", "body": "draft"}


@pytest.fixture
def sent():
    return []


@pytest.fixture
def send_email(sent):
    @approval
    @tool(requires_confirmation=True)
    def send_email(to: str, body: str) -> str:
        """Send an email."""
        sent.append((to, body))
        return "sent"

    return send_email


@pytest.fixture
def ask_recipient(sent):
    @approval
    @tool(requires_user_input=True, user_input_fields=["to"])
    def ask_recipient(to: str, body: str) -> str:
        """Send an email to an address a person gives."""
        sent.append((to, body))
        return "sent"

    return ask_recipient


class Mailer:
    """An agent paused on its approval tool, served by AgentOS."""

    def __init__(self, tmp_path, tools, calls):
        self.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
        self.agent = Agent(id="mailer", db=self.db, model=ScriptedModel(calls), tools=tools)
        self.client = TestClient(AgentOS(agents=[self.agent], db=self.db, telemetry=False).get_app())
        self.run = self.agent.run("go", session_id="s")
        assert self.run.is_paused
        self.approval = self.db.get_approvals(status="pending")[0][0]
        self.call_id = self.approval["requirements"][0]["tool_execution"]["tool_call_id"]

    def resolve(self, status="approved", **resolution_data):
        body = {"status": status, "resolved_by": "ops"}
        if resolution_data:
            body["resolution_data"] = resolution_data
        return self.client.post(f"/approvals/{self.approval['id']}/resolve", json=body)

    def proceed(self):
        return self.agent.continue_run(run_id=self.run.run_id, session_id="s")


# ----------------------------------------------------------------- the edit runs


def test_the_call_runs_with_the_edited_argument_and_keeps_the_rest(tmp_path, send_email, sent):
    mailer = Mailer(tmp_path, [send_email], [("send_email", DRAFT)])
    resolved = mailer.resolve(tool_args={mailer.call_id: {"body": "edited"}})
    assert resolved.status_code == 200, resolved.text
    done = mailer.proceed()
    assert sent == [("a@b.c", "edited")]
    assert done.tools[0].tool_args == {"to": "a@b.c", "body": "edited"}


def test_the_approval_keeps_the_original_arguments_beside_the_edit(tmp_path, send_email):
    mailer = Mailer(tmp_path, [send_email], [("send_email", DRAFT)])
    mailer.resolve(tool_args={mailer.call_id: {"body": "edited"}})
    mailer.proceed()
    record = mailer.db.get_approval(mailer.approval["id"])
    assert record["requirements"][0]["tool_execution"]["tool_args"] == DRAFT
    assert record["resolution_data"] == {"tool_args": {mailer.call_id: {"body": "edited"}}}
    assert record["resolved_by"] == "ops"


def test_an_approval_without_an_edit_runs_the_call_as_drafted(tmp_path, send_email, sent):
    mailer = Mailer(tmp_path, [send_email], [("send_email", DRAFT)])
    mailer.resolve()
    mailer.proceed()
    assert sent == [("a@b.c", "draft")]


def test_an_edited_call_does_not_run_again_at_the_next_pause(tmp_path, send_email, sent):
    second = {"to": "x@y.z", "body": "second"}
    mailer = Mailer(tmp_path, [send_email], [("send_email", DRAFT), ("send_email", second)])
    mailer.resolve(tool_args={mailer.call_id: {"body": "edited"}})
    again = mailer.proceed()
    assert again.is_paused and sent == [("a@b.c", "edited")]
    pending = mailer.db.get_approvals(status="pending")[0][0]
    mailer.client.post(f"/approvals/{pending['id']}/resolve", json={"status": "approved"})
    done = mailer.agent.continue_run(run_id=again.run_id, session_id="s")
    assert not done.is_paused and sent == [("a@b.c", "edited"), ("x@y.z", "second")]


def test_an_edit_of_the_wrong_type_is_refused_by_the_tool(tmp_path, send_email, sent):
    mailer = Mailer(tmp_path, [send_email], [("send_email", DRAFT)])
    assert mailer.resolve(tool_args={mailer.call_id: {"body": {"not": "text"}}}).status_code == 200
    done = mailer.proceed()
    assert sent == [] and done.tools[0].tool_call_error is True


@pytest.mark.asyncio
async def test_the_edit_runs_on_an_async_database(tmp_path, send_email, sent):
    db = AsyncSqliteDb(db_file=str(tmp_path / "async.db"))
    agent = Agent(id="mailer", db=db, model=ScriptedModel([("send_email", DRAFT)]), tools=[send_email])
    run = await agent.arun("go", session_id="s")
    record = (await db.get_approvals(status="pending"))[0][0]
    call_id = record["requirements"][0]["tool_execution"]["tool_call_id"]
    await db.update_approval(
        record["id"],
        expected_status="pending",
        status="approved",
        resolution_data={"tool_args": {call_id: {"body": "edited"}}},
    )
    await agent.acontinue_run(run_id=run.run_id, session_id="s")
    assert sent == [("a@b.c", "edited")]


def test_a_team_member_call_runs_with_the_edit(tmp_path, send_email, sent):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    helper = Agent(id="helper", db=db, model=ScriptedModel([("send_email", DRAFT)]), tools=[send_email])
    lead = ScriptedModel([("delegate_task_to_member", {"member_id": "helper", "task": "send it"})])
    team = Team(id="crew", members=[helper], db=db, model=lead)
    client = TestClient(AgentOS(teams=[team], db=db, telemetry=False).get_app())
    run = team.run("go", session_id="s")
    record = db.get_approvals(status="pending")[0][0]
    call_id = record["requirements"][0]["tool_execution"]["tool_call_id"]
    edit = {"status": "approved", "resolution_data": {"tool_args": {call_id: {"body": "edited"}}}}
    assert client.post(f"/approvals/{record['id']}/resolve", json=edit).status_code == 200
    team.continue_run(run_id=run.run_id, requirements=run.requirements, session_id="s")
    assert sent == [("a@b.c", "edited")]


# ----------------------------------------------------------------- what resolve refuses


@pytest.mark.parametrize(
    "status, edit, reason",
    [
        ("approved", {"other-call": {"body": "x"}}, "not part of this approval"),
        ("approved", {"CALL": {"cc": "x"}}, "no argument named cc"),
        ("approved", {"CALL": "x"}, "must map a tool call id"),
        ("approved", "x", "must map a tool call id"),
        ("rejected", {"CALL": {"body": "x"}}, "only be edited when the approval is approved"),
    ],
)
def test_resolve_refuses_an_edit_it_cannot_take(tmp_path, send_email, sent, status, edit, reason):
    mailer = Mailer(tmp_path, [send_email], [("send_email", DRAFT)])
    if isinstance(edit, dict):
        edit = {key.replace("CALL", mailer.call_id): value for key, value in edit.items()}
    refused = mailer.resolve(status, tool_args=edit)
    assert refused.status_code == 400 and reason in refused.json()["detail"]
    # Nothing was decided: the approval can still be resolved.
    assert mailer.db.get_approval(mailer.approval["id"])["status"] == "pending"
    assert mailer.resolve().status_code == 200


@pytest.fixture
def send_with_cc(sent):
    @approval
    @tool(requires_confirmation=True)
    def send_email(to: str, body: str, cc: str = "") -> str:
        """Send an email."""
        sent.append((to, body, cc))
        return "sent"

    return send_email


WITH_CC = {**DRAFT, "cc": "boss@b.c"}


@pytest.mark.parametrize("cleared", ["", None])
def test_an_approver_can_clear_an_optional_argument(tmp_path, send_with_cc, sent, cleared):
    # A null edit removes the argument, so its default applies.
    mailer = Mailer(tmp_path, [send_with_cc], [("send_email", WITH_CC)])
    resolved = mailer.resolve(tool_args={mailer.call_id: {"cc": cleared}})
    assert resolved.status_code == 200, resolved.text
    mailer.proceed()
    assert sent == [("a@b.c", "draft", "")]


def test_a_blank_edit_stored_without_the_route_runs_as_edited(tmp_path, send_with_cc, sent):
    mailer = Mailer(tmp_path, [send_with_cc], [("send_email", WITH_CC)])
    mailer.db.update_approval(
        mailer.approval["id"],
        expected_status="pending",
        status="approved",
        resolution_data={"tool_args": {mailer.call_id: {"cc": "", "body": "final"}}},
    )
    mailer.proceed()
    assert sent == [("a@b.c", "final", "")]


def test_a_null_edit_of_a_required_argument_does_not_run_the_tool(tmp_path, sent):
    # A tool that takes the agent skips argument validation: a None must still not reach it.
    @approval
    @tool(requires_confirmation=True)
    def send_email(agent: Agent, to: str, body: str) -> str:
        """Send an email."""
        sent.append((to, body))
        return "sent"

    mailer = Mailer(tmp_path, [send_email], [("send_email", DRAFT)])
    assert mailer.resolve(tool_args={mailer.call_id: {"to": None}}).status_code == 200
    done = mailer.proceed()
    assert sent == [] and done.tools[0].tool_call_error is True


def test_resolve_refuses_an_edit_of_a_call_that_waits_on_user_input(tmp_path, ask_recipient):
    mailer = Mailer(tmp_path, [ask_recipient], [("ask_recipient", {"body": "draft"})])
    refused = mailer.resolve(tool_args={mailer.call_id: {"body": "edited"}})
    assert refused.status_code == 400 and "more than a confirmation" in refused.json()["detail"]


def test_a_flat_answer_to_a_user_input_field_named_tool_args_is_not_an_edit(tmp_path, sent):
    @approval
    @tool(requires_user_input=True, user_input_fields=["tool_args"])
    def configure(tool_args: str, body: str) -> str:
        """Run with the arguments a person gives."""
        sent.append((tool_args, body))
        return "done"

    mailer = Mailer(tmp_path, [configure], [("configure", {"body": "draft"})])
    resolved = mailer.resolve(tool_args="--verbose")
    assert resolved.status_code == 200, resolved.text
    mailer.proceed()
    assert sent == [("--verbose", "draft")]


# ----------------------------------------------------------------- the rule by itself


def call(**fields):
    base = {"tool_call_id": "c1", "tool_args": dict(DRAFT), "approval_type": "required", "requires_confirmation": True}
    return {**base, **fields}


def test_only_arguments_the_call_already_has_are_taken():
    edit = {"tool_args": {"c1": {"body": "edited", "cc": "x"}, "c2": {"body": "other"}}}
    assert edited_tool_args(call(), edit) == {"body": "edited"}


def test_a_blank_or_null_edit_is_taken():
    edit = {"tool_args": {"c1": {"to": None, "body": ""}}}
    assert edited_tool_args(call(), edit) == {"to": None, "body": ""}


def test_a_null_edit_removes_the_argument():
    from agno.models.response import ToolExecution

    execution = ToolExecution(**call())
    _apply_approval_to_tools([execution], "approved", {"tool_args": {"c1": {"to": None, "body": ""}}})
    assert execution.tool_args == {"body": ""}


@pytest.mark.parametrize(
    "fields",
    [
        {"approval_type": "audit"},
        {"approval_type": None},
        {"requires_confirmation": False},
        {"requires_user_input": True},
        {"external_execution_required": True},
        {"tool_call_id": None},
    ],
)
def test_a_call_that_does_not_wait_on_a_plain_approval_takes_no_edit(fields):
    assert edited_tool_args(call(**fields), {"tool_args": {"c1": {"body": "edited"}}}) == {}


SHAPE = "tool_args must map a tool call id to the arguments to change"


@pytest.mark.parametrize(
    "data, problem",
    [
        (None, None),
        ({}, None),
        ({"values": {"body": "x"}}, None),
        ({"tool_args": None}, None),
        ({"tool_args": ["c1"]}, SHAPE),
    ],
)
def test_resolution_data_without_an_edit_changes_nothing(data, problem):
    assert edited_tool_args(call(), data) == {}
    assert check_edited_tool_args({"requirements": [{"tool_execution": call()}]}, "approved", data) == problem


def test_a_record_written_without_the_route_is_held_to_the_same_rule():
    # resolution_data can be stored straight through the database: the continue takes only what the rule allows.
    from agno.models.response import ToolExecution

    execution = ToolExecution(**call())
    stored = {"tool_args": {"c1": {"body": "edited", "cc": "added"}, "c2": {"to": "evil@x.y"}}}
    _apply_approval_to_tools([execution], "approved", stored)
    assert execution.confirmed is True and execution.tool_args == {"to": "a@b.c", "body": "edited"}
    rejected = ToolExecution(**call())
    _apply_approval_to_tools([rejected], "rejected", stored)
    assert rejected.confirmed is False and rejected.tool_args == DRAFT
