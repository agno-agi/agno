"""The AgentOS MCP server asks the client's user to resolve a paused agent run (MCP elicitation)."""

import asyncio
import json
from types import SimpleNamespace
from typing import Any, AsyncIterator, Iterator, List, Optional, Tuple

import pytest

pytest.importorskip("fastmcp")

from fastmcp import Client  # noqa: E402
from fastmcp.client.elicitation import ElicitResult  # noqa: E402

import agno.os.mcp as mcp_mod  # noqa: E402
from agno.agent import Agent  # noqa: E402
from agno.db.in_memory import InMemoryDb  # noqa: E402
from agno.metrics import MessageMetrics  # noqa: E402
from agno.models.base import Model  # noqa: E402
from agno.models.response import ModelResponse, ToolExecution  # noqa: E402
from agno.os import AgentOS  # noqa: E402
from agno.os import mcp_elicitation  # noqa: E402
from agno.os.config import MCPConfig  # noqa: E402
from agno.os.mcp import build_mcp_server  # noqa: E402
from agno.run.requirement import RunRequirement  # noqa: E402
from agno.tools.decorator import tool  # noqa: E402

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
async def test_client_without_elicitation_gets_the_paused_result(monkeypatch, mode):
    agent = _delete_agent(monkeypatch)

    result = await _run(AgentOS(agents=[agent], mcp_server=True, telemetry=False), None, mode)

    assert DELETED == []
    assert _status(result) == "PAUSED"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_elicit_paused_runs_off_returns_the_paused_result(monkeypatch, mode):
    agent = _delete_agent(monkeypatch)
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return {"confirm": True}

    os = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, elicit_paused_runs=False), telemetry=False)
    result = await _run(os, handler, mode)

    assert asked == []
    assert DELETED == []
    assert _status(result) == "PAUSED"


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
    state = {"kind": "agno_paused_run", "run_id": run_id, "session_id": session_id, "agent_id": "demo-agent"}
    retry_ctx = SimpleNamespace(input_responses={"any": ElicitResult(action="accept", content={"confirm": True})})
    again = await mcp_mod._answer_paused_agent_run(retry_ctx, os, "demo-agent", state, "trimmed")

    assert DELETED == ["a.txt"]
    assert again.structured_content["status"] == "COMPLETED"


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
    state = {"kind": "agno_paused_run", "run_id": paused.run_id, "session_id": "s1", "agent_id": "demo-agent"}
    ctx = SimpleNamespace(input_responses={requirement.id: ElicitResult(action="accept", content={"confirm": True})})

    # The client disconnects while the continued run is still going
    first = asyncio.ensure_future(mcp_mod._answer_paused_agent_run(ctx, os, "demo-agent", state, "trimmed"))
    await asyncio.sleep(0.3)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first

    # Its retry reaches the same worker before the run finishes
    retry = await mcp_mod._answer_paused_agent_run(ctx, os, "demo-agent", state, "trimmed")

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
    state = {"kind": "agno_paused_run", "run_id": paused.run_id, "session_id": "s1", "agent_id": "demo-agent"}
    ctx = SimpleNamespace(input_responses={requirement.id: ElicitResult(action="accept", content={"confirm": True})})
    # Each worker has its own process-local lock, so the lock cannot keep two workers apart
    monkeypatch.setattr(mcp_mod, "_paused_run_lock", lambda run_id: asyncio.Lock())
    return os, paused, state, ctx


async def _concurrent_answers_on_two_workers(monkeypatch, tmp_path):
    os, _, state, ctx = await _stored_paused_run(monkeypatch, tmp_path)
    return await asyncio.gather(
        mcp_mod._answer_paused_agent_run(ctx, os, "demo-agent", state, "trimmed"),
        mcp_mod._answer_paused_agent_run(ctx, os, "demo-agent", state, "trimmed"),
    )


@pytest.mark.asyncio
async def test_concurrent_answers_on_two_workers_continue_the_run_once(monkeypatch, tmp_path):
    results = await _concurrent_answers_on_two_workers(monkeypatch, tmp_path)

    assert DELETED == ["a.txt"]
    statuses = sorted(result.structured_content["status"] for result in results)
    # One answer continued the run; the other found it already claimed
    assert statuses == ["COMPLETED", "RUNNING"]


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

    await asyncio.gather(mcp_mod._answer_paused_agent_run(ctx, os, "demo-agent", state, "trimmed"), manual_continue())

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

    stored = await mcp_mod._read_paused_run(os.agents[0], paused.run_id, "s1", None)
    assert stored[0].status.value == "PAUSED"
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
        continuations.append(kwargs["run_id"])
        return await continue_paused_run(*args, **kwargs)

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
async def test_legacy_question_and_claim_come_from_the_same_stored_pause(monkeypatch, tmp_path):
    from agno.db.sqlite import SqliteDb

    script = [("tool", "delete_file", {"path": "a.txt"}), ("tool", "delete_file", {"path": "b.txt"}), ("text", None)]
    agent = _agent(monkeypatch, script, [delete_file])
    agent.db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    read_paused_run = mcp_mod._read_paused_run
    advanced = []

    async def read_after_a_manual_continue(component, run_id, session_id, user_id):
        # Before the first stored read, continue_run approves a.txt and the run pauses on b.txt
        if not advanced:
            advanced.append(run_id)
            stored, _ = await read_paused_run(component, run_id, session_id, user_id)
            requirements = [{**stored.active_requirements[0].to_dict(), "confirmation": True}]
            async with Client(build_mcp_server(os)) as other:
                arguments = {"run_id": run_id, "session_id": session_id, "agent_id": "demo-agent"}
                await other.call_tool("continue_run", {**arguments, "requirements": requirements})
        return await read_paused_run(component, run_id, session_id, user_id)

    monkeypatch.setattr(mcp_mod, "_read_paused_run", read_after_a_manual_continue)
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return {"confirm": True}

    async with Client(build_mcp_server(os), mode="legacy", elicitation_handler=handler) as client:
        result = await client.call_tool(
            "run_agent", {"agent_id": "demo-agent", "message": "go", "session_id": "s1"}, raise_on_error=False
        )

    # The user is asked about the pause that is stored now (b.txt), and that answer resolves it
    assert asked == ['Allow delete_file to run with {"path": "b.txt"}?']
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


def test_request_state_keys_are_passed_to_the_server():
    os = AgentOS(
        agents=[Agent(id="a", model=ScriptedModel([("text", None)]), telemetry=False)],
        mcp=MCPConfig(default_tools=True, request_state_keys=["k" * 32]),
        telemetry=False,
    )

    server = build_mcp_server(os)

    assert server._request_state_security is not None
