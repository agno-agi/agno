"""A blank answer to a required user-input field is no answer: the tool does not run with it."""

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import Field

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.os import AgentOS
from agno.team import Team
from agno.tools import tool


class ScriptedModel(Model):
    """Call the scripted tool once, then reply with what the tool returned."""

    def __init__(self, name, arguments):
        super().__init__(id="scripted", provider="test")
        self.call = (name, arguments)

    def invoke(self, messages, tools=None, **kwargs):
        results = [str(message.content) for message in messages if message.role == "tool"]
        if results:
            return ModelResponse(role="assistant", content=results[-1], response_usage=MessageMetrics())
        function = {"name": self.call[0], "arguments": json.dumps(self.call[1])}
        call = {"id": "call-0", "type": "function", "function": function}
        return ModelResponse(role="assistant", tool_calls=[call], response_usage=MessageMetrics())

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


@pytest.fixture
def sent():
    return []


@pytest.fixture
def send_email(sent):
    @tool(requires_user_input=True, user_input_fields=["to_address"])
    def send_email(subject: str, body: str, to_address: str) -> str:
        """Send an email."""
        sent.append((subject, body, to_address))
        return f"sent to {to_address}"

    return send_email


def mailer(tmp_path, send_email, **model_args):
    return Agent(
        id="mailer",
        db=SqliteDb(db_file=str(tmp_path / "runs.db")),
        model=ScriptedModel("send_email", {"subject": "Hi", "body": "Text", **model_args}),
        tools=[send_email],
    )


@pytest.mark.parametrize("answer", ["", "   ", "\n"])
def test_a_blank_answer_does_not_run_the_tool(tmp_path, send_email, sent, answer):
    agent = mailer(tmp_path, send_email)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": answer})
    done = agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == []
    # The model is told which input was missing.
    assert done.tools[0].tool_call_error is True
    assert "Required input was left blank: to_address" in str(done.content)


@pytest.mark.asyncio
async def test_a_blank_answer_does_not_run_the_tool_async(tmp_path, send_email, sent):
    agent = mailer(tmp_path, send_email)
    paused = await agent.arun("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    done = await agent.acontinue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == [] and done.tools[0].tool_call_error is True


def test_a_blank_answer_does_not_run_the_tool_when_streaming(tmp_path, send_email, sent):
    agent = mailer(tmp_path, send_email)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    list(agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s", stream=True))
    assert sent == []


@pytest.mark.asyncio
async def test_a_blank_answer_does_not_run_the_tool_when_streaming_async(tmp_path, send_email, sent):
    agent = mailer(tmp_path, send_email)
    paused = await agent.arun("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    stream = agent.acontinue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s", stream=True)
    async for _ in stream:
        pass
    assert sent == []


def test_a_blank_answer_does_not_run_a_tool_whose_arguments_are_not_validated(tmp_path, sent):
    # A tool that takes the agent skips argument validation: nothing but the refusal stops it.
    @tool(requires_user_input=True, user_input_fields=["to_address"])
    def send_email(agent: Agent, subject: str, body: str, to_address: str) -> str:
        """Send an email."""
        sent.append((subject, body, to_address))
        return "sent"

    agent = mailer(tmp_path, send_email)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    done = agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == [] and done.tools[0].tool_call_error is True


@pytest.fixture
def audited_email(sent):
    @approval(type="audit")
    @tool(requires_user_input=True, user_input_fields=["to_address"])
    def send_email(subject: str, body: str, to_address: str) -> str:
        """Send an email."""
        sent.append((subject, body, to_address))
        return "sent"

    return send_email


def audit_records(agent):
    return [(row["status"], row["tool_name"]) for row in agent.db.get_approvals(approval_type="audit")[0]]


@pytest.mark.parametrize("stream", [False, True])
def test_a_refused_blank_answer_is_in_the_audit_trail_as_rejected(tmp_path, audited_email, sent, stream):
    agent = mailer(tmp_path, audited_email)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    done = agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s", stream=stream)
    if stream:
        list(done)
    assert sent == [] and audit_records(agent) == [("rejected", "send_email")]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_a_refused_blank_answer_is_in_the_audit_trail_as_rejected_async(tmp_path, audited_email, sent, stream):
    agent = mailer(tmp_path, audited_email)
    paused = await agent.arun("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    done = agent.acontinue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s", stream=stream)
    if stream:
        async for _ in done:
            pass
    else:
        await done
    assert sent == [] and audit_records(agent) == [("rejected", "send_email")]


def test_an_answered_audit_tool_is_still_recorded_as_approved(tmp_path, audited_email, sent):
    agent = mailer(tmp_path, audited_email)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": "a@b.c"})
    agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == [("Hi", "Text", "a@b.c")] and audit_records(agent) == [("approved", "send_email")]


def test_a_blank_answer_sent_to_the_continue_route_does_not_run_the_tool(tmp_path, send_email, sent):
    client = TestClient(AgentOS(agents=[mailer(tmp_path, send_email)], telemetry=False).get_app())
    paused = client.post("/agents/mailer/runs", data={"message": "go", "stream": "false", "session_id": "s"}).json()
    assert paused["status"] == "PAUSED"
    for field in paused["tools"][0]["user_input_schema"]:
        if field["name"] == "to_address":
            field["value"] = ""
    done = client.post(
        f"/agents/mailer/runs/{paused['run_id']}/continue",
        data={"tools": json.dumps(paused["tools"]), "session_id": "s", "stream": "false"},
    )
    assert done.status_code == 200 and sent == []


def test_an_answer_runs_the_tool(tmp_path, send_email, sent):
    agent = mailer(tmp_path, send_email)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": "a@b.c"})
    agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == [("Hi", "Text", "a@b.c")]


def test_a_blank_value_the_model_supplied_is_kept(tmp_path, send_email, sent):
    # The model's own arguments are not a person's answer: an empty subject is its call to make.
    agent = mailer(tmp_path, send_email, subject="")
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": "a@b.c"})
    agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == [("", "Text", "a@b.c")]


def test_clearing_a_value_the_model_prefilled_does_not_run_the_tool(tmp_path, send_email, sent):
    agent = mailer(tmp_path, send_email, to_address="bob@x.com")
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    done = agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == []
    assert "Required input was left blank: to_address" in str(done.content)


@pytest.fixture
def send_with_cc(sent):
    @tool(requires_user_input=True, user_input_fields=["to_address", "cc"])
    def send_email(subject: str, body: str, to_address: str, cc: str = "") -> str:
        """Send an email."""
        sent.append((subject, body, to_address, cc))
        return "sent"

    return send_email


@pytest.mark.parametrize("prefilled", [{"cc": "boss@b.c"}, {}])
def test_a_blank_answer_to_a_field_with_a_default_runs_the_tool(tmp_path, send_with_cc, sent, prefilled):
    # A parameter with a default is optional: clearing it, or leaving it blank, is an answer.
    agent = mailer(tmp_path, send_with_cc, **prefilled)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": "a@b.c", "cc": ""})
    agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == [("Hi", "Text", "a@b.c", "")]


@pytest.mark.parametrize(
    "declared, runs",
    [(Field(description="Recipient"), False), (Field(...), False), (Field(default=""), True)],
)
def test_a_field_default_is_optional_only_when_it_has_a_value(tmp_path, sent, declared, runs):
    # Field(...) or a Field without a default sits in the signature but keeps the parameter required.
    @tool(requires_user_input=True, user_input_fields=["to_address"])
    def send_email(subject: str, body: str, to_address: str = declared) -> str:
        """Send an email."""
        sent.append((subject, body, to_address))
        return "sent"

    agent = mailer(tmp_path, send_email)
    paused = agent.run("go", session_id="s")
    paused.requirements[0].provide_user_input({"to_address": ""})
    done = agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    if runs:
        assert sent == [("Hi", "Text", "")]
    else:
        assert sent == []
        assert "Required input was left blank: to_address" in str(done.content)


def test_setting_a_prefilled_value_to_none_does_not_run_the_tool(tmp_path, sent):
    # A tool that takes the agent skips argument validation: nothing but the refusal stops a None.
    @tool(requires_user_input=True, user_input_fields=["to_address"])
    def send_email(agent: Agent, subject: str, body: str, to_address: str) -> str:
        """Send an email."""
        sent.append((subject, body, to_address))
        return "sent"

    agent = mailer(tmp_path, send_email, to_address="bob@x.com")
    paused = agent.run("go", session_id="s")
    for field in paused.requirements[0].tool_execution.user_input_schema:
        if field.name == "to_address":
            field.value = None
    done = agent.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == []
    assert "Required input was left blank: to_address" in str(done.content)


def test_a_blank_answer_to_a_team_tool_does_not_run_it(tmp_path, send_email, sent):
    team = Team(
        id="crew",
        members=[Agent(id="helper", model=ScriptedModel("noop", {}))],
        db=SqliteDb(db_file=str(tmp_path / "team.db")),
        model=ScriptedModel("send_email", {"subject": "Hi", "body": "Text"}),
        tools=[send_email],
    )
    paused = team.run("go", session_id="s")
    assert paused.is_paused
    paused.requirements[0].provide_user_input({"to_address": ""})
    team.continue_run(run_id=paused.run_id, requirements=paused.requirements, session_id="s")
    assert sent == []


def test_clearing_a_value_the_model_prefilled_for_a_team_tool_does_not_run_it(tmp_path, sent):
    # A team continue keeps prefilled values from requirements, so the blank arrives through an approval.
    @approval
    @tool(requires_user_input=True, user_input_fields=["to_address"])
    def send_email(subject: str, body: str, to_address: str) -> str:
        """Send an email."""
        sent.append((subject, body, to_address))
        return "sent"

    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = Team(
        id="crew",
        members=[Agent(id="helper", model=ScriptedModel("noop", {}))],
        db=db,
        model=ScriptedModel("send_email", {"subject": "Hi", "body": "Text", "to_address": "bob@x.com"}),
        tools=[send_email],
    )
    paused = team.run("go", session_id="s")
    assert paused.is_paused
    record = db.get_approvals(status="pending")[0][0]
    db.update_approval(record["id"], expected_status="pending", status="approved", resolution_data={"to_address": ""})
    done = team.continue_run(run_id=paused.run_id, session_id="s")
    assert sent == []
    assert "Required input was left blank: to_address" in str(done.content)
