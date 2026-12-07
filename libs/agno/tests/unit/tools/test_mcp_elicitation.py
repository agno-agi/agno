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
