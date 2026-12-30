import asyncio
import sys
import textwrap
from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

from agno.tools.mcp import MCPTools
from agno.tools.mcp.mcp import _build_fastmcp_client, _wrap_elicitation_handler

pytest.importorskip("fastmcp")

from fastmcp.client.elicitation import ElicitResult  # noqa: E402

SERVER_SOURCE = textwrap.dedent(
    """
    from dataclasses import dataclass

    from fastmcp import Context, FastMCP
    from mcp_types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

    mcp = FastMCP("elicitation-test")


    @dataclass
    class Booking:
        date: str
        seats: int


    @mcp.tool
    async def book(ctx: Context) -> str:
        result = await ctx.elicit("Which date and how many seats?", response_type=Booking)
        if result.action == "accept":
            return f"booked {result.data.seats} on {result.data.date}"
        return f"not booked: {result.action}"


    # The 2026-07-28 protocol has no server-to-client push, so a tool asks by
    # returning InputRequiredResult and reads the answer when the client retries.
    @mcp.tool
    async def book_guard(ctx: Context):
        responses = ctx.input_responses
        if not responses:
            return InputRequiredResult(
                input_requests={
                    "booking": ElicitRequest(
                        params=ElicitRequestFormParams(
                            message="Which date and how many seats?",
                            requested_schema={
                                "type": "object",
                                "properties": {"date": {"type": "string"}, "seats": {"type": "integer"}},
                                "required": ["date", "seats"],
                            },
                        )
                    )
                }
            )
        result = responses["booking"]
        if result.action == "accept":
            return f"booked {result.content['seats']} on {result.content['date']}"
        return f"not booked: {result.action}"


    if __name__ == "__main__":
        mcp.run()
    """
)


@dataclass
class _Answer:
    date: str
    seats: int


@pytest.fixture
def server_command(tmp_path) -> str:
    path = tmp_path / "elicitation_server.py"
    path.write_text(SERVER_SOURCE)
    return f"{sys.executable} {path}"


async def _call_book(command: str, handler, protocol_mode: str = "legacy") -> str:
    # Each protocol has its own way for the server to ask: a pushed request on legacy,
    # an InputRequiredResult the client answers and retries on auto (2026-07-28).
    tool_name = "book" if protocol_mode == "legacy" else "book_guard"
    async with MCPTools(command=command, elicitation_handler=handler, protocol_mode=protocol_mode) as tools:
        result = await tools.functions[tool_name].entrypoint()
    return result.content


def test_elicitation_handler_with_session_raises():
    with pytest.raises(ValueError, match="elicitation_handler is not supported"):
        MCPTools(session=MagicMock(), elicitation_handler=lambda *args: {})


def test_elicitation_handler_is_stored():
    def handler(message, response_type, params, context):
        return {}

    tools = MCPTools(command="echo hi", elicitation_handler=handler)
    assert tools.elicitation_handler is handler
    assert tools._elicitation_callback is not None


def test_no_elicitation_handler_by_default():
    tools = MCPTools(command="echo hi")
    assert tools.elicitation_handler is None
    assert tools._elicitation_callback is None


def test_build_fastmcp_client_passes_elicitation_handler():
    async def handler(message, response_type, params, context):
        return {}

    tools = MCPTools(command="echo hi")
    with_handler = _build_fastmcp_client("stdio", {}, tools.server_params, 10, "legacy", handler)
    without_handler = _build_fastmcp_client("stdio", {}, tools.server_params, 10, "legacy")
    assert with_handler._elicitation_callback is not None
    assert without_handler._elicitation_callback is None


@pytest.mark.asyncio
async def test_wrap_async_handler_is_unchanged():
    async def handler(message, response_type, params, context):
        return {"value": message}

    assert _wrap_elicitation_handler(handler) is handler


@pytest.mark.asyncio
async def test_wrap_sync_handler_runs_off_event_loop():
    import threading

    main_thread = threading.get_ident()
    seen = {}

    def handler(message, response_type, params, context):
        seen["thread"] = threading.get_ident()
        return {"value": message}

    wrapped = _wrap_elicitation_handler(handler)
    assert await wrapped("hello", None, None, None) == {"value": "hello"}
    assert seen["thread"] != main_thread


@pytest.mark.asyncio
async def test_cancelled_sync_handler_logs_a_warning(monkeypatch):
    import asyncio
    import threading

    import agno.tools.mcp.mcp as mcp_module

    warnings = []
    monkeypatch.setattr(mcp_module, "log_warning", warnings.append)
    release = threading.Event()

    def handler(message, response_type, params, context):
        release.wait(5)
        return {}

    call = asyncio.ensure_future(_wrap_elicitation_handler(handler)("Which date?", None, None, None))
    await asyncio.sleep(0.1)
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call
    release.set()

    assert len(warnings) == 1
    assert "answer will be dropped" in warnings[0]


@pytest.mark.asyncio
async def test_wrap_sync_callable_returning_awaitable():
    class Handler:
        async def __call__(self, message, response_type, params, context):
            return {"value": message}

    wrapped = _wrap_elicitation_handler(Handler())
    assert await wrapped("hello", None, None, None) == {"value": "hello"}


@pytest.mark.asyncio
@pytest.mark.parametrize("protocol_mode", ["legacy", "auto"])
async def test_elicitation_accept(server_command, protocol_mode):
    seen = {}

    async def handler(message, response_type, params, context):
        seen["message"] = message
        return _Answer(date="2026-12-10", seats=2)

    content = await _call_book(server_command, handler, protocol_mode)
    assert seen["message"] == "Which date and how many seats?"
    assert content == "booked 2 on 2026-12-10"


@pytest.mark.asyncio
@pytest.mark.parametrize("protocol_mode", ["legacy", "auto"])
async def test_elicitation_accept_with_sync_handler(server_command, protocol_mode):
    def handler(message, response_type, params, context):
        return {"date": "2026-12-11", "seats": 1}

    content = await _call_book(server_command, handler, protocol_mode)
    assert content == "booked 1 on 2026-12-11"


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["decline", "cancel"])
@pytest.mark.parametrize("protocol_mode", ["legacy", "auto"])
async def test_elicitation_decline_and_cancel(server_command, protocol_mode, action):
    async def handler(message, response_type, params, context):
        return ElicitResult(action=action)

    content = await _call_book(server_command, handler, protocol_mode)
    assert content == f"not booked: {action}"


def _run(user_id: str):
    from agno.run import RunContext

    return RunContext(run_id=f"run-{user_id}", session_id=f"session-{user_id}", user_id=user_id)


async def _ask_for_user(handler, tools, tool_name, user_id):
    result = await tools.functions[tool_name].entrypoint(_agno_run_context=_run(user_id))
    return result.content


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
async def test_handler_gets_the_run_context_of_the_run_that_asked(server_command, sync):
    # Two runs of different users ask at once on one connection: each answer names its own user
    def answer(run_context):
        return _Answer(date=f"{run_context.user_id}/{run_context.session_id}", seats=1)

    if sync:

        def handler(message, response_type, params, context, run_context):
            return answer(run_context)

    else:

        async def handler(message, response_type, params, context, run_context):
            return answer(run_context)

    async with MCPTools(command=server_command, elicitation_handler=handler, protocol_mode="auto") as tools:
        results = await asyncio.gather(
            _ask_for_user(handler, tools, "book_guard", "alice"), _ask_for_user(handler, tools, "book_guard", "bob")
        )
    assert results == ["booked 1 on alice/session-alice", "booked 1 on bob/session-bob"]


@pytest.mark.asyncio
async def test_legacy_shared_connection_never_hands_over_another_runs_context(server_command):
    from agno.utils.mcp import current_run_context

    seen = []

    async def handler(message, response_type, params, context, run_context=None):
        seen.append(run_context)
        return _Answer(date="2026-12-10", seats=1)

    # Even a connection opened inside a run does not keep that run for later questions
    token = current_run_context.set(_run("opener"))
    try:
        tools = MCPTools(command=server_command, elicitation_handler=handler)
        await tools.connect()
    finally:
        current_run_context.reset(token)
    try:
        assert await _ask_for_user(handler, tools, "book", "alice") == "booked 1 on 2026-12-10"
    finally:
        await tools.close()
    assert seen == [None]


def test_positional_only_run_context_is_rejected_when_the_toolkit_is_built():
    def handler(message, response_type, params, context, run_context, /):
        return None

    with pytest.raises(ValueError, match="run_context parameter must accept a keyword argument"):
        MCPTools(command="x", elicitation_handler=handler)


@pytest.mark.asyncio
async def test_keyword_only_run_context_is_passed():
    def handler(message, response_type, params, context, *, run_context=None):
        return {"user": run_context}

    wrapped = _wrap_elicitation_handler(handler)
    assert await wrapped("q", None, None, None) == {"user": None}


@pytest.mark.asyncio
async def test_a_call_outside_an_agno_run_gets_no_run_context(server_command):
    seen = []

    async def handler(message, response_type, params, context, run_context=None):
        seen.append(run_context)
        return _Answer(date="2026-12-10", seats=1)

    async with MCPTools(command=server_command, elicitation_handler=handler, protocol_mode="auto") as tools:
        result = await tools.functions["book_guard"].entrypoint()
    assert result.content == "booked 1 on 2026-12-10"
    assert seen == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
async def test_variadic_run_context_is_not_an_opt_in(sync):
    # Named run_context but only collecting arguments: called with the four arguments, as before
    if sync:

        def handler(message, response_type, params, context, *run_context, **kwargs):
            return {"extra": run_context, "kwargs": kwargs}

    else:

        async def handler(message, response_type, params, context, *run_context, **kwargs):
            return {"extra": run_context, "kwargs": kwargs}

    wrapped = _wrap_elicitation_handler(handler)
    assert await wrapped("q", None, None, None) == {"extra": (), "kwargs": {}}

    def keywords(message, response_type, params, context, **run_context):
        return run_context

    assert await _wrap_elicitation_handler(keywords)("q", None, None, None) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [False, True])
async def test_a_fourth_argument_named_run_context_gets_fastmcps_context(sync):
    # An existing handler naming its fourth parameter run_context keeps receiving fastmcp's context
    if sync:

        def handler(message, response_type, params, run_context):
            return {"context": run_context}

    else:

        async def handler(message, response_type, params, run_context):
            return {"context": run_context}

    wrapped = _wrap_elicitation_handler(handler)
    assert await wrapped("q", None, None, "fastmcp-context") == {"context": "fastmcp-context"}

    def positional_only(message, response_type, params, run_context, /):
        return run_context

    assert await _wrap_elicitation_handler(positional_only)("q", None, None, "fastmcp-context") == "fastmcp-context"


@pytest.mark.asyncio
@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_teams_question_is_answered_by_the_handler_with_the_run_that_asked(server_command, where):
    from agno.agent import Agent
    from agno.team import Team
    from tests.unit.tools.test_mcp_pause import CallOnceModel

    asked = []

    async def handler(message, response_type, params, context, run_context):
        asked.append(run_context.run_id)
        return {"date": "friday", "seats": 2}

    async with MCPTools(command=server_command, elicitation_handler=handler, protocol_mode="auto") as tools:
        on_member = where == "member"
        member = Agent(
            id="booker",
            name="Booker",
            model=CallOnceModel("book_guard" if on_member else None, {}),
            tools=[tools] if on_member else [],
            telemetry=False,
        )
        team = Team(
            id="booking-team",
            members=[member],
            model=CallOnceModel("delegate_task_to_member", {"member_id": "booker", "task": "book"})
            if on_member
            else CallOnceModel("book_guard", {}),
            tools=[] if on_member else [tools],
            telemetry=False,
        )
        run = await team.arun("book a table")
    calls = [t for t in run.tools or [] if t.tool_name == "book_guard"] + [
        t for member_run in run.member_responses or [] for t in member_run.tools or [] if t.tool_name == "book_guard"
    ]
    assert [str(t.result) for t in calls] == ["booked 2 on friday"]
    # The run that made the call: the team's own, or the member's
    assert asked == [run.run_id if where == "team" else run.member_responses[0].run_id]
