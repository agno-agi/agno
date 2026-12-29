import asyncio
import importlib.util
import sys
import textwrap
import time

import pytest

from agno.exceptions import RunCancelledException
from agno.run.base import RunContext
from agno.run.cancel import acancel_run, aregister_run, cleanup_run
from agno.tools.mcp import MCPTools

SERVER_SOURCE = textwrap.dedent(
    """
    import asyncio
    import sys

    from fastmcp import Context, FastMCP
    from fastmcp.utilities.tasks import TaskConfig
    from fastmcp_tasks import TasksExtension
    from mcp_types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

    MARK_FILE = sys.argv[1]

    mcp = FastMCP("tasks-test")
    mcp.add_extension(TasksExtension())


    @mcp.tool(task=True)
    async def slow(seconds: float) -> str:
        try:
            await asyncio.sleep(seconds)
        except asyncio.CancelledError:
            open(MARK_FILE, "w").write("cancelled")
            raise
        open(MARK_FILE, "w").write("finished")
        return f"slept {seconds}"


    @mcp.tool(task=TaskConfig(mode="optional"))
    async def where(ctx: Context) -> str:
        return "task" if ctx.is_background_task else "foreground"


    # A task asks for input by returning InputRequiredResult and reads the answer when it re-runs
    @mcp.tool(task=True)
    async def ask_name(ctx: Context):
        responses = ctx.input_responses
        if not responses:
            return InputRequiredResult(
                input_requests={
                    "name": ElicitRequest(
                        params=ElicitRequestFormParams(
                            message="What is your name?",
                            requested_schema={
                                "type": "object",
                                "properties": {"name": {"type": "string"}},
                                "required": ["name"],
                            },
                        )
                    )
                }
            )
        result = responses["name"]
        if result.action == "accept":
            return f"hello {result.content['name']}"
        return f"no name: {result.action}"


    if __name__ == "__main__":
        mcp.run(show_banner=False)
    """
)


def test_enable_tasks_implies_auto_protocol_mode():
    assert MCPTools(command="echo hi", enable_tasks=True).protocol_mode == "auto"
    # Only an explicit legacy mode conflicts with tasks
    with pytest.raises(ValueError, match='needs protocol_mode="auto"'):
        MCPTools(command="echo hi", enable_tasks=True, protocol_mode="legacy")


def test_enable_tasks_with_session_raises():
    from unittest.mock import MagicMock

    with pytest.raises(ValueError, match="enable_tasks is not supported"):
        MCPTools(session=MagicMock(), enable_tasks=True, protocol_mode="auto")


def test_enable_tasks_without_fastmcp_tasks_raises_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "fastmcp_tasks.client", None)
    with pytest.raises(ImportError, match=r"agno\[mcp-tasks\]"):
        MCPTools(command="echo hi", enable_tasks=True, protocol_mode="auto")


@pytest.mark.parametrize("task_timeout_seconds", [0, -5])
def test_task_timeout_must_be_positive(task_timeout_seconds):
    with pytest.raises(ValueError, match="task_timeout_seconds must be greater than 0"):
        MCPTools(command="echo hi", enable_tasks=True, protocol_mode="auto", task_timeout_seconds=task_timeout_seconds)


def test_unsupported_fastmcp_tasks_release_is_refused(monkeypatch):
    pytest.importorskip("fastmcp_tasks")
    from fastmcp_tasks.client import TasksClientExtension

    monkeypatch.delattr(TasksClientExtension, "_resolve_task")
    with pytest.raises(ImportError, match="release is not supported"):
        MCPTools(command="echo hi", enable_tasks=True, protocol_mode="auto")


def test_tasks_disabled_by_default():
    tools = MCPTools(command="echo hi")
    assert tools.enable_tasks is False
    assert tools._extensions is None


requires_fastmcp_tasks = pytest.mark.skipif(
    importlib.util.find_spec("fastmcp_tasks") is None, reason="fastmcp-tasks not installed"
)


@pytest.fixture
def server(tmp_path):
    path = tmp_path / "tasks_server.py"
    path.write_text(SERVER_SOURCE)
    mark = tmp_path / "mark.txt"
    return f"{sys.executable} {path} {mark}", mark


async def _wait_for_mark(mark, seconds: float = 5.0) -> str:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if mark.exists() and mark.read_text():
            return mark.read_text()
        await asyncio.sleep(0.1)
    return ""


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_task_outlives_request_timeout(server):
    command, mark = server
    async with MCPTools(
        command=command, protocol_mode="auto", enable_tasks=True, timeout_seconds=1, task_timeout_seconds=30
    ) as tools:
        result = await tools.functions["slow"].entrypoint(seconds=3)
    assert result.content == "slept 3.0"
    assert mark.read_text() == "finished"


@pytest.fixture
def request_timeouts(monkeypatch):
    """Record the read timeout of each tasks/get and tasks/update the client sends."""
    from mcp.client.session import ClientSession

    recorded = []
    send_request = ClientSession.send_request

    async def recording_send_request(self, request, *args, **kwargs):
        method = getattr(request, "method", None)
        if method in ("tasks/get", "tasks/update"):
            recorded.append((method, kwargs.get("request_read_timeout_seconds")))
        return await send_request(self, request, *args, **kwargs)

    monkeypatch.setattr(ClientSession, "send_request", recording_send_request)
    return recorded


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_task_requests_keep_the_request_timeout(server, request_timeouts):
    command, _ = server
    async with MCPTools(
        command=command, protocol_mode="auto", enable_tasks=True, timeout_seconds=1, task_timeout_seconds=30
    ) as tools:
        result = await tools.functions["slow"].entrypoint(seconds=3)
    assert result.content == "slept 3.0"
    polls = [timeout for method, timeout in request_timeouts if method == "tasks/get"]
    assert polls
    assert all(timeout is not None and timeout <= 1 for timeout in polls)


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_slow_answer_to_task_input_is_not_capped_by_request_timeout(server, request_timeouts):
    command, _ = server

    async def slow_handler(message, response_type, params, context):
        # A person answering takes longer than one request may
        await asyncio.sleep(2)
        return {"name": "Agno"}

    async with MCPTools(
        command=command,
        protocol_mode="auto",
        enable_tasks=True,
        timeout_seconds=1,
        task_timeout_seconds=30,
        elicitation_handler=slow_handler,
    ) as tools:
        result = await tools.functions["ask_name"].entrypoint()
    assert result.content == "hello Agno"
    assert [timeout for method, timeout in request_timeouts if method == "tasks/update"]
    assert all(timeout is not None and timeout <= 1 for _, timeout in request_timeouts)


@requires_fastmcp_tasks
@pytest.mark.skipif(sys.platform == "win32", reason="pauses the server process with SIGSTOP")
@pytest.mark.asyncio
async def test_a_stalled_poll_is_retried_instead_of_cancelling_the_task(server):
    import os
    import signal
    import subprocess

    command, mark = server
    server_path = command.split()[1]
    async with MCPTools(
        command=command, protocol_mode="auto", enable_tasks=True, timeout_seconds=1, task_timeout_seconds=60
    ) as tools:
        call = asyncio.ensure_future(tools.functions["slow"].entrypoint(seconds=5))
        await asyncio.sleep(1.5)
        # Freeze the server for longer than one poll may take, as a stall or network blip would
        pid = int(subprocess.check_output(["pgrep", "-f", server_path]).split()[0])
        os.kill(pid, signal.SIGSTOP)
        await asyncio.sleep(2.5)
        os.kill(pid, signal.SIGCONT)
        result = await asyncio.wait_for(call, 30)
    assert result.content == "slept 5.0"
    assert mark.read_text() == "finished"


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_task_timeout_cancels_task_on_server(server):
    command, mark = server
    async with MCPTools(command=command, protocol_mode="auto", enable_tasks=True, task_timeout_seconds=1.5) as tools:
        result = await tools.functions["slow"].entrypoint(seconds=30)
        assert "did not finish within 1.5s" in result.content
        assert await _wait_for_mark(mark) == "cancelled"


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_cancelled_run_cancels_task_on_server(server):
    command, mark = server
    run_context = RunContext(run_id="run-tasks-cancel", session_id="session-tasks-cancel")
    await aregister_run(run_context.run_id)
    try:
        async with MCPTools(command=command, protocol_mode="auto", enable_tasks=True) as tools:
            call = asyncio.ensure_future(tools.functions["slow"].entrypoint(_agno_run_context=run_context, seconds=30))
            await asyncio.sleep(1.5)
            await acancel_run(run_context.run_id)
            with pytest.raises(RunCancelledException):
                await asyncio.wait_for(call, 10)
            assert await _wait_for_mark(mark) == "cancelled"
    finally:
        cleanup_run(run_context.run_id)


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_cancelled_call_cancels_task_on_server(server):
    command, mark = server
    async with MCPTools(command=command, protocol_mode="auto", enable_tasks=True) as tools:
        call = asyncio.ensure_future(tools.functions["slow"].entrypoint(seconds=30))
        await asyncio.sleep(1.5)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        assert await _wait_for_mark(mark) == "cancelled"


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_task_input_is_answered_by_elicitation_handler(server):
    command, _ = server

    async def handler(message, response_type, params, context):
        assert message == "What is your name?"
        return {"name": "Agno"}

    async with MCPTools(command=command, protocol_mode="auto", enable_tasks=True, elicitation_handler=handler) as tools:
        result = await tools.functions["ask_name"].entrypoint()
    assert result.content == "hello Agno"


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_toolkit_without_tasks_is_not_affected_by_one_with_tasks(server):
    command, _ = server
    async with MCPTools(command=command, protocol_mode="auto", enable_tasks=True) as with_tasks:
        assert (await with_tasks.functions["where"].entrypoint()).content == "task"
        # fastmcp-tasks is imported now, which makes every plain fastmcp Client advertise tasks
        async with MCPTools(command=command, protocol_mode="auto") as without_tasks:
            assert (await without_tasks.functions["where"].entrypoint()).content == "foreground"


# ---------------------------------------------------------------------------
# Teams: a task run by a team's own toolkit, or by a member's
# ---------------------------------------------------------------------------


def _team(tools, where: str, tool_name: str, arguments: dict):
    from agno.agent import Agent
    from agno.team import Team
    from tests.unit.tools.test_mcp_pause import CallOnceModel

    on_member = where == "member"
    member = Agent(
        id="worker",
        name="Worker",
        model=CallOnceModel(tool_name if on_member else None, arguments),
        tools=[tools] if on_member else [],
        telemetry=False,
    )
    delegate = ("delegate_task_to_member", {"member_id": "worker", "task": "go"})
    return Team(
        id="task-team",
        members=[member],
        model=CallOnceModel(*delegate) if on_member else CallOnceModel(tool_name, arguments),
        tools=[] if on_member else [tools],
        telemetry=False,
    )


@requires_fastmcp_tasks
@pytest.mark.asyncio
@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_team_awaits_a_task_and_its_question_is_answered_by_the_handler(server, where):
    command, _ = server
    asked = []

    async def handler(message, response_type, params, context, run_context):
        asked.append(run_context)
        return {"name": "Agno"}

    async with MCPTools(command=command, enable_tasks=True, elicitation_handler=handler) as tools:
        team = _team(tools, where, "ask_name", {})
        run = await team.arun("say hello")
    results = [str(t.result) for t in run.tools or [] if t.tool_name == "ask_name"] + [
        str(t.result) for member in run.member_responses or [] for t in member.tools or [] if t.tool_name == "ask_name"
    ]
    assert results == ["hello Agno"]
    # The handler gets the run that made the call: the team's, or the member's
    [run_context] = asked
    expected = run.run_id if where == "team" else run.member_responses[0].run_id
    assert run_context.run_id == expected


@requires_fastmcp_tasks
@pytest.mark.asyncio
async def test_cancelling_a_team_run_cancels_its_members_task_on_the_server(server):
    command, mark = server
    async with MCPTools(command=command, enable_tasks=True) as tools:
        team = _team(tools, "member", "slow", {"seconds": 30})
        run_ids: list = []

        async def run_team() -> None:
            async for event in team.arun("sleep", stream=True, stream_events=True):
                if getattr(event, "run_id", None) and not run_ids:
                    run_ids.append(event.run_id)

        running = asyncio.ensure_future(run_team())
        await asyncio.sleep(2)
        assert run_ids
        # The team's cancel reaches its members' runs, and so the task the member is waiting on
        await team.acancel_run(run_ids[0])
        await asyncio.wait_for(asyncio.gather(running, return_exceptions=True), 15)
        assert await _wait_for_mark(mark) == "cancelled"
