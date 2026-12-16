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
    again = await mcp_mod._answer_paused_agent_run(retry_ctx, os, "demo-agent", state, "trimmed")

    assert DELETED == ["a.txt"]
    assert again.structured_content["status"] == "COMPLETED"


def _answered(run_id: str, session_id: str, requirement_id: str, confirm: bool = True) -> Any:
    """The answer a 2026-07-28 client sends back, read the way the run tools read it."""
    run = SimpleNamespace(run_id=run_id, session_id=session_id)
    key = mcp_elicitation.answer_key(run, "demo-agent", 0, requirement_id)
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
    state = _answered(paused.run_id, "s1", requirement.id)
    ctx = SimpleNamespace()
    # SQLite claims atomically, so no process-local lock is involved: the claim alone keeps workers apart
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


def test_question_keys_name_the_run_and_nothing_else_is_read():
    run = SimpleNamespace(run_id="r1", session_id="s1")
    key = mcp_elicitation.answer_key(run, "demo-agent", 2, "req-1")
    answer = ElicitResult(action="accept", content={"confirm": True})

    read = mcp_elicitation.read_answers(SimpleNamespace(input_responses={key: answer}))
    assert read == {"agent_id": "demo-agent", "run_id": "r1", "session_id": "s1", "round": 2, "answers": {"req-1": answer}}

    # No reply at all: a fresh run
    assert mcp_elicitation.read_answers(SimpleNamespace(input_responses=None)) is None
    assert mcp_elicitation.read_answers(SimpleNamespace()) is None

    # Answers that do not name one paused run are an error, never a fresh run
    other = mcp_elicitation.answer_key(SimpleNamespace(run_id="r2", session_id="s1"), "demo-agent", 0, "req-2")
    for responses in (
        {},  # an explicit reply with no answers
        {"req-1": answer},  # not an AgentOS question
        {"agno:not-base64!:req-1": answer},
        {"agno:W10:req-1": answer},  # JSON, but not a run reference
        {key.rsplit(":", 1)[0] + ":": answer},  # no requirement id
        {key: answer, other: answer},  # two runs in one answer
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
            done = await b.session.call_tool("run_agent", arguments, allow_input_required=True, input_responses=_confirm(asked))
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
            transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=headers, timeout=timeout, auth=auth
        )

    def client_for(user: str) -> Client:
        transport = StreamableHttpTransport(
            "http://localhost/mcp", headers={"Authorization": f"Bearer {_token(user)}"}, httpx_client_factory=http_client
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
    from agno.db.sqlite import SqliteDb
    from mcp_types import ElicitResult as Answer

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
async def test_a_continuation_cancelled_after_its_claim_leaves_the_run_resumable(tmp_path):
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
    paused = await agent.arun("go", session_id="s1")
    [requirement] = paused.active_requirements
    requirement.confirm()
    answer = [requirement.to_dict()]

    # The continuation is cancelled after the claim, before the run itself starts
    claimed = asyncio.Event()
    acontinue_run = agent.acontinue_run

    async def never_starts(**kwargs: Any) -> Any:
        claimed.set()
        await asyncio.Event().wait()

    agent.acontinue_run = never_starts  # type: ignore[method-assign]
    task = asyncio.ensure_future(
        run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    )
    await asyncio.wait_for(claimed.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # The claim was handed back: the run is still paused, and the next attempt resumes it
    assert (await agent.aget_run_output(run_id=paused.run_id, session_id="s1")).status == RunStatus.paused
    agent.acontinue_run = acontinue_run  # type: ignore[method-assign]
    run = await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    assert run.status == RunStatus.completed
    assert DELETED == ["a.txt"]


@pytest.mark.asyncio
@pytest.mark.parametrize("claim", ["won", "lost to another worker"])
async def test_a_call_cancelled_while_its_claim_returns(tmp_path, monkeypatch, claim):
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
    paused = await agent.arun("go", session_id="s1")
    [requirement] = paused.active_requirements
    requirement.confirm()
    answer = [requirement.to_dict()]
    _, data = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    from agno.agents import _hitl

    if claim == "lost to another worker":
        assert await _hitl.claim_run(agent, data, None) is not None

    # The claim's write commits, then its return is slow: the call is cancelled in between
    real_claim = _hitl.claim_run
    written = asyncio.Event()

    async def slow_return(agent_: Any, data_: Any, owner: Any) -> Any:
        result = await real_claim(agent_, data_, owner)
        written.set()
        await asyncio.sleep(0.5)
        return result

    monkeypatch.setattr(_hitl, "claim_run", slow_return)
    task = asyncio.ensure_future(
        run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer, expected=data)
    )
    if claim == "won":
        await asyncio.wait_for(written.wait(), 5)
    else:
        # The other worker's claim is live: this call is refused before it writes anything
        with pytest.raises(run_service.RunAlreadyContinued):
            await task
        assert (await agent.aget_run_output(run_id=paused.run_id, session_id="s1")).status == RunStatus.running
        assert DELETED == []
        return
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    monkeypatch.setattr(_hitl, "claim_run", real_claim)

    # The cancelled call's claim is left to its lease: refused while live, recoverable once it runs out
    with pytest.raises(run_service.RunAlreadyContinued):
        await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    monkeypatch.setattr(_hitl, "CLAIM_LEASE_SECONDS", 0.0)
    run = await run_service.continue_paused_run(
        agent, run_id=paused.run_id, session_id="s1", requirements=answer, recover=True
    )
    assert run.status == RunStatus.completed
    assert DELETED == ["a.txt"]


@pytest.mark.asyncio
async def test_continue_without_a_user_id_claims_a_run_that_has_one(tmp_path):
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
    # No user_id, as a caller copying only the PAUSED result's ids sends: the claim filters by the run's own user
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
async def test_a_continuation_whose_worker_died_after_its_tool_ran_is_recovered_only_explicitly(tmp_path, monkeypatch):
    from agno.agents import _hitl
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus

    agent = _confirmed_agent(tmp_path)
    paused, answer = await _confirmed_pause(agent, user_id="alice")

    # The worker dies after the tool ran, before the run is saved: nothing hands the claim back or renews it
    async def no_op(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(_hitl, "release_claim", no_op)
    monkeypatch.setattr(_hitl, "hold_claim", no_op)
    acontinue_run = agent.acontinue_run
    tool_ran = asyncio.Event()

    async def dies_after_the_tool(**kwargs: Any) -> Any:
        DELETED.append("a.txt")
        tool_ran.set()
        await asyncio.Event().wait()

    agent.acontinue_run = dies_after_the_tool  # type: ignore[method-assign]
    dying = asyncio.ensure_future(
        run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    )
    await asyncio.wait_for(tool_ran.wait(), 5)
    dying.cancel()
    with pytest.raises(asyncio.CancelledError):
        await dying
    agent.acontinue_run = acontinue_run  # type: ignore[method-assign]
    monkeypatch.undo()
    assert (await agent.aget_run_output(run_id=paused.run_id, session_id="s1")).status == RunStatus.running

    # While the lease is live the run is a continuation in progress
    with pytest.raises(run_service.RunAlreadyContinued):
        await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)

    # Once it runs out, an ordinary continue does not replay the tool on its own: it is told to recover
    monkeypatch.setattr(_hitl, "CLAIM_LEASE_SECONDS", 0.0)
    with pytest.raises(run_service.RunContinuationStale, match="recover=true"):
        await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    assert DELETED == ["a.txt"]

    # Recovering is explicit, and can run the approved tool again, as the refusal says
    run = await run_service.continue_paused_run(
        agent, run_id=paused.run_id, session_id="s1", requirements=answer, recover=True
    )
    assert run.status == RunStatus.completed
    assert DELETED == ["a.txt", "a.txt"]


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
    from agno.agents import _hitl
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

    # The worker dies after the tool ran and its batch was saved: nothing hands the claim back or renews it
    async def no_op(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(_hitl, "release_claim", no_op)
    monkeypatch.setattr(_hitl, "hold_claim", no_op)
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

    # The checkpoint saved the tool's result, and kept the claim: the run reads as a continuation in progress
    stored, data = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    assert stored.status == RunStatus.running
    assert [t.result for t in stored.tools] == ["deleted a.txt"]
    assert _hitl.held_claim(data) is not None
    with pytest.raises(run_service.RunAlreadyContinued):
        await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)

    # Once the lease runs out it is recovered on request, from its save: the tool does not run again
    monkeypatch.setattr(_hitl, "CLAIM_LEASE_SECONDS", 0.0)
    with pytest.raises(run_service.RunContinuationStale, match="recover=true"):
        await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    run = await run_service.continue_paused_run(
        agent, run_id=paused.run_id, session_id="s1", requirements=answer, recover=True
    )
    assert run.status == RunStatus.completed
    assert DELETED == ["a.txt"]
    # The finished continuation drops its claim
    _, data = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    assert _hitl.held_claim(data) is None


@pytest.mark.asyncio
async def test_a_running_run_no_continuation_holds_is_resumed_as_before(tmp_path):
    from agno.agents import _hitl
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus

    agent = _confirmed_agent(tmp_path)
    paused, answer = await _confirmed_pause(agent)
    # Running with no claim: a checkpointed run whose worker stopped, for instance
    _, data = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    assert await _hitl._update_claimed_run(agent, data, None, {}, {"status": RunStatus.running.value})

    run = await run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    assert run.status == RunStatus.completed
    assert DELETED == ["a.txt"]


def test_a_dotted_field_sets_one_key_and_keeps_its_siblings():
    from agno.db.sql.runs import apply_run_fields

    run = {"status": "PAUSED", "metadata": {"native_hitl": {"pending": ["c1"]}}}
    updated, status = apply_run_fields(run, {"status": "RUNNING", "metadata.continuation_claim": {"id": "x"}})
    assert status == "RUNNING"
    assert updated["metadata"] == {"native_hitl": {"pending": ["c1"]}, "continuation_claim": {"id": "x"}}
    # The stored dict is not changed in place, and None removes the key
    assert run["metadata"] == {"native_hitl": {"pending": ["c1"]}}
    cleared, _ = apply_run_fields(updated, {"metadata.continuation_claim": None})
    assert cleared["metadata"] == {"native_hitl": {"pending": ["c1"]}}


@pytest.mark.asyncio
async def test_a_claim_renewed_after_it_was_read_is_not_taken_over(tmp_path, monkeypatch):
    from agno.agents import _hitl
    from agno.os.services import runs as run_service

    agent = _confirmed_agent(tmp_path)
    paused, _ = await _confirmed_pause(agent)
    _, data = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    held = await _hitl.claim_run(agent, data, None)
    assert held is not None

    # A caller reads the claim as stale...
    monkeypatch.setattr(_hitl, "CLAIM_LEASE_SECONDS", 0.0)
    _, stale = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    assert _hitl.claim_is_stale(stale)
    # ...then the live continuation renews it, keeping its id
    renewed = {"id": held["id"], "at": held["at"] + 1}
    assert await _hitl._update_claimed_run(
        agent, stale, None, {f"{_hitl.CLAIM_PATH}.id": held["id"]}, {_hitl.CLAIM_PATH: renewed}
    )
    # The takeover matches the stamp it read, not only the id, so it loses
    assert await _hitl.claim_run(agent, stale, None) is None


@pytest.mark.asyncio
async def test_a_continuation_that_lost_its_claim_stops(tmp_path, monkeypatch):
    from agno.agents import _hitl
    from agno.os.services import runs as run_service

    agent = _confirmed_agent(tmp_path)
    paused, answer = await _confirmed_pause(agent)
    monkeypatch.setattr(_hitl, "CLAIM_LEASE_SECONDS", 0.2)

    # A continuation whose worker stalls past its lease: another caller recovered the run meanwhile
    started = asyncio.Event()

    async def stalls(**kwargs: Any) -> Any:
        started.set()
        await asyncio.sleep(5)
        DELETED.append("late")

    agent.acontinue_run = stalls  # type: ignore[method-assign]
    stalled = asyncio.ensure_future(
        run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    )
    await asyncio.wait_for(started.wait(), 5)
    _, data = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    held = _hitl.held_claim(data)
    taken = {"id": "another-worker", "at": held["at"]}
    assert await _hitl._update_claimed_run(
        agent, data, None, {f"{_hitl.CLAIM_PATH}.id": held["id"]}, {_hitl.CLAIM_PATH: taken}
    )

    # Its next renewal finds the claim gone to another worker, and it stops instead of running on
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(stalled, 5)
    assert "late" not in DELETED


@pytest.mark.asyncio
async def test_a_long_continuation_renews_its_lease(tmp_path, monkeypatch):
    from agno.agents import _hitl
    from agno.os.services import runs as run_service
    from agno.run.base import RunStatus

    agent = _confirmed_agent(tmp_path)
    paused, answer = await _confirmed_pause(agent)
    monkeypatch.setattr(_hitl, "CLAIM_LEASE_SECONDS", 0.4)

    # The continuation runs for longer than the lease; its renewals keep it from looking stopped
    started = asyncio.Event()
    acontinue_run = agent.acontinue_run

    async def slow_continue(**kwargs: Any) -> Any:
        started.set()
        await asyncio.sleep(1.0)
        return await acontinue_run(**kwargs)

    agent.acontinue_run = slow_continue  # type: ignore[method-assign]
    first = asyncio.ensure_future(
        run_service.continue_paused_run(agent, run_id=paused.run_id, session_id="s1", requirements=answer)
    )
    await asyncio.wait_for(started.wait(), 5)
    await asyncio.sleep(0.7)
    # Not stale: a second caller, even recovering, is refused
    with pytest.raises(run_service.RunAlreadyContinued) as refused:
        await run_service.continue_paused_run(
            agent, run_id=paused.run_id, session_id="s1", requirements=answer, recover=True
        )
    assert not isinstance(refused.value, run_service.RunContinuationStale)
    assert (await first).status == RunStatus.completed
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
                {"id": "call-a", "type": "function", "function": {"name": "delete_file", "arguments": '{"path": "a.txt"}'}},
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


@pytest.mark.asyncio
async def test_continue_run_reports_a_stopped_continuation_and_recovers_it_on_request(monkeypatch, tmp_path):
    from agno.agents import _hitl
    from agno.os.services import runs as run_service

    os, paused, _, _ = await _stored_paused_run(monkeypatch, tmp_path)
    agent = os.agents[0]
    requirements = [{**paused.active_requirements[0].to_dict(), "confirmation": True}]
    # A worker claimed the run and stopped: its lease has run out
    _, data = await run_service.read_paused_run(agent, paused.run_id, "s1", None)
    assert await _hitl.claim_run(agent, data, None) is not None
    monkeypatch.setattr(_hitl, "CLAIM_LEASE_SECONDS", 0.0)

    arguments = {"run_id": paused.run_id, "session_id": "s1", "agent_id": "demo-agent", "requirements": requirements}
    async with Client(build_mcp_server(os)) as client:
        refused = await client.call_tool("continue_run", arguments, raise_on_error=False)
        assert refused.is_error and "recover=true" in refused.content[0].text
        assert DELETED == []
        recovered = await client.call_tool("continue_run", {**arguments, "recover": True})
    assert recovered.structured_content["status"] == "COMPLETED"
    assert DELETED == ["a.txt"]


def test_the_per_run_lock_admits_one_holder_at_a_time():
    import threading

    from agno.agents import _hitl

    holders = 0
    most = 0
    count_guard = threading.Lock()

    def contend() -> None:
        nonlocal holders, most
        for _ in range(2000):
            lock = _hitl._try_lock_run("r1")
            if lock is None:
                continue
            with count_guard:
                holders += 1
                most = max(most, holders)
            with count_guard:
                holders -= 1
            _hitl._unlock_run("r1", lock)

    threads = [threading.Thread(target=contend) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == 1
    # Released and removed together: nothing is left behind
    assert "r1" not in _hitl._local_continuations
