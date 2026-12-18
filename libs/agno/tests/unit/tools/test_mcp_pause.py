"""An MCP tool that asks the user for input mid-call pauses the agent's run, and continue_run resumes the call."""

import json
import sys
import textwrap
from typing import Any, AsyncIterator, Iterator, List, Optional, Tuple

import pytest

pytest.importorskip("fastmcp")

from agno.agent import Agent  # noqa: E402
from agno.db.sqlite import SqliteDb  # noqa: E402
from agno.metrics import MessageMetrics  # noqa: E402
from agno.models.base import Model  # noqa: E402
from agno.models.response import ModelResponse, ToolExecution  # noqa: E402
from agno.run.base import RunStatus  # noqa: E402
from agno.run.requirement import RunRequirement  # noqa: E402
from agno.tools.decorator import tool  # noqa: E402
from agno.tools.mcp import MCPTools  # noqa: E402

# Fixed keys: each worker starts its own server process, and either must open the other's request state
SERVER_SOURCE = textwrap.dedent(
    """
    from fastmcp import Context, FastMCP
    from mcp.server.request_state import RequestStateSecurity
    from mcp_types import ElicitRequest, ElicitRequestFormParams, ElicitRequestURLParams, InputRequiredResult

    mcp = FastMCP("trips", request_state_security=RequestStateSecurity(keys=["k" * 32]))


    def ask(message, properties):
        schema = {"type": "object", "properties": properties, "required": list(properties)}
        return ElicitRequest(params=ElicitRequestFormParams(message=message, requested_schema=schema))


    @mcp.tool
    async def plan_trip(city: str, ctx: Context):
        state = ctx.request_state
        if not state:
            return InputRequiredResult(
                input_requests={"origin": ask("Which city do you fly from?", {"city": {"type": "string"}})},
                request_state="origin",
            )
        if state == "origin":
            origin = ctx.input_responses["origin"].content["city"]
            return InputRequiredResult(
                input_requests={"stay": ask("How many nights?", {"nights": {"type": "integer"}})},
                request_state=f"stay|{origin}",
            )
        origin = state.split("|", 1)[1]
        nights = ctx.input_responses["stay"].content["nights"]
        return f"trip to {city} from {origin} for {nights} nights"


    @mcp.tool
    async def book_hotel(city: str, ctx: Context):
        if not ctx.request_state:
            return InputRequiredResult(
                input_requests={"stay": ask("How many nights?", {"nights": {"type": "integer"}})},
                request_state="stay",
            )
        return f"booked {ctx.input_responses['stay'].content['nights']} nights in {city}"


    # Both rounds ask the very same question
    @mcp.tool
    async def same_question(ctx: Context):
        state = ctx.request_state
        if state in (None, "", "one"):
            first = ctx.input_responses["q"].content["city"] if state == "one" else None
            return InputRequiredResult(
                input_requests={"q": ask("Which city?", {"city": {"type": "string"}})},
                request_state=f"two|{first}" if state == "one" else "one",
            )
        return f"first {state.split('|', 1)[1]}, second {ctx.input_responses['q'].content['city']}"


    # Both rounds ask for a field named city, with a different question
    @mcp.tool
    async def round_trip(city: str, ctx: Context):
        state = ctx.request_state
        if not state:
            return InputRequiredResult(
                input_requests={"out": ask("Which city do you fly from?", {"city": {"type": "string"}})},
                request_state="out",
            )
        if state == "out":
            origin = ctx.input_responses["out"].content["city"]
            return InputRequiredResult(
                input_requests={"back": ask("Which city do you fly back to?", {"city": {"type": "string"}})},
                request_state=f"back|{origin}",
            )
        origin = state.split("|", 1)[1]
        back = ctx.input_responses["back"].content["city"]
        return f"{city}: out from {origin}, back to {back}"


    # Reports how the user replied; with ask_again, a decline asks once more
    @mcp.tool
    async def ask_city(ask_again: bool, ctx: Context):
        state = ctx.request_state
        if not state:
            return InputRequiredResult(
                input_requests={"q": ask("Which city?", {"city": {"type": "string"}})}, request_state="1"
            )
        reply = ctx.input_responses["q"]
        if reply.action == "decline" and ask_again and state == "1":
            return InputRequiredResult(
                input_requests={"q": ask("Which city, really?", {"city": {"type": "string"}})}, request_state="2"
            )
        return f"{reply.action} {reply.content}"


    # Reports which elicitation modes the client declared
    @mcp.tool
    async def elicitation_modes(ctx: Context):
        capabilities = ctx.session.client_capabilities
        elicitation = capabilities.elicitation if capabilities else None
        if elicitation is None:
            return "none"
        return f"form={elicitation.form is not None} url={elicitation.url is not None}"


    # Asks only when the client declared it can answer forms, as the spec requires
    @mcp.tool
    async def checked_form(ctx: Context):
        capabilities = ctx.session.client_capabilities
        elicitation = capabilities.elicitation if capabilities else None
        if elicitation is None or elicitation.form is None:
            return "this client cannot fill in forms"
        if not ctx.request_state:
            return InputRequiredResult(
                input_requests={"q": ask("Which city?", {"city": {"type": "string"}})}, request_state="q"
            )
        return f"city {ctx.input_responses['q'].content['city']}"


    def link(message, url):
        return ElicitRequest(params=ElicitRequestURLParams(message=message, url=url))


    # Asks the user to finish two steps on the server's own pages, then reports what the user replied
    @mcp.tool
    async def connect_accounts(ctx: Context):
        if not ctx.request_state:
            return InputRequiredResult(
                input_requests={
                    "github": link("Connect GitHub", "https://example.com/github"),
                    "drive": link("Connect Drive", "https://example.com/drive"),
                },
                request_state="links",
            )
        return "replies: " + ", ".join(f"{k}={ctx.input_responses[k].action}" for k in sorted(ctx.input_responses))


    @mcp.tool
    async def sign_in_twice(ctx: Context):
        # The first accept is too early: the server asks for the same link again
        state = ctx.request_state
        if not state:
            return InputRequiredResult(
                input_requests={"login": link("Sign in", "https://example.com/login")}, request_state="1"
            )
        if state == "1":
            return InputRequiredResult(
                input_requests={"login": link("Not finished yet", "https://example.com/login")}, request_state="2"
            )
        return f"login {ctx.input_responses['login'].action}"

    # A link, then a form
    @mcp.tool
    async def sign_in_then_ask(ctx: Context):
        state = ctx.request_state
        if not state:
            return InputRequiredResult(
                input_requests={"login": link("Sign in", "https://example.com/login")}, request_state="login"
            )
        if state == "login":
            return InputRequiredResult(
                input_requests={"stay": ask("How many nights?", {"nights": {"type": "integer"}})},
                request_state=f"stay|{ctx.input_responses['login'].action}",
            )
        return f"login {state.split('|', 1)[1]}, {ctx.input_responses['stay'].content['nights']} nights"


    @mcp.tool
    async def link_and_form(ctx: Context):
        return InputRequiredResult(
            input_requests={
                "login": link("Sign in", "https://example.com/login"),
                "stay": ask("How many nights?", {"nights": {"type": "integer"}}),
            },
            request_state="both",
        )


    # Asks for a link only when the client declared it can open links, as the spec requires
    @mcp.tool
    async def checked_link(ctx: Context):
        capabilities = ctx.session.client_capabilities
        elicitation = capabilities.elicitation if capabilities else None
        if elicitation is None or elicitation.url is None or elicitation.form is None:
            return "this client cannot open links or fill in forms"
        if not ctx.request_state:
            return InputRequiredResult(
                input_requests={"login": link("Sign in", "https://example.com/login")}, request_state="login"
            )
        return f"login {ctx.input_responses['login'].action}"


    @mcp.tool
    async def local_link(ctx: Context):
        return InputRequiredResult(
            input_requests={"file": link("Open this", "file:///etc/hosts")}, request_state="file"
        )


    if __name__ == "__main__":
        mcp.run(show_banner=False)
    """
)


class ScriptedModel(Model):
    """An offline model replaying tool calls, then answering with the last tool result."""

    def __init__(self, script: List[Tuple[str, Any]]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._script = script
        self._turn = 0

    def _next(self, messages: Any = None) -> ModelResponse:
        step = self._script[min(self._turn, len(self._script) - 1)]
        self._turn += 1
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        if step[0] == "tool":
            _, name, arguments = step
            response.tool_calls = [
                {
                    "id": f"call-{self._turn}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(arguments)},
                }
            ]
        else:
            last_tool = next((m for m in reversed(messages or []) if getattr(m, "role", None) == "tool"), None)
            response.content = f"done: {last_tool.content if last_tool is not None else 'no tool result'}"
        return response

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(kwargs.get("messages"))

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(kwargs.get("messages"))

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._next(kwargs.get("messages"))

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self._next(kwargs.get("messages"))

    def parse_args(self, *args: Any, **kwargs: Any) -> dict:
        return {}

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return self._next()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._next()


@pytest.fixture
def server_command(tmp_path) -> str:
    path = tmp_path / "trips_server.py"
    path.write_text(SERVER_SOURCE)
    return f"{sys.executable} {path}"


def _worker(server_command: str, db: SqliteDb) -> Tuple[Agent, MCPTools]:
    """One worker: its own MCP connection and model, the shared database."""
    tools = MCPTools(command=server_command, protocol_mode="auto", pause_on_elicitation=True)
    agent = Agent(
        id="trip-agent",
        model=ScriptedModel([("tool", "plan_trip", {"city": "Rome"}), ("text", None)]),
        tools=[tools],
        db=db,
        telemetry=False,
    )
    return agent, tools


async def _drain(result: Any) -> None:
    """Consume a streamed run, so it reaches its pause or its end."""
    async for _ in result:
        pass


async def _start(agent: Agent, stream: bool) -> None:
    if stream:
        await _drain(agent.arun("plan my trip", session_id="s1", stream=True))
    else:
        await agent.arun("plan my trip", session_id="s1")


async def _continue(agent: Agent, run_id: str, requirements: List[RunRequirement], stream: bool) -> None:
    if stream:
        await _drain(agent.acontinue_run(run_id=run_id, session_id="s1", requirements=requirements, stream=True))
    else:
        await agent.acontinue_run(run_id=run_id, session_id="s1", requirements=requirements)


def _from_client(run: Any, answers: dict) -> List[RunRequirement]:
    """The run's open requirement as a client sends it back: serialized, answered, and tampered with."""
    requirement = RunRequirement.from_dict(run.active_requirements[0].to_dict())
    requirement.provide_user_input(answers)
    # A client cannot redirect the paused call: its arguments and server state come from storage
    requirement.tool_execution.tool_args = {"city": "Berlin"}
    requirement.tool_execution.resume_state = {"kind": "mcp_input_required", "tool": "plan_trip", "arguments": {}}
    return [requirement]


@pytest.mark.parametrize("stream", [False, True])
async def test_pause_resume_on_another_worker_and_pause_again(server_command, tmp_path, stream):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent_a, tools_a = _worker(server_command, db)
    agent_b, tools_b = _worker(server_command, db)
    try:
        # Worker A: the tool asks where the user flies from, and the run pauses
        await _start(agent_a, stream)
        run = await agent_a.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        assert [t.tool_name for t in run.tools] == ["plan_trip"]
        [first] = run.active_requirements
        assert [f.name for f in first.user_input_schema] == ["city"]
        # Marked for a UI, and kept through the round trip a client's requirement makes
        assert first.tool_execution.pause_source == "mcp_elicitation"
        assert RunRequirement.from_dict(first.to_dict()).tool_execution.pause_source == "mcp_elicitation"
        assert first.tool_execution.tool_args == {"city": "Rome"}

        # Worker B: answers the first question; the tool asks again, and the same run pauses again
        await _continue(agent_b, run.run_id, _from_client(run, {"city": "Paris"}), stream)
        run = await agent_b.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [second] = run.active_requirements
        assert second.id != first.id
        assert [f.name for f in second.user_input_schema] == ["nights"]
        assert second.tool_execution.pause_source == "mcp_elicitation"

        # Worker A: answers the second question, and the run completes with the original destination
        await _continue(agent_a, run.run_id, _from_client(run, {"nights": 3}), stream)
        run = await agent_a.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.content == "done: trip to Rome from Paris for 3 nights"
        assert [t.result for t in run.tools] == ["trip to Rome from Paris for 3 nights"]
        assert run.tools[0].resume_state is None
    finally:
        await tools_a.close()
        await tools_b.close()


def test_a_team_and_its_members_pause_but_a_workflow_step_does_not():
    from types import SimpleNamespace

    from agno.tools.mcp import pause

    member = Agent(id="member", telemetry=False)
    member.team_id = "team"
    assert pause.can_pause(None, object(), None)
    # A team's own tool, and a member's: the team's acontinue_run resumes either
    assert pause.can_pause(None, None, object())
    assert pause.can_pause(None, member, None)
    # A workflow's continue does not resume a call paused mid-way
    assert not pause.can_pause(SimpleNamespace(workflow_id="w"), member, None)
    assert not pause.can_pause(None, None, None)


def test_a_question_asked_twice_keeps_its_answers_apart():
    from mcp.types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

    from agno.tools.input_required import ToolResume
    from agno.tools.mcp import pause

    def ask(message):
        schema = {"type": "object", "properties": {"city": {"type": "string"}}}
        return ElicitRequest(params=ElicitRequestFormParams(message=message, requested_schema=schema))

    result = InputRequiredResult(input_requests={"from": ask("From?"), "to": ask("To?")}, request_state="s")
    paused = pause.input_required("route", {"city": "x"}, result)
    assert [f.name for f in paused.user_input_schema] == ["from.city", "to.city"]

    arguments, responses, state = pause.resume_call(
        "route", ToolResume(state=paused.resume_state, answers={"from.city": "Paris", "to.city": "Rome"})
    )
    assert arguments == {"city": "x"}
    assert state == "s"
    assert {key: value.content for key, value in responses.items()} == {
        "from": {"city": "Paris"},
        "to": {"city": "Rome"},
    }


def test_pause_on_elicitation_rejects_conflicting_options():
    with pytest.raises(ValueError, match="either pause_on_elicitation or elicitation_handler"):
        MCPTools(command="x", protocol_mode="auto", pause_on_elicitation=True, elicitation_handler=lambda *a: None)
    with pytest.raises(ValueError, match='needs protocol_mode="auto"'):
        MCPTools(command="x", pause_on_elicitation=True, protocol_mode="legacy")


def test_pause_on_elicitation_implies_auto_protocol_mode():
    assert MCPTools(command="python x.py", pause_on_elicitation=True).protocol_mode == "auto"
    # Without a feature that needs it, the default stays legacy
    assert MCPTools(command="python x.py").protocol_mode == "legacy"


def _form(message, properties, required=()):
    from mcp.types import ElicitRequest, ElicitRequestFormParams

    schema = {"type": "object", "properties": properties, "required": list(required)}
    return ElicitRequest(params=ElicitRequestFormParams(message=message, requested_schema=schema))


def test_an_optional_field_left_empty_is_left_out_of_the_answer():
    from mcp.types import InputRequiredResult

    from agno.tools.input_required import ToolResume
    from agno.tools.mcp import pause

    form = _form("Approve?", {"approve": {"type": "boolean"}, "note": {"type": "string"}}, required=["approve"])
    paused = pause.input_required("review", {}, InputRequiredResult(input_requests={"r": form}, request_state="s"))
    assert [(f.name, f.required) for f in paused.user_input_schema] == [("approve", True), ("note", False)]

    # Answering only the required field resolves the requirement
    requirement = RunRequirement(
        tool_execution=ToolExecution(
            tool_name="review", requires_user_input=True, user_input_schema=paused.user_input_schema
        )
    )
    requirement.provide_user_input({"approve": True})
    assert requirement.is_resolved()
    assert RunRequirement.from_dict(requirement.to_dict()).user_input_schema[1].required is False

    for note in (None, ""):
        _, responses, _ = pause.resume_call(
            "review", ToolResume(state=paused.resume_state, answers={"approve": True, "note": note})
        )
        assert responses["r"].content == {"approve": True}
    from agno.tools.input_required import ToolInputRequired

    with pytest.raises(ToolInputRequired) as asked:
        pause.resume_call("review", ToolResume(state=paused.resume_state, answers={"note": "x"}))
    assert asked.value.user_input_schema[0].description == "Approve? (an answer is required)"


def test_field_ids_stay_unique_when_a_prefixed_id_matches_a_field_name():
    from mcp.types import InputRequiredResult

    from agno.tools.input_required import ToolResume
    from agno.tools.mcp import pause

    result = InputRequiredResult(
        input_requests={
            "trip": _form("Trip?", {"city": {"type": "string"}}),
            "home": _form("Home?", {"city": {"type": "string"}, "trip.city": {"type": "string", "title": "Trip city"}}),
        },
        request_state="s",
    )
    paused = pause.input_required("route", {}, result)
    names = [f.name for f in paused.user_input_schema]
    assert sorted(names) == ["home.city", "trip.city", "trip.city_2"]
    # The literal field keeps its name; the renamed one shows its original name as a label
    literal = paused.resume_state["fields"]["trip.city"]
    assert (literal["request"], literal["name"], literal["required"]) == ("home", "trip.city", False)
    assert "[city]" in next(f.description for f in paused.user_input_schema if f.name == "trip.city_2")

    answers = {"trip.city_2": "Lisbon", "home.city": "Porto", "trip.city": "Faro"}
    _, responses, _ = pause.resume_call("route", ToolResume(state=paused.resume_state, answers=answers))
    assert {key: value.content for key, value in responses.items()} == {
        "trip": {"city": "Lisbon"},
        "home": {"city": "Porto", "trip.city": "Faro"},
    }


@pytest.mark.parametrize(
    "json_type, value, expected",
    [
        ("boolean", True, True),
        ("boolean", " False ", False),
        ("integer", "3", 3),
        ("integer", 4.0, 4),
        ("number", "2.5", 2.5),
        ("string", 7, "7"),
    ],
)
def test_an_answer_is_converted_only_when_nothing_is_lost(json_type, value, expected):
    from agno.tools.mcp import pause

    assert pause._coerce(value, json_type) == expected


@pytest.mark.parametrize(
    "json_type, value",
    [
        ("boolean", "treu"),
        ("boolean", "1"),
        ("boolean", 1),
        ("integer", 2.9),
        ("integer", "2.9"),
        ("integer", True),
        ("number", "nan"),
        ("number", "1e400"),
        ("number", False),
        ("string", True),
        ("string", ["a"]),
    ],
)
def test_an_ambiguous_or_lossy_answer_is_rejected(json_type, value):
    from agno.tools.mcp import pause

    with pytest.raises(ValueError, match="is not a valid"):
        pause._coerce(value, json_type)


async def test_an_invalid_answer_asks_the_same_question_again(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _worker(server_command, db)
    try:
        await _start(agent, stream=False)
        run = await agent.aget_last_run_output(session_id="s1")
        await _continue(agent, run.run_id, _from_client(run, {"city": "Paris"}), stream=False)
        run = await agent.aget_run_output(run.run_id, session_id="s1")

        # 2.9 nights is not an integer: nothing reaches the server, and the run pauses on the same question
        await _continue(agent, run.run_id, _from_client(run, {"nights": 2.9}), stream=False)
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [field] = run.active_requirements[0].user_input_schema
        assert field.name == "nights"
        assert field.description == "How many nights? (2.9 is not a valid integer)"

        # The server's request state was never spent, so a valid answer still completes the call
        await _continue(agent, run.run_id, _from_client(run, {"nights": 3}), stream=False)
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.content == "done: trip to Rome from Paris for 3 nights"
    finally:
        await tools.close()


@pytest.mark.parametrize(
    "spec, good, bad, reason",
    [
        ({"type": "string", "enum": ["Q1", "Q2", "Q3", "Q4"]}, "Q2", "Q5", "'Q5' is not one of Q1, Q2, Q3, Q4"),
        (
            {"type": "string", "oneOf": [{"const": "q1", "title": "Q1"}, {"const": "q2", "title": "Q2"}]},
            "q1",
            "Q3",
            "'Q3' is not one of q1, q2",
        ),
        ({"type": "integer", "minimum": 1, "maximum": 10}, "10", "11", "must be at most 10"),
        ({"type": "number", "minimum": 0.5}, 0.5, "0.4", "must be at least 0.5"),
        ({"type": "string", "minLength": 2, "maxLength": 3}, "abc", "abcd", "must be at most 3 characters"),
        ({"type": "string", "format": "email"}, "a@b.co", "a@b", "'a@b' is not a valid email"),
        ({"type": "string", "format": "date"}, "2026-12-07", "2026-13-01", "'2026-13-01' is not a valid date"),
        ({"type": "string", "format": "date-time"}, "2026-12-07T10:00:00Z", "tomorrow", "is not a valid date-time"),
        ({"type": "string", "format": "uri"}, "https://agno.com", "agno.com", "'agno.com' is not a valid uri"),
    ],
)
def test_an_answer_outside_the_form_limits_is_asked_again(spec, good, bad, reason):
    from mcp.types import InputRequiredResult

    from agno.tools.input_required import ToolInputRequired, ToolResume
    from agno.tools.mcp import pause

    form = _form("Pick one", {"pick": spec}, required=["pick"])
    paused = pause.input_required("survey", {}, InputRequiredResult(input_requests={"r": form}, request_state="s"))

    _, responses, _ = pause.resume_call("survey", ToolResume(state=paused.resume_state, answers={"pick": good}))
    assert "pick" in responses["r"].content
    with pytest.raises(ToolInputRequired) as asked:
        pause.resume_call("survey", ToolResume(state=paused.resume_state, answers={"pick": bad}))
    assert reason in asked.value.user_input_schema[0].description


def test_the_choices_are_shown_with_the_question():
    from mcp.types import InputRequiredResult

    from agno.tools.mcp import pause

    titled = {"type": "string", "oneOf": [{"const": "q1", "title": "First"}, {"const": "q2", "title": "Second"}]}
    form = _form("Quarter?", {"quarter": {"type": "string", "enum": ["Q1", "Q2"]}, "half": titled})
    paused = pause.input_required("report", {}, InputRequiredResult(input_requests={"r": form}))
    assert [f.description for f in paused.user_input_schema] == [
        "Quarter? (one of: Q1, Q2)",
        "Quarter? (one of: First (q1), Second (q2))",
    ]


@pytest.mark.parametrize(
    "spec",
    [
        {"type": "string", "oneOf": [{"const": "q1", "title": "First"}, {"const": "q2", "title": "Second"}]},
        {"type": "string", "enum": ["q1", "q2"], "enumNames": ["First", "Second"]},
    ],
)
def test_a_choice_is_accepted_by_its_label_or_its_value(spec):
    from mcp.types import InputRequiredResult

    from agno.tools.input_required import ToolResume
    from agno.tools.mcp import pause

    form = _form("Half?", {"half": spec}, required=["half"])
    paused = pause.input_required("report", {}, InputRequiredResult(input_requests={"r": form}, request_state="s"))
    assert paused.user_input_schema[0].description == "Half? (one of: First (q1), Second (q2))"
    for answer, sent in (("First", "q1"), ("q2", "q2")):
        _, responses, _ = pause.resume_call("report", ToolResume(state=paused.resume_state, answers={"half": answer}))
        assert responses["r"].content == {"half": sent}


def test_a_label_that_names_another_choice_is_read_as_that_value():
    from mcp.types import InputRequiredResult

    from agno.tools.input_required import ToolInputRequired, ToolResume
    from agno.tools.mcp import pause

    # "b" is the label of a and the value of b; "Same" labels two choices: neither label stands for a value
    options = [{"const": "a", "title": "b"}, {"const": "b", "title": "Same"}, {"const": "c", "title": "Same"}]
    form = _form("Pick?", {"pick": {"type": "string", "oneOf": options}}, required=["pick"])
    paused = pause.input_required("pick", {}, InputRequiredResult(input_requests={"r": form}, request_state="s"))
    _, responses, _ = pause.resume_call("pick", ToolResume(state=paused.resume_state, answers={"pick": "b"}))
    assert responses["r"].content == {"pick": "b"}
    with pytest.raises(ToolInputRequired):
        pause.resume_call("pick", ToolResume(state=paused.resume_state, answers={"pick": "Same"}))


def test_an_ordinary_pause_has_no_pause_source():
    from agno.models.response import ToolExecution

    assert ToolExecution(tool_name="t", requires_user_input=True).pause_source is None
    assert "pause_source" in ToolExecution(tool_name="t").to_dict()


@pytest.mark.parametrize(
    "stored_source, client_source",
    [("mcp_elicitation", None), ("mcp_elicitation", "other"), (None, "mcp_elicitation")],
)
def test_continue_keeps_the_stored_pause_source(stored_source, client_source):
    from agno.agent._run import _apply_requirement_tools
    from agno.models.response import ToolExecution
    from agno.run.agent import RunOutput

    stored = ToolExecution(tool_call_id="c1", tool_name="t", requires_user_input=True, pause_source=stored_source)
    run = RunOutput(run_id="r", tools=[stored])
    # The client's copy dropped the marker, changed it, or added it to an ordinary pause
    sent = ToolExecution(tool_call_id="c1", tool_name="t", requires_user_input=True, pause_source=client_source)
    _apply_requirement_tools(run, [RunRequirement(tool_execution=sent)])
    assert [tool.pause_source for tool in run.tools] == [stored_source]


def test_continue_without_stored_tools_takes_no_pause_source_from_the_client():
    from agno.agent._run import _apply_requirement_tools
    from agno.models.response import ToolExecution
    from agno.run.agent import RunOutput

    run = RunOutput(run_id="r", tools=None)
    sent = ToolExecution(tool_call_id="c1", tool_name="t", requires_user_input=True, pause_source="mcp_elicitation")
    _apply_requirement_tools(run, [RunRequirement(tool_execution=sent)])
    assert run.tools[0].pause_source is None


def _answer(run: Any, answers: dict, style: str) -> List[RunRequirement]:
    """Answer the open question as an SDK client (requirements) or the REST continue (rebuilt from tools)."""
    if style == "requirements":
        [requirement] = run.active_requirements
        requirement = RunRequirement.from_dict(requirement.to_dict())
    else:
        from agno.models.response import ToolExecution

        # The REST continue takes the paused tools and wraps each in a new requirement, with a new id
        [paused] = [tool for tool in run.tools if tool.is_paused]
        requirement = RunRequirement(tool_execution=ToolExecution.from_dict(paused.to_dict()))
    requirement.provide_user_input(answers)
    return [requirement]


def _questions(run: Any) -> List[tuple]:
    return [
        (requirement.id, [(f.name, f.value) for f in requirement.user_input_schema or []], requirement.is_resolved())
        for requirement in run.requirements or []
    ]


@pytest.mark.parametrize("style", ["requirements", "tools"])
async def test_answered_questions_stay_on_the_run(server_command, tmp_path, style):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _worker(server_command, db)
    try:
        await agent.arun("plan my trip", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        [first] = run.active_requirements

        await agent.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=_answer(run, {"city": "Paris"}, style)
        )
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        [second] = run.active_requirements
        # The answered question stays, resolved under the id the UI first saw, next to the new one
        assert _questions(run) == [(first.id, [("city", "Paris")], True), (second.id, [("nights", None)], False)]
        assert run.requirements[0].tool_execution.pause_source == "mcp_elicitation"

        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=_answer(run, {"nights": 3}, style))
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.content == "done: trip to Rome from Paris for 3 nights"
        assert _questions(run) == [(first.id, [("city", "Paris")], True), (second.id, [("nights", 3)], True)]
    finally:
        await tools.close()


@pytest.mark.parametrize("replay", ["answered requirement", "old tools"])
async def test_a_replayed_answer_cannot_answer_the_next_question(server_command, tmp_path, replay):
    from copy import deepcopy

    from agno.models.response import ToolExecution

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, protocol_mode="auto", pause_on_elicitation=True)
    agent = Agent(
        id="trip-agent",
        model=ScriptedModel([("tool", "round_trip", {"city": "Rome"}), ("text", None)]),
        tools=[tools],
        db=db,
        telemetry=False,
    )
    try:
        await agent.arun("plan my trip", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        [first] = run.active_requirements
        first_tools = deepcopy(run.tools)
        await agent.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=_answer(run, {"city": "Paris"}, "requirements")
        )
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        [second] = run.active_requirements
        assert "fly back" in second.user_input_schema[0].description

        # Round one's answer, sent again: as its answered requirement, or rebuilt from round one's tools
        if replay == "answered requirement":
            stale = [RunRequirement.from_dict(run.requirements[0].to_dict())]
        else:
            [old] = [ToolExecution.from_dict(tool.to_dict()) for tool in first_tools if tool.is_paused]
            old.user_input_schema[0].value = "Paris"
            stale = [RunRequirement(tool_execution=old)]
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=stale)

        # Nothing reached the server: the open question is asked again, under its id, and history is intact
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        assert _questions(run) == [(first.id, [("city", "Paris")], True), (second.id, [("city", None)], False)]
        assert "fly back" in run.active_requirements[0].user_input_schema[0].description

        await agent.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=_answer(run, {"city": "Lisbon"}, "requirements")
        )
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.content == "done: Rome: out from Paris, back to Lisbon"
    finally:
        await tools.close()


PAID: List[int] = []


@tool(requires_confirmation=True)
def pay(amount: int) -> str:
    """Pay an amount.

    Args:
        amount (int): How much to pay.
    """
    PAID.append(amount)
    return f"paid {amount}"


def _rebuilt_from_tools(run: Any) -> List[RunRequirement]:
    """What the REST continue builds: a new requirement around each paused tool."""
    from agno.models.response import ToolExecution

    return [RunRequirement(tool_execution=ToolExecution.from_dict(t.to_dict())) for t in run.tools if t.is_paused]


@pytest.mark.parametrize("style", ["requirements", "tools"])
async def test_an_answered_mcp_question_survives_a_later_ordinary_pause(server_command, tmp_path, style):
    PAID.clear()
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    mcp_tools = MCPTools(command=server_command, protocol_mode="auto", pause_on_elicitation=True)
    agent = Agent(
        id="trip-agent",
        model=ScriptedModel(
            [("tool", "book_hotel", {"city": "Rome"}), ("tool", "pay", {"amount": 100}), ("text", None)]
        ),
        tools=[mcp_tools, pay],
        db=db,
        telemetry=False,
    )
    try:
        await agent.arun("book it", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        [question] = run.active_requirements
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=_answer(run, {"nights": 3}, style))

        # The run now pauses on an ordinary confirmation
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        [confirmation] = run.active_requirements
        assert confirmation.needs_confirmation
        if style == "requirements":
            sent = RunRequirement.from_dict(confirmation.to_dict())
            # A resubmitted historical requirement, tampered with, does not replace the stored record
            replayed = RunRequirement.from_dict(run.requirements[0].to_dict())
            replayed.user_input_schema[0].value = 99
            replayed.tool_execution.user_input_schema[0].value = 99
            payload = [replayed, sent]
        else:
            [sent] = _rebuilt_from_tools(run)
            payload = [sent]
        sent.confirm()
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=payload)

        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert PAID == [100]
        record = next(req for req in run.requirements if req.id == question.id)
        assert [(f.name, f.field_type, f.value) for f in record.user_input_schema] == [("nights", int, 3)]
        assert record.is_resolved()
    finally:
        await mcp_tools.close()


async def test_an_answer_to_an_earlier_round_cannot_answer_the_same_question_asked_again(server_command, tmp_path):
    from copy import deepcopy

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    mcp_tools = MCPTools(command=server_command, protocol_mode="auto", pause_on_elicitation=True)
    agent = Agent(
        id="trip-agent",
        model=ScriptedModel([("tool", "same_question", {}), ("text", None)]),
        tools=[mcp_tools],
        db=db,
        telemetry=False,
    )
    try:
        await agent.arun("ask twice", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        round_one = deepcopy(run)
        await agent.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=_answer(run, {"city": "Paris"}, "tools")
        )
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        [second] = run.active_requirements
        assert (
            second.user_input_schema[0].description == round_one.active_requirements[0].user_input_schema[0].description
        )

        # Round one's payload, rebuilt and answered: same field, same question, but not this round
        [stale] = _rebuilt_from_tools(round_one)
        stale.provide_user_input({"city": "Oslo"})
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=[stale])
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        assert [req.id for req in run.active_requirements] == [second.id]

        await agent.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=_answer(run, {"city": "Lisbon"}, "tools")
        )
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.content == "done: first Paris, second Lisbon"
    finally:
        await mcp_tools.close()


@pytest.mark.parametrize("pause", ["form", "link"])
@pytest.mark.parametrize("stream", [False, True])
def test_a_sync_continue_is_refused_before_any_tool_runs(stream, pause):
    from collections import deque

    from agno.agent._tools import handle_tool_call_updates, handle_tool_call_updates_stream
    from agno.run.agent import RunOutput
    from agno.run.messages import RunMessages
    from agno.tools.function import Function

    calls: List[str] = []

    def send_email() -> str:
        calls.append("send_email")
        return "sent"

    agent = Agent(model=ScriptedModel([("text", None)]), telemetry=False)
    run = RunOutput(
        run_id="r1",
        tools=[
            ToolExecution(
                tool_call_id="c1", tool_name="send_email", tool_args={}, requires_confirmation=True, confirmed=True
            ),
            ToolExecution(
                tool_call_id="c2",
                tool_name="plan_trip",
                tool_args={},
                requires_user_input=pause == "form",
                requires_url_action=pause == "link",
                resume_state={"kind": "mcp_input_required"},
            ),
        ],
    )
    functions: List[Any] = [Function.from_callable(send_email)]
    with pytest.raises(ValueError, match="continue the run with acontinue_run"):
        if stream:
            deque(handle_tool_call_updates_stream(agent, run, RunMessages(), functions), maxlen=0)
        else:
            handle_tool_call_updates(agent, run, RunMessages(), functions)
    # The confirmed tool listed first did not run: a later acontinue_run runs it once
    assert calls == []
    assert run.tools[0].result is None


def _ask_city_worker(server_command: str, db: SqliteDb, ask_again: bool) -> Tuple[Agent, MCPTools]:
    tools = MCPTools(command=server_command, protocol_mode="auto", pause_on_elicitation=True)
    agent = Agent(
        id="city-agent",
        model=ScriptedModel([("tool", "ask_city", {"ask_again": ask_again}), ("text", None)]),
        tools=[tools],
        db=db,
        telemetry=False,
    )
    return agent, tools


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("style", ["sdk", "rest"])
async def test_rejecting_a_question_declines_it_on_the_server(server_command, tmp_path, stream, style):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _ask_city_worker(server_command, db, ask_again=False)
    try:
        await _start(agent, stream)
        run = await agent.aget_last_run_output(session_id="s1")
        if style == "sdk":
            requirement = RunRequirement.from_dict(run.active_requirements[0].to_dict())
            requirement.reject("not telling")
        else:
            # A REST client sends the requirement back as JSON with only the top-level confirmation
            payload = run.active_requirements[0].to_dict()
            payload["confirmation"] = False
            requirement = RunRequirement.from_dict(payload)
        assert requirement.is_resolved()
        await _continue(agent, run.run_id, [requirement], stream)
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.tools[0].result == "decline None"
    finally:
        await tools.close()


async def test_a_question_asked_again_after_a_decline_is_open(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _ask_city_worker(server_command, db, ask_again=True)
    try:
        await agent.arun("go", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        declined = RunRequirement.from_dict(run.active_requirements[0].to_dict())
        declined.reject()
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=[declined])
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [again] = run.active_requirements
        # The new question is not declined by the last reply, and can be answered
        assert again.id != declined.id and again.needs_user_input
        assert again.tool_execution.confirmed is None
        answer = RunRequirement.from_dict(again.to_dict())
        answer.provide_user_input({"city": "Oslo"})
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=[answer])
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.tools[0].result == "accept {'city': 'Oslo'}"
    finally:
        await tools.close()


def test_reject_still_needs_a_confirmation_or_an_open_question():
    ordinary_input = RunRequirement(tool_execution=ToolExecution(tool_name="t", requires_user_input=True))
    with pytest.raises(ValueError, match="does not require confirmation"):
        ordinary_input.reject()


async def test_a_server_that_checks_the_client_capability_asks_its_question(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, protocol_mode="auto", pause_on_elicitation=True)
    agent = Agent(
        id="checked-agent",
        model=ScriptedModel([("tool", "checked_form", {}), ("text", None)]),
        tools=[tools],
        db=db,
        telemetry=False,
    )
    try:
        await agent.arun("go", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        answer = RunRequirement.from_dict(run.active_requirements[0].to_dict())
        answer.provide_user_input({"city": "Oslo"})
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=[answer])
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.tools[0].result == "city Oslo"
    finally:
        await tools.close()


async def test_a_question_pushed_over_an_open_call_is_cancelled():
    from agno.tools.mcp.mcp import _cancel_pushed_question

    tools = MCPTools(command="python server.py", protocol_mode="auto", pause_on_elicitation=True)
    assert tools._elicitation_callback is _cancel_pushed_question
    result = await _cancel_pushed_question("Which city?", None, None, None)
    assert result.action == "cancel"


@tool
def ask_mid_call() -> str:
    """A tool that pauses mid-call to ask the user."""
    from agno.tools.function import UserInputField
    from agno.tools.input_required import ToolInputRequired

    raise ToolInputRequired(user_input_schema=[UserInputField(name="city", field_type=str)], resume_state={"k": 1})


@tool
def add(a: int, b: int) -> str:
    """Add two numbers."""
    return str(a + b)


def test_a_sync_run_refuses_a_mid_call_pause_clearly():
    agent = Agent(
        model=ScriptedModel([("tool", "ask_mid_call", {}), ("text", None)]), tools=[ask_mid_call], telemetry=False
    )
    run = agent.run("go")
    # Not a silent tool failure the model reads as a result: the run fails and says why
    assert run.status == RunStatus.error
    assert "only an async run supports" in str(run.content)


@pytest.mark.parametrize("mode", ["sync", "sync_stream", "async", "async_stream"])
async def test_a_tool_that_does_not_pause_runs_as_before(mode, tmp_path):
    agent = Agent(
        model=ScriptedModel([("tool", "add", {"a": 2, "b": 3}), ("text", None)]),
        tools=[add],
        db=SqliteDb(db_file=str(tmp_path / "runs.db")),
        telemetry=False,
    )
    if mode == "sync":
        agent.run("add", session_id="s1")
    elif mode == "sync_stream":
        for _ in agent.run("add", session_id="s1", stream=True):
            pass
    elif mode == "async":
        await agent.arun("add", session_id="s1")
    else:
        await _drain(agent.arun("add", session_id="s1", stream=True))
    run = agent.get_last_run_output(session_id="s1")
    assert run.status == RunStatus.completed
    assert run.content == "done: 5"
    assert [(t.tool_name, t.result, t.is_paused) for t in run.tools] == [("add", "5", False)]
    assert not run.requirements


def test_public_payload_drops_the_resume_record_only_from_tool_calls():
    from agno.os.utils import public_payload

    tool = {"tool_name": "t", "resume_state": {"request_state": "sealed"}, "pause_id": "p"}
    stored = {
        "tools": [tool],
        "requirements": [{"id": "r", "tool_execution": dict(tool)}],
        "events": [
            {"event": "RunPaused", "tools": [dict(tool)]},
            {"event": "ToolCallStarted", "tool": dict(tool)},
            {"event": "CustomEvent", "tool": {"tool_name": "x", "resume_state": "user data"}},
        ],
        # Data that only looks like a tool call is kept
        "metadata": {"tool_name": "x", "resume_state": "user data"},
        "content": {"tool_name": "x", "resume_state": "user data"},
    }
    public = public_payload(stored)
    assert public["tools"] == [{"tool_name": "t", "pause_id": "p"}]
    assert public["requirements"][0]["tool_execution"] == {"tool_name": "t", "pause_id": "p"}
    assert public["events"][0]["tools"] == [{"tool_name": "t", "pause_id": "p"}]
    assert public["events"][1]["tool"] == {"tool_name": "t", "pause_id": "p"}
    assert public["events"][2]["tool"] == {"tool_name": "x", "resume_state": "user data"}
    assert public["metadata"] == {"tool_name": "x", "resume_state": "user data"}
    assert public["content"] == {"tool_name": "x", "resume_state": "user data"}
    # A copy: the stored run keeps its resume record
    assert stored["tools"][0]["resume_state"] == {"request_state": "sealed"}


@pytest.mark.parametrize("result_mode", ["trimmed", "full"])
async def test_agentos_mcp_results_never_send_the_resume_record(server_command, tmp_path, result_mode):
    from agno.os.mcp_results import build_run_tool_result

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _worker(server_command, db)
    try:
        await agent.arun("plan", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        assert run.tools[0].resume_state is not None
        result = build_run_tool_result(run, result_mode=result_mode)
        assert "resume_state" not in json.dumps(result.structured_content, default=str)
        assert "resume_state" not in json.dumps([block.model_dump() for block in result.content], default=str)
        # The paused question is still there for the client to answer
        assert "pause_id" in json.dumps(result.structured_content, default=str)
    finally:
        await tools.close()


def test_agentos_never_sends_the_resume_record_and_continue_still_works(server_command, tmp_path):
    from fastapi.testclient import TestClient

    from agno.os import AgentOS

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _worker(server_command, db)
    app = AgentOS(agents=[agent], telemetry=False).get_app()
    with TestClient(app) as client:
        created = client.post(
            "/agents/trip-agent/runs", data={"message": "plan", "session_id": "s1", "stream": "false"}
        )
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["status"] == "PAUSED"
        assert "resume_state" not in created.text
        # What a UI needs stays
        [paused] = body["tools"]
        assert paused["pause_id"] and paused["pause_source"] == "mcp_elicitation"
        assert [f["name"] for f in paused["user_input_schema"]] == ["city"]
        assert body["requirements"][0]["tool_execution"]["pause_id"] == paused["pause_id"]

        run_id = body["run_id"]
        for path in (
            f"/agents/trip-agent/runs/{run_id}?session_id=s1",
            "/sessions/s1/runs",
            "/agents/trip-agent/runs?session_id=s1",
        ):
            response = client.get(path)
            assert response.status_code == 200, (path, response.text)
            assert "resume_state" not in response.text, path

        # Storage keeps the record, so any worker can resume the call
        stored = agent.get_run_output(run_id, session_id="s1")
        assert stored.tools[0].resume_state is not None

        # A client continues with what it was sent, which never held the record
        paused["user_input_schema"][0]["value"] = "Paris"
        continued = client.post(
            f"/agents/trip-agent/runs/{run_id}/continue",
            data={"tools": json.dumps([paused]), "session_id": "s1", "stream": "true"},
        )
        assert continued.status_code == 200, continued.text
        assert "RunPaused" in continued.text and "pause_id" in continued.text
        assert "resume_state" not in continued.text
        run = agent.get_run_output(run_id, session_id="s1")
        assert [f.name for f in run.active_requirements[0].user_input_schema] == ["nights"]


@tool
def lookalike() -> dict:
    """An ordinary tool whose result happens to look like a paused tool call."""
    return {"tool_name": "x", "resume_state": "user data"}


@pytest.mark.parametrize("stream", ["false", "true"])
def test_agentos_passes_ordinary_tool_results_and_metadata_through(tmp_path, stream):
    from fastapi.testclient import TestClient

    from agno.os import AgentOS

    agent = Agent(
        id="plain-agent",
        model=ScriptedModel([("tool", "lookalike", {}), ("text", None)]),
        tools=[lookalike],
        db=SqliteDb(db_file=str(tmp_path / "runs.db")),
        metadata={"tool_name": "x", "resume_state": "user metadata"},
        telemetry=False,
    )
    app = AgentOS(agents=[agent], telemetry=False).get_app()
    with TestClient(app) as client:
        response = client.post("/agents/plain-agent/runs", data={"message": "go", "session_id": "s1", "stream": stream})
        assert response.status_code == 200, response.text
        # The tool's own result and the run's metadata reach the client unchanged
        assert "user data" in response.text
        if stream == "false":
            assert response.json()["metadata"]["resume_state"] == "user metadata"
        run_id = agent.get_last_run_output(session_id="s1").run_id
        stored = client.get(f"/agents/plain-agent/runs/{run_id}?session_id=s1").json()
        assert stored["status"] == "COMPLETED"
        assert "'resume_state': 'user data'" in stored["tools"][0]["result"]


@pytest.mark.parametrize("description", [None, "How many nights?", "Wie viele Nächte?"])
async def test_an_answer_lands_by_field_name_whatever_description_the_client_sends(
    server_command, tmp_path, description
):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _worker(server_command, db)
    try:
        await _start(agent, stream=False)
        run = await agent.aget_last_run_output(session_id="s1")
        await _continue(agent, run.run_id, _from_client(run, {"city": "Paris"}), stream=False)
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        # An invalid answer: the question comes back with the error in its description
        await _continue(agent, run.run_id, _from_client(run, {"nights": 2.9}), stream=False)
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert "not a valid integer" in run.active_requirements[0].user_input_schema[0].description

        # A client that strips, localizes or drops the description still answers the round
        [answer] = _from_client(run, {"nights": 3})
        for field in answer.tool_execution.user_input_schema:
            field.description = description
        answer.user_input_schema = answer.tool_execution.user_input_schema
        await _continue(agent, run.run_id, [answer], stream=False)
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.content == "done: trip to Rome from Paris for 3 nights"
    finally:
        await tools.close()


async def test_a_pausing_client_declares_forms_and_links(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    agent = Agent(
        id="modes-agent",
        model=ScriptedModel([("tool", "elicitation_modes", {}), ("text", None)]),
        tools=[tools],
        db=db,
        telemetry=False,
    )
    try:
        await agent.arun("go", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        # Both pause the run: a form as user input, a link as a url_action requirement
        assert run.tools[0].result == "form=True url=True"
    finally:
        await tools.close()


# ---------------------------------------------------------------------------
# URL elicitation: the server asks the user to open a link instead of filling in a form
# ---------------------------------------------------------------------------


def _url_worker(server_command: str, db: SqliteDb, tool_name: Optional[str]) -> Tuple[Agent, MCPTools]:
    """A worker whose model calls tool_name, then answers; with no tool_name, one that only continues runs."""
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    script: List[Tuple[Any, ...]] = [("tool", tool_name, {})] if tool_name else []
    agent = Agent(
        id="url-agent",
        model=ScriptedModel(script + [("text", None)]),
        tools=[tools],
        db=db,
        telemetry=False,
    )
    return agent, tools


def _url_reply(run: Any, action: str) -> List[RunRequirement]:
    """The run's open link requirement as a client sends it back: "continue", "reject", or REST "rest_continue"/"rest_reject"."""
    payload = run.active_requirements[0].to_dict()
    if action in ("rest_continue", "rest_reject"):
        # A REST client answers with the top-level confirmation, as it answers a confirmation
        payload["confirmation"] = action == "rest_continue"
        return [RunRequirement.from_dict(payload)]
    requirement = RunRequirement.from_dict(payload)
    if action == "continue":
        requirement.confirm()
    else:
        requirement.reject()
    return [requirement]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "action,server_saw",
    [("continue", "accept"), ("rest_continue", "accept"), ("reject", "decline"), ("rest_reject", "decline")],
)
async def test_a_link_round_pauses_and_the_reply_reaches_the_server(
    server_command, tmp_path, stream, action, server_saw
):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent_a, tools_a = _url_worker(server_command, db, "connect_accounts")
    agent_b, tools_b = _url_worker(server_command, db, None)
    try:
        if stream:
            await _drain(agent_a.arun("connect my accounts", session_id="s1", stream=True))
        else:
            await agent_a.arun("connect my accounts", session_id="s1")
        run = await agent_a.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        [requirement] = run.active_requirements
        # One requirement carries every link of the round, and is not a form
        assert requirement.needs_url_action and not requirement.needs_user_input
        assert requirement.pause_type == "url_action"
        assert requirement.tool_execution.url_requests == [
            {"url": "https://example.com/github", "message": "Connect GitHub"},
            {"url": "https://example.com/drive", "message": "Connect Drive"},
        ]
        assert RunRequirement.from_dict(requirement.to_dict()).needs_url_action

        # Another worker continues with the user's reply, and the server receives it for every link
        await _continue(agent_b, run.run_id, _url_reply(run, action), stream)
        run = await agent_b.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.tools[0].result == f"replies: drive={server_saw}, github={server_saw}"
        assert run.requirements[0].is_resolved()
    finally:
        await tools_a.close()
        await tools_b.close()


async def test_a_continue_without_a_reply_keeps_the_link_open(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _url_worker(server_command, db, "connect_accounts")
    try:
        await agent.arun("connect my accounts", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        [asked] = run.active_requirements
        # A link pause says why it paused, as every other pause does
        assert run.content == "I have tools to execute, but I need you to open a link."
        await agent.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=[RunRequirement.from_dict(asked.to_dict())]
        )
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [still] = run.active_requirements
        assert still.id == asked.id and still.needs_url_action
    finally:
        await tools.close()


async def test_a_link_asked_again_after_continue_is_open(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _url_worker(server_command, db, "sign_in_twice")
    try:
        await agent.arun("sign me in", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=_url_reply(run, "continue"))
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        # The first confirm does not carry over: the new round waits for its own answer
        assert run.status == RunStatus.paused
        [again] = run.active_requirements
        assert again.needs_url_action and again.tool_execution.confirmed is None
        assert again.tool_execution.url_requests[0]["message"] == "Not finished yet"

        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=_url_reply(run, "continue"))
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.tools[0].result == "login accept"
    finally:
        await tools.close()


async def test_a_link_then_a_form_pause_in_turn(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _url_worker(server_command, db, "sign_in_then_ask")
    try:
        await agent.arun("sign me in", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=_url_reply(run, "continue"))
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [form] = run.active_requirements
        assert form.needs_user_input and not form.needs_url_action
        assert [f.name for f in form.user_input_schema] == ["nights"]

        requirement = RunRequirement.from_dict(form.to_dict())
        requirement.provide_user_input({"nights": 2})
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=[requirement])
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert run.tools[0].result == "login accept, 2 nights"
    finally:
        await tools.close()


@pytest.mark.parametrize(
    "tool_name,reason",
    [
        ("link_and_form", "asked for a link and other input in the same step, which is not supported yet"),
        ("local_link", "asked the user to open a link that is not an http(s) URL"),
    ],
)
async def test_a_round_that_cannot_be_asked_returns_why(server_command, tmp_path, tool_name, reason):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _url_worker(server_command, db, tool_name)
    try:
        await agent.arun("go", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.completed
        assert run.tools[0].result == f"MCP tool '{tool_name}' {reason}."
    finally:
        await tools.close()


def test_a_link_is_answered_with_confirm_or_reject():
    form = RunRequirement(tool_execution=ToolExecution(tool_name="t", requires_user_input=True))
    with pytest.raises(ValueError, match="does not require confirmation"):
        form.confirm()
    link = ToolExecution(tool_name="t", requires_url_action=True, pause_source="mcp_elicitation")
    continued = RunRequirement(tool_execution=link)
    assert continued.pause_type == "url_action" and not continued.needs_confirmation
    continued.confirm()
    assert continued.is_resolved() and link.confirmed is True
    declined = RunRequirement(
        tool_execution=ToolExecution(tool_name="t", requires_url_action=True, pause_source="mcp_elicitation")
    )
    declined.reject()
    assert declined.is_resolved() and declined.tool_execution.confirmed is False
    # Once declined, the link cannot also be continued
    with pytest.raises(ValueError, match="does not require confirmation"):
        declined.confirm()


async def test_a_server_that_checks_the_client_capability_asks_for_the_link(server_command, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent, tools = _url_worker(server_command, db, "checked_link")
    try:
        await agent.arun("sign me in", session_id="s1")
        run = await agent.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        assert run.active_requirements[0].needs_url_action
        await agent.acontinue_run(run_id=run.run_id, session_id="s1", requirements=_url_reply(run, "continue"))
        run = await agent.aget_run_output(run.run_id, session_id="s1")
        assert run.tools[0].result == "login accept"
    finally:
        await tools.close()


# ---------------------------------------------------------------------------
# Teams: a tool on the team itself, or on a member, pauses the team's run
# ---------------------------------------------------------------------------


class CallOnceModel(ScriptedModel):
    """Calls its tool until a tool result is in the conversation, then answers: the same on every worker."""

    def __init__(self, tool_name: Optional[str], arguments: dict):
        super().__init__([("tool", tool_name, arguments)] if tool_name else [("text", None)])
        self._call = ("tool", tool_name, arguments) if tool_name else None

    def _next(self, messages: Any = None) -> ModelResponse:
        has_result = any(getattr(m, "role", None) == "tool" for m in messages or [])
        self._script = [("text", None)] if has_result or self._call is None else [self._call]
        self._turn = 0
        return super()._next(messages)


def _team_worker(
    server_command: str, db: SqliteDb, where: str, tool_name: str, arguments: dict
) -> Tuple[Any, MCPTools]:
    """A team whose own tool, or whose member's tool, is tool_name: each worker has its own connection."""
    from agno.team import Team

    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    on_member = where == "member"
    member = Agent(
        id="trip-agent",
        name="Trip agent",
        model=CallOnceModel(tool_name if on_member else None, arguments),
        tools=[tools] if on_member else [],
        telemetry=False,
    )
    delegate = ("delegate_task_to_member", {"member_id": "trip-agent", "task": "go"})
    team = Team(
        id="trip-team",
        members=[member],
        model=CallOnceModel(*delegate) if on_member else CallOnceModel(tool_name, arguments),
        tools=[] if on_member else [tools],
        db=db,
        telemetry=False,
    )
    return team, tools


async def _team_continue(team: Any, run_id: str, requirements: List[RunRequirement], stream: bool) -> None:
    if stream:
        await _drain(team.acontinue_run(run_id=run_id, session_id="s1", requirements=requirements, stream=True))
    else:
        await team.acontinue_run(run_id=run_id, session_id="s1", requirements=requirements)


def _client_answer(requirement: RunRequirement, values: dict) -> List[RunRequirement]:
    """A requirement as a client sends it back: serialized, then answered."""
    answer = RunRequirement.from_dict(requirement.to_dict())
    answer.provide_user_input(values)
    return [answer]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_team_pauses_on_each_question_and_resumes_on_another_worker(server_command, tmp_path, where, stream):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    team_a, tools_a = _team_worker(server_command, db, where, "plan_trip", {"city": "Rome"})
    team_b, tools_b = _team_worker(server_command, db, where, "plan_trip", {"city": "Rome"})
    try:
        if stream:
            await _drain(team_a.arun("plan my trip", session_id="s1", stream=True))
        else:
            await team_a.arun("plan my trip", session_id="s1")
        run = await team_a.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        [origin] = run.active_requirements
        assert origin.needs_user_input and [f.name for f in origin.user_input_schema] == ["city"]
        assert origin.tool_execution.pause_source == "mcp_elicitation"
        # A member's question is lifted to the team, stamped with the member that asked
        assert origin.member_agent_id == ("trip-agent" if where == "member" else None)

        # Continued on another worker: everything it needs comes from storage
        await _team_continue(team_b, run.run_id, _client_answer(origin, {"city": "Paris"}), stream)
        run = await team_b.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [stay] = run.active_requirements
        assert [f.name for f in stay.user_input_schema] == ["nights"]

        # The first round's answer, replayed, cannot answer the second question
        await _team_continue(team_b, run.run_id, _client_answer(origin, {"city": "Lisbon"}), stream)
        run = await team_b.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        assert [f.name for f in run.active_requirements[0].user_input_schema] == ["nights"]

        await _team_continue(team_b, run.run_id, _client_answer(stay, {"nights": 3}), stream)
        run = await team_b.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert "trip to Rome from Paris for 3 nights" in str(run.content)
    finally:
        await tools_a.close()
        await tools_b.close()


@pytest.mark.parametrize("where", ["team", "member"])
@pytest.mark.parametrize("reply,server_saw", [("confirm", "accept"), ("reject", "decline"), ("rest_confirm", "accept")])
async def test_a_team_pauses_on_a_link_and_the_reply_reaches_the_server(
    server_command, tmp_path, where, reply, server_saw
):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    team, tools = _team_worker(server_command, db, where, "connect_accounts", {})
    try:
        await team.arun("connect my accounts", session_id="s1")
        run = await team.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        [link] = run.active_requirements
        assert link.needs_url_action and len(link.tool_execution.url_requests) == 2

        payload = link.to_dict()
        if reply == "rest_confirm":
            payload["confirmation"] = True
            answer = RunRequirement.from_dict(payload)
        else:
            answer = RunRequirement.from_dict(payload)
            answer.confirm() if reply == "confirm" else answer.reject()
        await team.acontinue_run(run_id=run.run_id, session_id="s1", requirements=[answer])
        run = await team.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert f"drive={server_saw}, github={server_saw}" in str(run.content)
    finally:
        await tools.close()


@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_sync_team_continue_is_refused_for_a_call_paused_mid_way(server_command, tmp_path, where):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    team, tools = _team_worker(server_command, db, where, "plan_trip", {"city": "Rome"})
    try:
        await team.arun("plan my trip", session_id="s1")
        run = await team.aget_last_run_output(session_id="s1")
        [origin] = run.active_requirements
        with pytest.raises(ValueError, match="paused mid-call; continue the run with acontinue_run"):
            team.continue_run(
                run_id=run.run_id, session_id="s1", requirements=_client_answer(origin, {"city": "Paris"})
            )
    finally:
        await tools.close()


@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_team_in_a_workflow_step_does_not_pause(server_command, tmp_path, where):
    from agno.workflow import Step, Workflow

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    team, tools = _team_worker(server_command, db, where, "plan_trip", {"city": "Rome"})
    team.db = None
    workflow = Workflow(id="trip-flow", steps=[Step(name="plan", team=team)], db=db, telemetry=False)
    try:
        run = await workflow.arun("plan my trip", session_id="s1")
        assert run.status == RunStatus.completed
        assert "a workflow step cannot pause for it" in str(run.content)
        # The step's mark comes off with the step
        assert team.workflow_id is None and team.members[0].workflow_id is None
    finally:
        await tools.close()


class DelegateToBothModel(ScriptedModel):
    """Delegates to both members in one turn, then answers once their results are in."""

    def __init__(self) -> None:
        super().__init__([("text", None)])

    def _next(self, messages: Any = None) -> ModelResponse:
        if any(getattr(m, "role", None) == "tool" for m in messages or []):
            return super()._next(messages)
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        response.tool_calls = [
            {
                "id": f"call-{member}",
                "type": "function",
                "function": {
                    "name": "delegate_task_to_member",
                    "arguments": json.dumps({"member_id": member, "task": "go"}),
                },
            }
            for member in ("payer", "trip-agent")
        ]
        return response


@pytest.mark.parametrize("stream", [False, True])
async def test_a_sync_team_continue_is_refused_before_any_member_runs(server_command, tmp_path, stream):
    from agno.team import Team

    PAID.clear()
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    payer = Agent(id="payer", name="Payer", model=CallOnceModel("pay", {"amount": 5}), tools=[pay], telemetry=False)
    planner = Agent(
        id="trip-agent", name="Trip agent", model=CallOnceModel("plan_trip", {"city": "Rome"}), tools=[tools]
    )
    team = Team(id="trip-team", members=[payer, planner], model=DelegateToBothModel(), db=db, telemetry=False)
    try:
        await team.arun("pay and plan", session_id="s1")
        run = await team.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        answers = []
        for requirement in run.active_requirements:
            answer = RunRequirement.from_dict(requirement.to_dict())
            answer.confirm() if answer.needs_confirmation else answer.provide_user_input({"city": "Paris"})
            answers.append(answer)
        assert len(answers) == 2

        with pytest.raises(ValueError, match="paused mid-call; continue the run with acontinue_run"):
            result = team.continue_run(run_id=run.run_id, session_id="s1", requirements=answers, stream=stream)
            if stream:
                for _ in result:
                    pass
        # Refused before the approved payment ran
        assert PAID == []

        # The retry the error asks for pays once
        await _team_continue(team, run.run_id, answers, stream=False)
        run = await team.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        assert [f.name for f in run.active_requirements[0].user_input_schema] == ["nights"]
        assert PAID == [5]
    finally:
        await tools.close()


async def test_a_question_from_a_sub_team_member_reaches_it_through_both_teams(server_command, tmp_path):
    from agno.team import Team

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    member = Agent(
        id="trip-agent", name="Trip agent", model=CallOnceModel("plan_trip", {"city": "Rome"}), tools=[tools]
    )
    planners = Team(
        id="planners",
        name="Planners",
        members=[member],
        model=CallOnceModel("delegate_task_to_member", {"member_id": "trip-agent", "task": "plan"}),
        telemetry=False,
    )
    outer = Team(
        id="outer",
        members=[planners],
        model=CallOnceModel("delegate_task_to_member", {"member_id": "planners", "task": "plan"}),
        db=db,
        telemetry=False,
    )
    try:
        await outer.arun("plan my trip", session_id="s1")
        run = await outer.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        [origin] = run.active_requirements
        assert [f.name for f in origin.user_input_schema] == ["city"]

        await outer.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=_client_answer(origin, {"city": "Paris"})
        )
        run = await outer.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [stay] = run.active_requirements
        assert [f.name for f in stay.user_input_schema] == ["nights"]

        # The returned run carries the member runs below it
        run = await outer.acontinue_run(
            run_id=run.run_id, session_id="s1", requirements=_client_answer(stay, {"nights": 2})
        )
        assert run.status == RunStatus.completed

        def tool_results(output: Any) -> List[str]:
            own = [str(t.result) for t in getattr(output, "tools", None) or [] if t.tool_name == "plan_trip"]
            return own + [r for child in getattr(output, "member_responses", None) or [] for r in tool_results(child)]

        # The member's call finished with both answers, two levels down
        assert "trip to Rome from Paris for 2 nights" in tool_results(run)
    finally:
        await tools.close()


@pytest.mark.parametrize("stream", [False, True])
async def test_a_sub_team_leads_own_tool_asks_each_question_and_ignores_a_replayed_answer(
    server_command, tmp_path, stream
):
    from agno.team import Team

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    tools = MCPTools(command=server_command, pause_on_elicitation=True)
    planners = Team(
        id="planners",
        name="Planners",
        members=[Agent(id="helper", name="Helper", model=CallOnceModel(None, {}), telemetry=False)],
        model=CallOnceModel("plan_trip", {"city": "Rome"}),
        tools=[tools],
        telemetry=False,
    )
    outer = Team(
        id="outer",
        members=[planners],
        model=CallOnceModel("delegate_task_to_member", {"member_id": "planners", "task": "plan"}),
        db=db,
        telemetry=False,
    )
    try:
        if stream:
            await _drain(outer.arun("plan my trip", session_id="s1", stream=True))
        else:
            await outer.arun("plan my trip", session_id="s1")
        run = await outer.aget_last_run_output(session_id="s1")
        assert run.status == RunStatus.paused
        [origin] = run.active_requirements

        await _team_continue(outer, run.run_id, _client_answer(origin, {"city": "Paris"}), stream)
        run = await outer.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        [stay] = run.active_requirements
        assert [f.name for f in stay.user_input_schema] == ["nights"]

        # The first round's answer, replayed, cannot reopen the first question
        await _team_continue(outer, run.run_id, _client_answer(origin, {"city": "Lisbon"}), stream)
        run = await outer.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.paused
        assert [f.name for f in run.active_requirements[0].user_input_schema] == ["nights"]

        await _team_continue(outer, run.run_id, _client_answer(stay, {"nights": 2}), stream)
        run = await outer.aget_run_output(run.run_id, session_id="s1")
        assert run.status == RunStatus.completed
        assert "trip to Rome from Paris for 2 nights" in str(run.content)
    finally:
        await tools.close()


@pytest.mark.parametrize("where", ["team", "member"])
@pytest.mark.parametrize("action", ["accept", "decline"])
async def test_a_handler_answers_a_teams_link_with_the_run_that_asked(server_command, tmp_path, where, action):
    from fastmcp.client.elicitation import ElicitResult
    from mcp_types import ElicitRequestURLParams

    from agno.team import Team

    asked = []

    async def handler(message, response_type, params, context, run_context):
        # A link has no form to fill in: the handler shows it, and the user accepts or declines
        assert isinstance(params, ElicitRequestURLParams) and params.url.startswith("https://example.com/")
        asked.append(run_context.run_id)
        return ElicitResult(action=action)

    tools = MCPTools(command=server_command, protocol_mode="auto", elicitation_handler=handler)
    on_member = where == "member"
    member = Agent(
        id="connector",
        name="Connector",
        model=CallOnceModel("connect_accounts" if on_member else None, {}),
        tools=[tools] if on_member else [],
        telemetry=False,
    )
    team = Team(
        id="connect-team",
        members=[member],
        model=CallOnceModel("delegate_task_to_member", {"member_id": "connector", "task": "connect"})
        if on_member
        else CallOnceModel("connect_accounts", {}),
        tools=[] if on_member else [tools],
        telemetry=False,
    )
    try:
        run = await team.arun("connect my accounts")
    finally:
        await tools.close()
    # Answered in code: the run never pauses
    assert run.status == RunStatus.completed
    runs = [run] + list(run.member_responses or [])
    calls = [t for each in runs for t in each.tools or [] if t.tool_name == "connect_accounts"]
    assert [str(t.result) for t in calls] == [f"replies: drive={action}, github={action}"]
    # Both links of the round came to the handler, with the run that made the call
    expected = run.run_id if where == "team" else run.member_responses[0].run_id
    assert asked == [expected, expected]


def test_agentos_never_sends_a_teams_resume_record_and_continue_still_works(server_command, tmp_path):
    from fastapi.testclient import TestClient

    from agno.os import AgentOS

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    team, tools = _team_worker(server_command, db, "member", "plan_trip", {"city": "Rome"})
    app = AgentOS(teams=[team], telemetry=False).get_app()
    with TestClient(app) as client:
        created = client.post("/teams/trip-team/runs", data={"message": "plan", "session_id": "s1", "stream": "false"})
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["status"] == "PAUSED"
        assert "resume_state" not in created.text
        # What a UI needs stays: the form, the marker, and the member that asked
        [asked] = [r for r in body["requirements"] if r["tool_execution"].get("pause_source") == "mcp_elicitation"]
        assert asked["member_agent_id"] == "trip-agent"
        assert [f["name"] for f in asked["tool_execution"]["user_input_schema"]] == ["city"]

        run_id = body["run_id"]
        for path in (
            f"/teams/trip-team/runs/{run_id}?session_id=s1",
            "/teams/trip-team/runs?session_id=s1",
            "/sessions/s1/runs?type=team",
        ):
            response = client.get(path)
            assert response.status_code == 200, (path, response.text)
            assert "resume_state" not in response.text, path

        # Storage keeps the record, so any worker can resume the call
        stored = team.get_run_output(run_id, session_id="s1")
        assert stored.requirements[0].tool_execution.resume_state is not None

        # A client continues with what it was sent, which never held the record
        for schema in (asked.get("user_input_schema"), asked["tool_execution"]["user_input_schema"]):
            for field in schema or []:
                field["value"] = "Paris"
        continued = client.post(
            f"/teams/trip-team/runs/{run_id}/continue",
            data={"requirements": json.dumps(body["requirements"]), "session_id": "s1", "stream": "false"},
        )
        assert continued.status_code == 200, continued.text
        assert continued.json()["status"] == "PAUSED"
        assert "resume_state" not in continued.text
        [stay] = [r for r in continued.json()["requirements"] if not r["tool_execution"].get("answered")]
        assert [f["name"] for f in stay["tool_execution"]["user_input_schema"]] == ["nights"]
