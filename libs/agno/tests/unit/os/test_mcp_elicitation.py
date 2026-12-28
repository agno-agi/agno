"""The AgentOS MCP server asks the client's user to resolve a paused agent, team or workflow run (MCP elicitation)."""

import asyncio
import base64
import json
from types import SimpleNamespace
from typing import Any, AsyncIterator, Iterator, List, Optional, Tuple

import pytest

pytest.importorskip("fastmcp")

from fastmcp import Client  # noqa: E402
from fastmcp.client.elicitation import ElicitResult  # noqa: E402

import agno.os.mcp as mcp_mod  # noqa: E402
from agno.agent import Agent  # noqa: E402
from agno.db.base import ComponentType  # noqa: E402
from agno.db.in_memory import InMemoryDb  # noqa: E402
from agno.metrics import MessageMetrics  # noqa: E402
from agno.models.base import Model  # noqa: E402
from agno.models.response import ModelResponse, ToolExecution  # noqa: E402
from agno.os import (
    AgentOS,  # noqa: E402
    mcp_elicitation,  # noqa: E402
)
from agno.os.config import MCPConfig  # noqa: E402
from agno.os.mcp import build_mcp_server  # noqa: E402
from agno.run.requirement import RunRequirement  # noqa: E402
from agno.tools.decorator import tool  # noqa: E402
from agno.tools.function import UserInputField  # noqa: E402

DELETED: List[str] = []
ORDERED: List[str] = []


@tool(requires_confirmation=True)
def delete_file(path: str) -> str:
    """Delete a file.

    Args:
        path (str): The file to delete.
    """
    DELETED.append(path)
    return f"deleted {path}"


@tool(requires_user_input=True, user_input_fields=["quantity"])
def place_order(item: str, quantity: Optional[int] = None) -> str:
    """Place an order.

    Args:
        item (str): What to order.
        quantity (int): How many, supplied by the person.
    """
    ORDERED.append(f"{quantity} x {item}")
    return f"ordered {quantity} x {item}"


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


@pytest.fixture(autouse=True)
def _clear():
    DELETED.clear()
    ORDERED.clear()


def _agent(monkeypatch, script, tools) -> Agent:
    """A stored agent, resolved as the same instance so the scripted model keeps its place."""
    agent = Agent(
        id="demo-agent", name="Demo Agent", model=ScriptedModel(script), tools=tools, db=InMemoryDb(), telemetry=False
    )

    async def resolve(os, kind, component_id, **kwargs):
        return agent

    monkeypatch.setattr(mcp_mod, "_resolve_run_component", resolve)
    return agent


def _delete_agent(monkeypatch) -> Agent:
    return _agent(monkeypatch, [("tool", "delete_file", {"path": "a.txt"}), ("text", None)], [delete_file])


def _order_agent(monkeypatch) -> Agent:
    return _agent(monkeypatch, [("tool", "place_order", {"item": "widget"}), ("text", None)], [place_order])


async def _run(os: AgentOS, handler=None, mode: str = "legacy"):
    async with Client(build_mcp_server(os), mode=mode, elicitation_handler=handler) as client:
        return await client.call_tool("run_agent", {"agent_id": "demo-agent", "message": "go"}, raise_on_error=False)


def _status(result) -> str:
    return (result.structured_content or {}).get("status")


MODES = ["legacy", "auto"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_confirmation_accepted_runs_the_tool(monkeypatch, mode):
    agent = _delete_agent(monkeypatch)
    asked = []
    paths = []
    ask_now, input_required_result = mcp_elicitation.ask_now, mcp_elicitation.input_required_result

    async def spy_ask_now(*args):
        paths.append("open call")
        return await ask_now(*args)

    def spy_input_required_result(*args):
        paths.append("input required")
        return input_required_result(*args)

    monkeypatch.setattr(mcp_elicitation, "ask_now", spy_ask_now)
    monkeypatch.setattr(mcp_elicitation, "input_required_result", spy_input_required_result)

    async def handler(message, response_type, params, context):
        asked.append(message)
        return {"confirm": True}

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), handler, mode)

    assert asked == ['Allow delete_file to run with {"path": "a.txt"}?']
    # Legacy asks over the open call; 2026-07-28 returns InputRequiredResult and the retry continues the run
    assert paths == (["open call"] if mode == "legacy" else ["input required"])
    assert DELETED == ["a.txt"]
    assert _status(result) == "COMPLETED"
    assert result.content[0].text == "done: deleted a.txt"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("answer", [{"confirm": False, "note": "not that file"}, ElicitResult(action="decline")])
async def test_confirmation_refused_or_declined_rejects_the_call(monkeypatch, mode, answer):
    agent = _delete_agent(monkeypatch)

    async def handler(message, response_type, params, context):
        return answer

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), handler, mode)

    assert DELETED == []
    assert _status(result) == "COMPLETED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_cancelled_question_leaves_the_run_paused(monkeypatch, mode):
    agent = _delete_agent(monkeypatch)

    async def handler(message, response_type, params, context):
        return ElicitResult(action="cancel")

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), handler, mode)

    assert DELETED == []
    assert _status(result) == "PAUSED"
    assert "continue_run" in result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_user_input_is_asked_as_a_form(monkeypatch, mode):
    agent = _order_agent(monkeypatch)
    schemas = []

    async def handler(message, response_type, params, context):
        schemas.append(params.requested_schema)
        return {"quantity": 3}

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), handler, mode)

    assert schemas[0]["properties"]["quantity"]["type"] == "integer"
    assert schemas[0]["required"] == ["quantity"]
    assert ORDERED == ["3 x widget"]
    assert _status(result) == "COMPLETED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_a_declined_form_rejects_the_call_and_the_run_completes(monkeypatch, mode):
    agent = _order_agent(monkeypatch)
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return ElicitResult(action="decline")

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), handler, mode)

    # Declined as a confirmation is: the tool does not run, the model is told, and the run goes on
    assert len(asked) == 1
    assert ORDERED == []
    assert _status(result) == "COMPLETED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_client_without_elicitation_gets_the_paused_result(monkeypatch, mode):
    agent = _delete_agent(monkeypatch)

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), None, mode)

    assert DELETED == []
    assert _status(result) == "PAUSED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_elicit_on_pause_off_returns_the_paused_result(monkeypatch, mode):
    agent = _delete_agent(monkeypatch)
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return {"confirm": True}

    os = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, elicit_on_pause=False), telemetry=False)
    result = await _run(os, handler, mode)

    assert asked == []
    assert DELETED == []
    assert _status(result) == "PAUSED"


@pytest.mark.asyncio
async def test_elicit_on_pause_off_refuses_an_answer_too(monkeypatch, tmp_path):
    os, paused, state, ctx = await _stored_paused_run(monkeypatch, tmp_path)
    os.mcp_config = MCPConfig(default_tools=True, elicit_on_pause=False)

    from fastmcp.exceptions import ToolError

    # A server that does not ask about paused runs takes no answers to them either
    with pytest.raises(ToolError, match="does not ask about paused runs"):
        await mcp_mod._answer_paused_run(ctx, os, ComponentType.AGENT, "demo-agent", state, "trimmed")
    stored = await os.agents[0].aget_run_output(run_id=paused.run_id, session_id="s1")
    assert stored.status.value == "PAUSED"
    assert DELETED == []


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_agent_without_storage_gets_the_paused_result(monkeypatch, mode):
    agent = _delete_agent(monkeypatch)
    agent.db = None
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return {"confirm": True}

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), handler, mode)

    # The run cannot be read back to continue it, so the user is not asked
    assert asked == []
    assert not result.is_error
    assert _status(result) == "PAUSED"


@pytest.mark.asyncio
async def test_repeated_answer_does_not_continue_the_run_twice(monkeypatch):
    agent = _delete_agent(monkeypatch)

    async def handler(message, response_type, params, context):
        return {"confirm": True}

    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    result = await _run(os, handler, "auto")
    assert DELETED == ["a.txt"]
    run_id = result.structured_content["run_id"]
    session_id = result.structured_content["session_id"]

    # The same answer arrives again, as a client retrying its last request would send it
    state = _answered(run_id, session_id, "any")
    retry_ctx = SimpleNamespace()
    again = await mcp_mod._answer_paused_run(retry_ctx, os, ComponentType.AGENT, "demo-agent", state, "trimmed")

    assert DELETED == ["a.txt"]
    assert again.structured_content["status"] == "COMPLETED"


def _answered(run_id: str, session_id: str, requirement_id: str, confirm: bool = True) -> Any:
    """The answer a 2026-07-28 client sends back, read the way the run tools read it."""
    run = SimpleNamespace(run_id=run_id, session_id=session_id)
    key = mcp_elicitation.answer_key(run, ComponentType.AGENT, "demo-agent", 0, requirement_id)
    answer = ElicitResult(action="accept", content={"confirm": confirm})
    return mcp_elicitation.read_answers(SimpleNamespace(input_responses={key: answer}))


class SlowAnswerModel(ScriptedModel):
    """Answers slowly after the tool runs, so a continued run is still going when its call ends."""

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        if self._turn > 0:
            await asyncio.sleep(1.0)
        return self._next(kwargs.get("messages"))


@pytest.mark.asyncio
async def test_retry_after_a_disconnect_does_not_run_the_tool_again(monkeypatch):
    agent = _delete_agent(monkeypatch)
    agent.model = SlowAnswerModel([("tool", "delete_file", {"path": "a.txt"}), ("text", None)])
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    paused = await agent.arun("go", session_id="s1")
    requirement = paused.active_requirements[0]
    state = _answered(paused.run_id, "s1", requirement.id)
    ctx = SimpleNamespace()

    # The client disconnects while the continued run is still going
    first = asyncio.ensure_future(
        mcp_mod._answer_paused_run(ctx, os, ComponentType.AGENT, "demo-agent", state, "trimmed")
    )
    await asyncio.sleep(0.3)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first

    # Its retry reaches the same worker before the run finishes
    retry = await mcp_mod._answer_paused_run(ctx, os, ComponentType.AGENT, "demo-agent", state, "trimmed")

    assert DELETED == ["a.txt"]
    assert retry.structured_content["status"] == "COMPLETED"


async def _stored_paused_run(monkeypatch, tmp_path):
    """A paused run stored in SQLite, with a slow model so concurrent continuations overlap."""
    from agno.db.sqlite import SqliteDb

    agent = _delete_agent(monkeypatch)
    agent.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent.model = SlowAnswerModel([("tool", "delete_file", {"path": "a.txt"}), ("text", None)])
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    paused = await agent.arun("go", session_id="s1")
    requirement = paused.active_requirements[0]
    state = _answered(paused.run_id, "s1", requirement.id)
    ctx = SimpleNamespace()
    return os, paused, state, ctx


async def _concurrent_answers(monkeypatch, tmp_path):
    os, _, state, ctx = await _stored_paused_run(monkeypatch, tmp_path)
    return await asyncio.gather(
        mcp_mod._answer_paused_run(ctx, os, ComponentType.AGENT, "demo-agent", state, "trimmed"),
        mcp_mod._answer_paused_run(ctx, os, ComponentType.AGENT, "demo-agent", state, "trimmed"),
    )


@pytest.mark.asyncio
async def test_concurrent_answers_on_one_worker_continue_the_run_once(monkeypatch, tmp_path):
    results = await _concurrent_answers(monkeypatch, tmp_path)

    assert DELETED == ["a.txt"]
    # One answer continued the run; the other waited for it and reports the stored run
    assert [result.structured_content["status"] for result in results] == ["COMPLETED", "COMPLETED"]


@pytest.mark.asyncio
async def test_manual_continue_and_an_answer_continue_the_run_once(monkeypatch, tmp_path):
    os, paused, state, ctx = await _stored_paused_run(monkeypatch, tmp_path)
    requirements = [{**paused.active_requirements[0].to_dict(), "confirmation": True}]

    async def manual_continue():
        async with Client(build_mcp_server(os)) as client:
            arguments = {"run_id": paused.run_id, "session_id": "s1", "agent_id": "demo-agent"}
            return await client.call_tool(
                "continue_run", {**arguments, "requirements": requirements}, raise_on_error=False
            )

    await asyncio.gather(
        mcp_mod._answer_paused_run(ctx, os, ComponentType.AGENT, "demo-agent", state, "trimmed"), manual_continue()
    )

    assert DELETED == ["a.txt"]


@pytest.mark.asyncio
async def test_continue_run_interrupted_before_continuing_leaves_the_run_paused(monkeypatch, tmp_path):
    os, paused, _, _ = await _stored_paused_run(monkeypatch, tmp_path)
    requirements = [{**paused.active_requirements[0].to_dict(), "confirmation": True}]

    # The call is interrupted while it reports progress, before the continuation starts
    async def interrupted(*args, **kwargs):
        raise RuntimeError("call interrupted")

    monkeypatch.setattr(mcp_mod, "_report_progress", interrupted)
    async with Client(build_mcp_server(os)) as client:
        arguments = {"run_id": paused.run_id, "session_id": "s1", "agent_id": "demo-agent"}
        await client.call_tool("continue_run", {**arguments, "requirements": requirements}, raise_on_error=False)

    stored = await os.agents[0].aget_run_output(run_id=paused.run_id, session_id="s1")
    assert stored.status.value == "PAUSED"
    assert DELETED == []


@pytest.mark.asyncio
async def test_legacy_answer_after_a_manual_continue_does_not_run_the_tool_again(monkeypatch, tmp_path):
    from agno.db.sqlite import SqliteDb
    from agno.os.services import runs as run_service

    agent = _delete_agent(monkeypatch)
    agent.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    continuations = []
    continue_paused_run = run_service.continue_paused_run

    async def counted(*args, **kwargs):
        # Counts continuations that went ahead: the claim refuses the others inside the service
        run = await continue_paused_run(*args, **kwargs)
        continuations.append(kwargs["run_id"])
        return run

    monkeypatch.setattr(run_service, "continue_paused_run", counted)

    async def handler(message, response_type, params, context):
        # While the user is being asked, someone continues the same run with continue_run
        session = await agent.aget_session(session_id="s1")
        run = session.runs[-1]
        requirements = [{**run.active_requirements[0].to_dict(), "confirmation": True}]
        async with Client(build_mcp_server(os)) as other:
            arguments = {"run_id": run.run_id, "session_id": "s1", "agent_id": "demo-agent"}
            await other.call_tool("continue_run", {**arguments, "requirements": requirements})
        return {"confirm": True}

    async with Client(build_mcp_server(os), mode="legacy", elicitation_handler=handler) as client:
        result = await client.call_tool(
            "run_agent", {"agent_id": "demo-agent", "message": "go", "session_id": "s1"}, raise_on_error=False
        )

    # The manual continue_run continued the run; the late answer found it claimed and did not continue it again
    assert len(continuations) == 1
    assert DELETED == ["a.txt"]
    assert not result.is_error


@pytest.mark.asyncio
async def test_late_legacy_answer_does_not_consume_a_newer_pause(monkeypatch, tmp_path):
    from agno.db.sqlite import SqliteDb

    script = [("tool", "delete_file", {"path": "a.txt"}), ("tool", "delete_file", {"path": "b.txt"}), ("text", None)]
    agent = _agent(monkeypatch, script, [delete_file])
    agent.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        if len(asked) == 1:
            # While the user is asked about a.txt, continue_run approves it and the run pauses on b.txt
            session = await agent.aget_session(session_id="s1")
            run = session.runs[-1]
            requirements = [{**run.active_requirements[0].to_dict(), "confirmation": True}]
            async with Client(build_mcp_server(os)) as other:
                arguments = {"run_id": run.run_id, "session_id": "s1", "agent_id": "demo-agent"}
                await other.call_tool("continue_run", {**arguments, "requirements": requirements})
        return {"confirm": True}

    async with Client(build_mcp_server(os), mode="legacy", elicitation_handler=handler) as client:
        result = await client.call_tool(
            "run_agent", {"agent_id": "demo-agent", "message": "go", "session_id": "s1"}, raise_on_error=False
        )

    # The late answer for a.txt left the pause on b.txt alone, so the user was asked about b.txt
    assert asked == [
        'Allow delete_file to run with {"path": "a.txt"}?',
        'Allow delete_file to run with {"path": "b.txt"}?',
    ]
    assert DELETED == ["a.txt", "b.txt"]
    assert result.structured_content["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_a_legacy_answer_to_a_pause_the_run_has_left_is_not_applied(monkeypatch, tmp_path):
    from agno.db.sqlite import SqliteDb

    script = [("tool", "delete_file", {"path": "a.txt"}), ("tool", "delete_file", {"path": "b.txt"}), ("text", None)]
    agent = _agent(monkeypatch, script, [delete_file])
    agent.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        if len(asked) == 1:
            # While the user is asked about a.txt, continue_run approves it and the run pauses on b.txt
            session = await agent.aget_session(session_id="s1")
            run = session.runs[-1]
            requirements = [{**run.active_requirements[0].to_dict(), "confirmation": True}]
            async with Client(build_mcp_server(os)) as other:
                arguments = {"run_id": run.run_id, "session_id": "s1", "agent_id": "demo-agent"}
                await other.call_tool("continue_run", {**arguments, "requirements": requirements})
        return {"confirm": True}

    async with Client(build_mcp_server(os), mode="legacy", elicitation_handler=handler) as client:
        result = await client.call_tool(
            "run_agent", {"agent_id": "demo-agent", "message": "go", "session_id": "s1"}, raise_on_error=False
        )

    # The late answer about a.txt is not applied to the b.txt pause: the user is asked about b.txt
    assert asked == [
        'Allow delete_file to run with {"path": "a.txt"}?',
        'Allow delete_file to run with {"path": "b.txt"}?',
    ]
    assert DELETED == ["a.txt", "b.txt"]
    assert result.structured_content["status"] == "COMPLETED"


def test_admin_approval_pause_is_not_asked():
    requirement = RunRequirement(
        tool_execution=ToolExecution(
            tool_name="delete_file", tool_args={"path": "a.txt"}, requires_confirmation=True, approval_type="required"
        )
    )

    assert mcp_elicitation.question(requirement) is None


def test_external_execution_is_not_asked():
    requirement = RunRequirement(
        tool_execution=ToolExecution(tool_name="run_locally", tool_args={}, external_execution_required=True)
    )

    assert mcp_elicitation.question(requirement) is None


def _key_from(reference: dict) -> str:
    """A question key around a hand-built run reference, as a client could forge one."""
    encoded = base64.urlsafe_b64encode(json.dumps(reference).encode()).decode().rstrip("=")
    return f"agno:{encoded}:req-1"


def test_question_keys_name_the_run_and_nothing_else_is_read():
    run = SimpleNamespace(run_id="r1", session_id="s1")
    key = mcp_elicitation.answer_key(run, ComponentType.AGENT, "demo-agent", 2, "req-1")
    answer = ElicitResult(action="accept", content={"confirm": True})

    read = mcp_elicitation.read_answers(SimpleNamespace(input_responses={key: answer}))
    assert read == {
        "component_type": ComponentType.AGENT,
        "component_id": "demo-agent",
        "run_id": "r1",
        "session_id": "s1",
        "round": 2,
        "answers": {"req-1": answer},
    }
    # An agent's key reads as it did before teams were asked, so a reply in flight still lands
    reference = json.loads(base64.urlsafe_b64decode(key[len("agno:") :].rsplit(":", 1)[0] + "=="))
    assert reference == {"v": 1, "agent": "demo-agent", "run": "r1", "session": "s1", "round": 2}

    # A team's key names the team
    team_key = mcp_elicitation.answer_key(run, ComponentType.TEAM, "demo-team", 0, "req-1")
    team_read = mcp_elicitation.read_answers(SimpleNamespace(input_responses={team_key: answer}))
    assert (team_read["component_type"], team_read["component_id"]) == (ComponentType.TEAM, "demo-team")

    # No reply at all: a fresh run
    assert mcp_elicitation.read_answers(SimpleNamespace(input_responses=None)) is None
    assert mcp_elicitation.read_answers(SimpleNamespace()) is None

    # Answers that do not name one paused run are an error, never a fresh run
    other = mcp_elicitation.answer_key(
        SimpleNamespace(run_id="r2", session_id="s1"), ComponentType.AGENT, "demo-agent", 0, "req-2"
    )
    for responses in (
        {},  # an explicit reply with no answers
        {"req-1": answer},  # not an AgentOS question
        {"agno:not-base64!:req-1": answer},
        {"agno:W10:req-1": answer},  # JSON, but not a run reference
        {key.rsplit(":", 1)[0] + ":": answer},  # no requirement id
        {key: answer, other: answer},  # two runs in one answer
        {_key_from({"v": 1, "agent": "a", "team": "t", "run": "r1", "session": "s1"}): answer},  # two owners
        {_key_from({"v": 1, "run": "r1", "session": "s1"}): answer},  # no owner
    ):
        with pytest.raises(mcp_elicitation.InvalidAnswer):
            mcp_elicitation.read_answers(SimpleNamespace(input_responses=responses))


# ---------------------------------------------------------------------------
# Answers on another worker, with nothing shared but the database
# ---------------------------------------------------------------------------


def _stored_worker(db: Any, script: Optional[list] = None, **os_kwargs: Any) -> AgentOS:
    """One worker: its own agent instance, the shared database."""
    agent = Agent(
        id="demo-agent",
        model=ScriptedModel(script or [("tool", "delete_file", {"path": "a.txt"}), ("text", None)]),
        tools=[delete_file],
        db=db,
        telemetry=False,
    )
    return AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True), telemetry=False, **os_kwargs)


def _confirm(result: Any, confirm: bool = True) -> dict:
    from mcp_types import ElicitResult as Answer

    return {key: Answer(action="accept", content={"confirm": confirm}) for key in result.input_requests}


@pytest.mark.asyncio
async def test_an_answer_continues_the_run_on_another_worker_with_no_keys(tmp_path):
    from agno.db.sqlite import SqliteDb

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    arguments = {"agent_id": "demo-agent", "message": "go"}
    async with Client(build_mcp_server(_stored_worker(db)), mode="auto", elicitation_handler=lambda *a: None) as a:
        # Worker B's model picks up where the run is: after the tool, it answers
        worker_b = _stored_worker(db, script=[("text", None)])
        async with Client(build_mcp_server(worker_b), mode="auto", elicitation_handler=lambda *a: None) as b:
            asked = await a.session.call_tool("run_agent", arguments, allow_input_required=True)
            assert asked.request_state is None

            # The answer reaches worker B, whose server never saw the question
            done = await b.session.call_tool(
                "run_agent", arguments, allow_input_required=True, input_responses=_confirm(asked)
            )
    assert DELETED == ["a.txt"]
    assert done.structured_content["status"] == "COMPLETED"


_JWT_SECRET = "test-jwt-secret-of-at-least-32-bytes"


def _token(sub: str) -> str:
    import time

    import jwt

    claims = {"sub": sub, "scopes": ["agents:run", "agents:read"], "exp": int(time.time()) + 3600}
    return jwt.encode(claims, _JWT_SECRET, algorithm="HS256")


@pytest.mark.asyncio
async def test_a_key_edited_to_name_another_users_run_is_refused(tmp_path):
    import httpx
    from fastmcp.client.transports import StreamableHttpTransport

    from agno.db.sqlite import SqliteDb
    from agno.os.authz import Authorization

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent_os = _stored_worker(
        db, authorization=Authorization(verification_keys=[_JWT_SECRET], algorithm="HS256"), user_isolation=True
    )
    app = agent_os.get_app()

    def http_client(headers: Any = None, timeout: Any = None, auth: Any = None, **kwargs: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
            headers=headers,
            timeout=timeout,
            auth=auth,
        )

    def client_for(user: str) -> Client:
        transport = StreamableHttpTransport(
            "http://localhost/mcp",
            headers={"Authorization": f"Bearer {_token(user)}"},
            httpx_client_factory=http_client,
        )
        return Client(transport, mode="auto", elicitation_handler=lambda *a: None)

    arguments = {"agent_id": "demo-agent", "message": "go"}
    async with app.router.lifespan_context(app):
        async with client_for("alice") as alice:
            asked = await alice.session.call_tool("run_agent", arguments, allow_input_required=True)
        # Bob sends alice's question keys back as his own answer
        async with client_for("bob") as bob:
            refused = await bob.session.call_tool(
                "run_agent", arguments, allow_input_required=True, input_responses=_confirm(asked)
            )
        assert refused.is_error
        assert DELETED == []

        # Alice's answer still continues her run
        async with client_for("alice") as alice:
            done = await alice.session.call_tool(
                "run_agent", arguments, allow_input_required=True, input_responses=_confirm(asked)
            )
    assert not done.is_error
    assert DELETED == ["a.txt"]


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", ["malformed", "another agent", "empty"])
async def test_a_reply_that_cannot_be_read_starts_no_new_run(tmp_path, reply):
    from mcp_types import ElicitResult as Answer

    from agno.db.sqlite import SqliteDb

    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    worker = _stored_worker(db)
    other = Agent(id="other-agent", model=ScriptedModel([("text", None)]), db=db, telemetry=False)
    worker.agents.append(other)
    arguments = {"agent_id": "demo-agent", "message": "go"}
    async with Client(build_mcp_server(worker), mode="auto", elicitation_handler=lambda *a: None) as client:
        asked = await client.session.call_tool("run_agent", arguments, allow_input_required=True)
        if reply == "malformed":
            responses = {"not-our-key": Answer(action="accept", content={"confirm": True})}
        elif reply == "empty":
            responses = {}
        else:
            # A valid answer to demo-agent's question, sent to another agent
            responses = _confirm(asked)
            arguments = {"agent_id": "other-agent", "message": "go"}
        refused = await client.session.call_tool(
            "run_agent", arguments, allow_input_required=True, input_responses=responses
        )
    assert refused.is_error
    # Only the run that asked exists: the reply started nothing
    import sqlite3

    with sqlite3.connect(str(tmp_path / "runs.db")) as connection:
        [(runs,)] = connection.execute("select count(*) from agno_runs").fetchall()
    assert runs == 1
    assert DELETED == []


@pytest.mark.asyncio
@pytest.mark.parametrize("storage", ["sqlite", "in_memory"])
async def test_a_replayed_answer_cannot_consume_a_newer_pause(tmp_path, storage):
    from agno.db.sqlite import SqliteDb
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus

    db = SqliteDb(db_file=str(tmp_path / "runs.db")) if storage == "sqlite" else InMemoryDb()
    script = [("tool", "delete_file", {"path": "a.txt"}), ("tool", "delete_file", {"path": "b.txt"}), ("text", None)]
    agent = Agent(id="demo-agent", model=ScriptedModel(script), tools=[delete_file], db=db, telemetry=False)
    paused = await agent.arun("go", session_id="s1")
    [first] = paused.active_requirements
    first.confirm()
    first_answer = [first.to_dict()]

    # The first answer approves tool A; the run then pauses on tool B
    run = await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=first_answer)
    assert run.status == RunStatus.paused
    [second] = run.active_requirements
    assert second.id != first.id

    # The first answer, sent again: it names A's pause, so it cannot resolve B's
    with pytest.raises(run_service.RunAlreadyContinued):
        await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=first_answer)

    stored = await agent.aget_run_output(run_id=paused.run_id, session_id="s1")
    assert stored.status == RunStatus.paused
    assert [req.id for req in stored.active_requirements] == [second.id]
    assert DELETED == ["a.txt"]


@pytest.mark.asyncio
async def test_continue_without_a_user_id_continues_a_run_that_has_one(tmp_path):
    from agno.db.sqlite import SqliteDb
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus

    agent = Agent(
        id="demo-agent",
        model=ScriptedModel([("tool", "delete_file", {"path": "a.txt"}), ("text", None)]),
        tools=[delete_file],
        db=SqliteDb(db_file=str(tmp_path / "runs.db")),
        telemetry=False,
    )
    paused = await agent.arun("go", session_id="s1", user_id="alice")
    [requirement] = paused.active_requirements
    requirement.confirm()
    # No user_id, as a caller copying only the PAUSED result's ids sends
    run = await run_service.continue_paused_run(
        agent, run_id=paused.run_id, session_id="s1", requirements=[requirement.to_dict()]
    )
    assert run.status == RunStatus.completed
    assert DELETED == ["a.txt"]


def _confirmed_agent(tmp_path: Any, script: Any = None) -> Agent:
    from agno.db.sqlite import SqliteDb

    return Agent(
        id="demo-agent",
        model=ScriptedModel(script or [("tool", "delete_file", {"path": "a.txt"}), ("text", None)]),
        tools=[delete_file],
        db=SqliteDb(db_file=str(tmp_path / "runs.db")),
        telemetry=False,
    )


async def _confirmed_pause(agent: Agent, user_id: Any = None) -> Any:
    paused = await agent.arun("go", session_id="s1", user_id=user_id)
    [requirement] = paused.active_requirements
    requirement.confirm()
    return paused, [requirement.to_dict()]


@pytest.mark.asyncio
class DiesAfterTheToolModel(ScriptedModel):
    """A scripted model whose worker dies at the model call after a tool ran, while ``dies`` is set."""

    def __init__(self, script: List[Tuple[str, Any]]):
        super().__init__(script)
        self.dies = False
        self.died = asyncio.Event()

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        if self.dies and any(getattr(m, "role", None) == "tool" for m in kwargs.get("messages") or []):
            self.died.set()
            await asyncio.Event().wait()
        return await super().ainvoke(*args, **kwargs)


@pytest.mark.asyncio
async def test_a_checkpointed_continuation_whose_worker_died_resumes_from_its_save(tmp_path, monkeypatch):
    from agno.db.sqlite import SqliteDb
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus

    model = DiesAfterTheToolModel([("tool", "delete_file", {"path": "a.txt"}), ("text", None)])
    agent = Agent(
        id="demo-agent",
        model=model,
        tools=[delete_file],
        db=SqliteDb(db_file=str(tmp_path / "runs.db")),
        checkpoint="tool-batch",
        telemetry=False,
    )
    paused, answer = await _confirmed_pause(agent)

    # The worker dies after the tool ran and its batch was saved
    model.dies = True
    dying = asyncio.ensure_future(
        run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    )
    await asyncio.wait_for(model.died.wait(), 5)
    # A killed process writes nothing more: the run's own cancellation handling does not get to save
    for write in ("upsert_run", "upsert_session", "upsert_sessions"):
        if hasattr(agent.db, write):
            monkeypatch.setattr(agent.db, write, lambda *args, **kwargs: None)
    dying.cancel()
    with pytest.raises(asyncio.CancelledError):
        await dying
    model.dies = False
    monkeypatch.undo()
    stored = await agent.aget_run_output(run_id=paused.run_id, session_id="s1")
    assert stored.status == RunStatus.running
    assert [t.result for t in stored.tools] == ["deleted a.txt"]

    # Another continue resumes it from its save, as on main: nothing holds it, and the tool does not run again
    run = await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    assert run.status == RunStatus.completed
    assert DELETED == ["a.txt"]


WIPED: List[str] = []


@tool(requires_confirmation=True)
def wipe_disk(disk: str) -> str:
    """Wipe a disk.

    Args:
        disk (str): The disk to wipe.
    """
    WIPED.append(disk)
    return f"wiped {disk}"


class TwoCallsModel(ScriptedModel):
    """Calls delete_file and wipe_disk in one turn, so one pause waits on both."""

    def _next(self, messages: Any = None) -> ModelResponse:
        self._turn += 1
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        if self._turn == 1:
            response.tool_calls = [
                {
                    "id": "call-a",
                    "type": "function",
                    "function": {"name": "delete_file", "arguments": '{"path": "a.txt"}'},
                },
                {"id": "call-b", "type": "function", "function": {"name": "wipe_disk", "arguments": '{"disk": "d1"}'}},
            ]
        else:
            response.content = "done"
        return response


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_a_pause_answered_in_part_is_returned_as_stored(monkeypatch, tmp_path, mode):
    from agno.db.sqlite import SqliteDb
    from agno.os.services import runs as run_service

    WIPED.clear()
    agent = _agent(monkeypatch, [("text", None)], [delete_file, wipe_disk])
    agent.model = TwoCallsModel([("text", None)])
    agent.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)

    async def handler(message, response_type, params, context):
        # The user allows delete_file and cancels wipe_disk
        if "delete_file" in message:
            return {"confirm": True}
        return ElicitResult(action="cancel")

    result = await _run(os, handler, mode)

    # The run is returned as stored: both questions still open, nothing run
    assert _status(result) == "PAUSED"
    listed = [req["tool_execution"]["tool_name"] for req in result.structured_content["requirements"]]
    assert sorted(listed) == ["delete_file", "wipe_disk"]
    run_id, session_id = result.structured_content["run_id"], result.structured_content["session_id"]
    stored = await agent.aget_run_output(run_id=run_id, session_id=session_id)
    assert sorted(req.tool_execution.tool_name for req in stored.active_requirements) == ["delete_file", "wipe_disk"]
    assert DELETED == [] and WIPED == []

    # Following the PAUSED result: both requirements resolved together, each tool runs once
    requirements = []
    for requirement in stored.active_requirements:
        requirement.confirm()
        requirements.append(requirement.to_dict())
    run = await run_service.continue_paused_run(agent, run_id=run_id, session_id=session_id, requirements=requirements)
    assert run.status.value == "COMPLETED"
    assert DELETED == ["a.txt"] and WIPED == ["d1"]


@pytest.mark.asyncio
async def test_an_optional_number_is_asked_as_a_number_on_legacy_with_stored_runs(monkeypatch, tmp_path):
    from agno.db.sqlite import SqliteDb

    # Legacy asks from the run read back from storage; place_order's quantity is Optional[int]
    agent = _order_agent(monkeypatch)
    agent.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(params.requested_schema["properties"]["quantity"]["type"])
        return {"quantity": 3}

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), handler, "legacy")
    assert asked == ["integer"]
    assert _status(result) == "COMPLETED"
    assert ORDERED == ["3 x widget"]


# ---------------------------------------------------------------------------
# Teams: the team's own tool, or a member's, asks through run_team
# ---------------------------------------------------------------------------

WHERE = ["team", "member"]


def _team(monkeypatch, where: str, call: Tuple[str, dict], tools: list) -> Any:
    """A stored team whose own tool, or whose member's tool, makes the call; resolved as the same instance."""
    from agno.team import Team

    on_member = where == "member"
    member = Agent(
        id="helper",
        name="Helper",
        model=ScriptedModel([("tool", *call), ("text", None)] if on_member else [("text", None)]),
        tools=tools if on_member else [],
        telemetry=False,
    )
    lead_call = ("delegate_task_to_member", {"member_id": "helper", "task": "go"}) if on_member else call
    team = Team(
        id="demo-team",
        name="Demo Team",
        members=[member],
        model=ScriptedModel([("tool", *lead_call), ("text", None)]),
        tools=[] if on_member else tools,
        db=InMemoryDb(),
        telemetry=False,
    )

    async def resolve(os, kind, component_id, **kwargs):
        return team

    monkeypatch.setattr(mcp_mod, "_resolve_run_component", resolve)
    return team


async def _run_team(os: AgentOS, handler=None, mode: str = "legacy"):
    async with Client(build_mcp_server(os), mode=mode, elicitation_handler=handler) as client:
        return await client.call_tool("run_team", {"team_id": "demo-team", "message": "go"}, raise_on_error=False)


def _asker(where: str) -> str:
    """How a question names who asks: a member's question names the member."""
    return "Helper: " if where == "member" else ""


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("where", WHERE)
async def test_a_teams_confirmation_is_asked_and_runs_the_tool(monkeypatch, mode, where):
    team = _team(monkeypatch, where, ("delete_file", {"path": "a.txt"}), [delete_file])
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return {"confirm": True}

    result = await _run_team(AgentOS(teams=[team], mcp_server=True, telemetry=False), handler, mode)

    assert asked == [f'{_asker(where)}Allow delete_file to run with {{"path": "a.txt"}}?']
    assert DELETED == ["a.txt"]
    assert _status(result) == "COMPLETED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("where", WHERE)
async def test_a_teams_declined_confirmation_rejects_the_call(monkeypatch, mode, where):
    team = _team(monkeypatch, where, ("delete_file", {"path": "a.txt"}), [delete_file])

    async def handler(message, response_type, params, context):
        return ElicitResult(action="decline")

    result = await _run_team(AgentOS(teams=[team], mcp_server=True, telemetry=False), handler, mode)

    assert DELETED == []
    assert _status(result) == "COMPLETED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("where", WHERE)
async def test_a_teams_user_input_is_asked_as_a_form(monkeypatch, mode, where):
    team = _team(monkeypatch, where, ("place_order", {"item": "widget"}), [place_order])
    asked = []

    async def handler(message, response_type, params, context):
        asked.append((message, params.requested_schema["required"]))
        return {"quantity": 3}

    result = await _run_team(AgentOS(teams=[team], mcp_server=True, telemetry=False), handler, mode)

    assert asked == [(f"{_asker(where)}place_order needs some input to continue.", ["quantity"])]
    assert ORDERED == ["3 x widget"]
    assert _status(result) == "COMPLETED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_a_team_client_without_elicitation_gets_the_paused_result(monkeypatch, mode):
    team = _team(monkeypatch, "member", ("delete_file", {"path": "a.txt"}), [delete_file])

    result = await _run_team(AgentOS(teams=[team], mcp_server=True, telemetry=False), None, mode)

    assert DELETED == []
    assert _status(result) == "PAUSED"


def test_a_reply_naming_another_component_is_refused():
    from fastmcp.exceptions import ToolError

    run = SimpleNamespace(run_id="r1", session_id="s1")
    answer = ElicitResult(action="accept", content={"confirm": True})
    agent_reply = SimpleNamespace(
        input_responses={mcp_elicitation.answer_key(run, ComponentType.AGENT, "demo-team", 0, "req-1"): answer}
    )
    team_reply = SimpleNamespace(
        input_responses={mcp_elicitation.answer_key(run, ComponentType.TEAM, "demo-team", 0, "req-1"): answer}
    )

    # An agent's reply never answers a team of the same id, nor a team's another team
    with pytest.raises(ToolError, match="another team's run"):
        mcp_mod._answers_for(agent_reply, ComponentType.TEAM, "demo-team")
    with pytest.raises(ToolError, match="another team's run"):
        mcp_mod._answers_for(team_reply, ComponentType.TEAM, "other-team")
    with pytest.raises(ToolError, match="another agent's run"):
        mcp_mod._answers_for(team_reply, ComponentType.AGENT, "demo-team")
    assert mcp_mod._answers_for(team_reply, ComponentType.TEAM, "demo-team")["run_id"] == "r1"


@pytest.mark.asyncio
@pytest.mark.parametrize("where", WHERE)
async def test_a_repeated_team_answer_does_not_continue_the_run_twice(monkeypatch, where):
    team = _team(monkeypatch, where, ("delete_file", {"path": "a.txt"}), [delete_file])

    async def handler(message, response_type, params, context):
        return {"confirm": True}

    os = AgentOS(teams=[team], mcp_server=True, telemetry=False)
    result = await _run_team(os, handler, "auto")
    assert DELETED == ["a.txt"]

    # The same answer arrives again, as a client retrying its last request would send it
    run = SimpleNamespace(
        run_id=result.structured_content["run_id"], session_id=result.structured_content["session_id"]
    )
    key = mcp_elicitation.answer_key(run, ComponentType.TEAM, "demo-team", 0, "any")
    state = mcp_elicitation.read_answers(
        SimpleNamespace(input_responses={key: ElicitResult(action="accept", content={"confirm": True})})
    )
    again = await mcp_mod._answer_paused_run(SimpleNamespace(), os, ComponentType.TEAM, "demo-team", state, "trimmed")

    assert DELETED == ["a.txt"]
    assert again.structured_content["status"] == "COMPLETED"


@pytest.mark.asyncio
@pytest.mark.parametrize("where", WHERE)
async def test_a_replayed_team_answer_cannot_resolve_a_newer_pause(where):
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus
    from agno.team import Team

    on_member = where == "member"
    calls = [("tool", "delete_file", {"path": "a.txt"}), ("tool", "delete_file", {"path": "b.txt"}), ("text", None)]
    member = Agent(
        id="helper",
        name="Helper",
        model=ScriptedModel(calls if on_member else [("text", None)]),
        tools=[delete_file] if on_member else [],
        telemetry=False,
    )
    delegate = ("tool", "delegate_task_to_member", {"member_id": "helper", "task": "go"})
    team = Team(
        id="demo-team",
        members=[member],
        model=ScriptedModel([delegate, ("text", None)] if on_member else calls),
        tools=[] if on_member else [delete_file],
        db=InMemoryDb(),
        telemetry=False,
    )
    run = await team.arun("go", session_id="s1")
    [first] = run.active_requirements
    first.confirm()
    run = await run_service.continue_paused_run(
        team, run_id=run.run_id, session_id="s1", requirements=[first.to_dict()]
    )
    assert DELETED == ["a.txt"] and run.status == RunStatus.paused

    # The first pause's answer, sent again while the second pause is open, resolves nothing
    with pytest.raises(run_service.RunAlreadyContinued):
        await run_service.continue_paused_run(team, run_id=run.run_id, session_id="s1", requirements=[first.to_dict()])
    assert DELETED == ["a.txt"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("where", WHERE)
async def test_a_teams_declined_form_rejects_the_call_and_the_run_completes(monkeypatch, mode, where):
    team = _team(monkeypatch, where, ("place_order", {"item": "widget"}), [place_order])
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return ElicitResult(action="decline")

    result = await _run_team(AgentOS(teams=[team], mcp_server=True, telemetry=False), handler, mode)

    # Declined as a confirmation is: the tool does not run, and the run goes on
    assert len(asked) == 1
    assert ORDERED == []
    assert _status(result) == "COMPLETED"


def test_a_form_that_already_holds_a_decision_is_still_declined():
    # The state a team left a declined form in before it rejected one: still a form, its tool already decided
    tool_execution = ToolExecution(
        tool_name="place_order",
        tool_args={"item": "widget"},
        requires_user_input=True,
        user_input_schema=[UserInputField(name="quantity", field_type=int)],
        confirmed=False,
    )
    requirement = RunRequirement(tool_execution=tool_execution)
    assert requirement.needs_user_input and not requirement.needs_confirmation

    assert mcp_elicitation.apply_answer(requirement, "decline", {"note": "not now"})

    # Recorded as a declined confirmation: the continue rejects the call, and nothing is asked again
    assert requirement.confirmation is False and requirement.is_resolved()
    assert tool_execution.requires_confirmation and not tool_execution.requires_user_input
    assert tool_execution.confirmed is False and tool_execution.confirmation_note == "not now"


# ---------------------------------------------------------------------------
# Workflows: a paused step, or an agent paused inside one, is asked about
# ---------------------------------------------------------------------------

RAN: List[str] = []


def _step_executor(name: str) -> Any:
    from agno.workflow.types import StepInput, StepOutput

    def run(step_input: StepInput) -> StepOutput:
        RAN.append(name)
        return StepOutput(content=f"{name} ran with {(step_input.additional_data or {}).get('user_input')}")

    run.__name__ = name
    return run


def _workflow_steps(kind: str) -> list:
    from agno.workflow import Router, Step
    from agno.workflow.types import HumanReview
    from agno.workflow.types import UserInputField as StepField

    if kind == "confirmation":
        review = HumanReview(requires_confirmation=True, confirmation_message="Deploy now?")
        return [Step(name="deploy", executor=_step_executor("deploy"), human_review=review)]
    if kind == "input":
        review = HumanReview(
            requires_user_input=True,
            user_input_message="How many?",
            user_input_schema=[StepField(name="quantity", field_type="int")],
        )
        return [Step(name="order", executor=_step_executor("order"), human_review=review)]
    if kind in ("route", "routes"):
        return [
            Router(
                name="pick",
                choices=[
                    Step(name="fast", executor=_step_executor("fast")),
                    Step(name="slow", executor=_step_executor("slow")),
                ],
                human_review=HumanReview(
                    requires_user_input=True,
                    user_input_message="Which route?",
                    allow_multiple_selections=kind == "routes",
                ),
            )
        ]
    if kind == "review":
        review = HumanReview(requires_output_review=True, output_review_message="Check the draft")
        return [Step(name="draft", executor=_step_executor("draft"), human_review=review)]
    helper = Agent(
        id="helper",
        name="Helper",
        model=ScriptedModel([("tool", "delete_file", {"path": "a.txt"}), ("text", None)]),
        tools=[delete_file],
        telemetry=False,
    )
    return [Step(name="clean", agent=helper)]


def _workflow(monkeypatch: Any, kind: str, steps: Optional[list] = None) -> Any:
    """A stored workflow that pauses as ``kind`` says; resolved as the same instance."""
    from agno.workflow import Workflow

    workflow = Workflow(
        id="demo-workflow",
        name="Demo Workflow",
        steps=steps or _workflow_steps(kind),
        db=InMemoryDb(),
        telemetry=False,
    )

    async def resolve(os, kind, component_id, **kwargs):
        return workflow

    monkeypatch.setattr(mcp_mod, "_resolve_run_component", resolve)
    return workflow


async def _run_workflow(os: AgentOS, handler=None, mode: str = "legacy"):
    async with Client(build_mcp_server(os), mode=mode, elicitation_handler=handler) as client:
        return await client.call_tool(
            "run_workflow", {"workflow_id": "demo-workflow", "message": "go"}, raise_on_error=False
        )


@pytest.fixture(autouse=True)
def _clear_ran():
    RAN.clear()


# What each pause asks, the answer the user gives, and what then runs
WORKFLOW_PAUSES = {
    "confirmation": ("Deploy now?", {"confirm": True}, ["deploy"]),
    "input": ("How many?", {"quantity": 3}, ["order"]),
    "route": ("Which route?", {"route": "slow"}, ["slow"]),
    "review": ("Check the draft\n\ndraft ran with None", {"confirm": True}, ["draft"]),
    "executor": ('clean: Allow delete_file to run with {"path": "a.txt"}?', {"confirm": True}, []),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", list(WORKFLOW_PAUSES))
async def test_a_workflows_pause_is_asked_and_the_run_completes(monkeypatch, mode, kind):
    workflow = _workflow(monkeypatch, kind)
    question, answer, ran = WORKFLOW_PAUSES[kind]
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return answer

    result = await _run_workflow(AgentOS(workflows=[workflow], mcp_server=True, telemetry=False), handler, mode)

    assert asked == [question]
    assert RAN == ran
    assert DELETED == (["a.txt"] if kind == "executor" else [])
    assert _status(result) == "COMPLETED"


def test_a_steps_form_asks_for_its_fields():
    from agno.workflow.types import StepRequirement
    from agno.workflow.types import UserInputField as StepField

    step = StepRequirement(
        step_id="s",
        step_name="order",
        requires_user_input=True,
        user_input_schema=[
            StepField(name="size", field_type="str", allowed_values=["S", "M"]),
            StepField(name="note", field_type="str", required=False),
        ],
    )

    message, schema = mcp_elicitation._step_question(step, "input", "order")

    assert message == "The step order needs some input to continue."
    assert schema["properties"]["size"]["enum"] == ["S", "M"]
    assert schema["required"] == ["size"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["confirmation", "review"])
@pytest.mark.parametrize("answer", [{"confirm": False, "note": "not now"}, ElicitResult(action="decline")])
async def test_a_refused_step_is_rejected(monkeypatch, mode, kind, answer):
    workflow = _workflow(monkeypatch, kind)

    async def handler(message, response_type, params, context):
        return answer

    result = await _run_workflow(AgentOS(workflows=[workflow], mcp_server=True, telemetry=False), handler, mode)

    # The step's on_reject decides what follows: the rejected step does not run, and the run is not asked again
    assert RAN == (["draft"] if kind == "review" else [])
    assert _status(result) != "PAUSED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["input", "route"])
async def test_a_declined_form_leaves_the_workflow_paused(monkeypatch, mode, kind):
    workflow = _workflow(monkeypatch, kind)

    async def handler(message, response_type, params, context):
        return ElicitResult(action="decline")

    result = await _run_workflow(AgentOS(workflows=[workflow], mcp_server=True, telemetry=False), handler, mode)

    assert RAN == []
    assert _status(result) == "PAUSED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_a_router_that_takes_several_routes_is_not_asked(monkeypatch, mode):
    workflow = _workflow(monkeypatch, "routes")
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return {"route": "slow"}

    result = await _run_workflow(AgentOS(workflows=[workflow], mcp_server=True, telemetry=False), handler, mode)

    assert asked == []
    assert _status(result) == "PAUSED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_a_workflow_client_without_elicitation_gets_the_paused_result(monkeypatch, mode):
    workflow = _workflow(monkeypatch, "confirmation")

    result = await _run_workflow(AgentOS(workflows=[workflow], mcp_server=True, telemetry=False), None, mode)

    assert RAN == []
    assert _status(result) == "PAUSED"


def test_a_reply_naming_another_workflow_is_refused():
    from fastmcp.exceptions import ToolError

    run = SimpleNamespace(run_id="r1", session_id="s1")
    answer = ElicitResult(action="accept", content={"confirm": True})
    reply = SimpleNamespace(
        input_responses={mcp_elicitation.answer_key(run, ComponentType.WORKFLOW, "demo-workflow", 0, "0.s"): answer}
    )

    with pytest.raises(ToolError, match="another workflow's run"):
        mcp_mod._answers_for(reply, ComponentType.WORKFLOW, "other-workflow")
    with pytest.raises(ToolError, match="another team's run"):
        mcp_mod._answers_for(reply, ComponentType.TEAM, "demo-workflow")
    assert (
        mcp_mod._answers_for(reply, ComponentType.WORKFLOW, "demo-workflow")["component_type"] == ComponentType.WORKFLOW
    )


def test_a_step_paused_again_is_asked_under_a_new_id():
    from agno.run.base import RunStatus
    from agno.run.workflow import WorkflowRunOutput
    from agno.workflow.types import StepRequirement

    # A loop pauses on one step again: the earlier pause is resolved history, the last one is open
    earlier = StepRequirement(step_id="s", step_name="deploy", requires_confirmation=True, confirmed=True)
    again = StepRequirement(step_id="s", step_name="deploy", requires_confirmation=True)
    run = WorkflowRunOutput(run_id="r1", session_id="s1", status=RunStatus.paused, step_requirements=[earlier, again])

    [(asked, _, _)] = mcp_elicitation.questions(run)

    # An answer to the earlier pause names 0.s, so it cannot resolve this one
    assert asked.id == "1.s"
    assert mcp_elicitation.open_requirement_ids(run) == {"1.s"}


@pytest.mark.asyncio
async def test_a_repeated_workflow_answer_does_not_continue_the_run_twice(monkeypatch):
    workflow = _workflow(monkeypatch, "executor")

    async def handler(message, response_type, params, context):
        return {"confirm": True}

    os = AgentOS(workflows=[workflow], mcp_server=True, telemetry=False)
    result = await _run_workflow(os, handler, "auto")
    assert DELETED == ["a.txt"]

    # The same answer arrives again, as a client retrying its last request would send it
    run = SimpleNamespace(
        run_id=result.structured_content["run_id"], session_id=result.structured_content["session_id"]
    )
    key = mcp_elicitation.answer_key(run, ComponentType.WORKFLOW, "demo-workflow", 0, "any")
    state = mcp_elicitation.read_answers(
        SimpleNamespace(input_responses={key: ElicitResult(action="accept", content={"confirm": True})})
    )
    again = await mcp_mod._answer_paused_run(
        SimpleNamespace(), os, ComponentType.WORKFLOW, "demo-workflow", state, "trimmed"
    )

    assert DELETED == ["a.txt"]
    assert again.structured_content["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_a_replayed_workflow_answer_cannot_resolve_a_newer_pause(monkeypatch):
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus
    from agno.workflow import Step
    from agno.workflow.types import HumanReview

    steps = [
        Step(name=name, executor=_step_executor(name), human_review=HumanReview(requires_confirmation=True))
        for name in ("first", "second")
    ]
    workflow = _workflow(monkeypatch, "confirmation", steps=steps)
    run = await workflow.arun("go", session_id="s1")
    first = run.step_requirements[-1]
    first.confirm()
    run = await run_service.continue_paused_run(
        workflow, run_id=run.run_id, session_id="s1", requirements=[first.to_dict()]
    )
    assert RAN == ["first"] and run.status == RunStatus.paused

    # The first step's answer, sent again while the second step waits, resolves nothing
    with pytest.raises(run_service.RunAlreadyContinued):
        await run_service.continue_paused_run(
            workflow, run_id=run.run_id, session_id="s1", requirements=[first.to_dict()]
        )
    assert RAN == ["first"]


@pytest.mark.asyncio
async def test_a_replayed_answer_cannot_resolve_the_same_step_paused_again(monkeypatch):
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus
    from agno.workflow import OnReject
    from agno.workflow.step import Step
    from agno.workflow.types import HumanReview

    # A rejected review retries the step, which pauses for review again under the same step id
    review = HumanReview(requires_output_review=True, on_reject=OnReject.retry)
    step = Step(name="refine", executor=_step_executor("refine"), human_review=review)
    workflow = _workflow(monkeypatch, "review", steps=[step])
    run = await workflow.arun("go", session_id="s1")
    first = run.step_requirements[-1]
    first.reject()
    run = await run_service.continue_paused_run(
        workflow, run_id=run.run_id, session_id="s1", requirements=[first.to_dict()]
    )
    # The step paused again with its own step id, under a new pause id
    second = run.step_requirements[-1]
    assert run.status == RunStatus.paused and second.step_id == first.step_id and second.id != first.id

    # The first answer, sent again with its pause id while the step waits again, resolves nothing
    with pytest.raises(run_service.RunAlreadyContinued, match="answer an earlier pause"):
        await run_service.continue_paused_run(
            workflow, run_id=run.run_id, session_id="s1", requirements=[first.to_dict()]
        )
    assert RAN == ["refine", "refine"]
    # An answer that drops the pause id, as a client with an older schema sends it, is matched by its step id
    second.confirm()
    without_id = {key: value for key, value in second.to_dict().items() if key != "id"}
    run = await run_service.continue_paused_run(workflow, run_id=run.run_id, session_id="s1", requirements=[without_id])
    assert run.status != RunStatus.paused
