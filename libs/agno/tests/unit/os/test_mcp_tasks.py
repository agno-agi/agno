"""AgentOS runs an agent as an MCP task: the call returns a task id, and any worker reports on the run."""

import asyncio
from types import SimpleNamespace
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable, Iterator, Optional

import pytest

pytest.importorskip("fastmcp")
pytest.importorskip("fastmcp_tasks")

from fastmcp import Client  # noqa: E402
from fastmcp_tasks import ToolTask, call_tool_task  # noqa: E402

from agno.agent import Agent  # noqa: E402
from agno.db.base import ComponentType  # noqa: E402
from agno.db.sqlite import SqliteDb  # noqa: E402
from agno.job_queue.config import QueueConfig  # noqa: E402
from agno.job_queue.store import InMemoryQueueStore  # noqa: E402
from agno.metrics import MessageMetrics  # noqa: E402
from agno.models.base import Model  # noqa: E402
from agno.models.response import ModelResponse  # noqa: E402
from agno.os import AgentOS  # noqa: E402
from agno.os.config import MCPConfig  # noqa: E402
from agno.os.job_queue import QueueWorker, set_active_queue_worker  # noqa: E402
from agno.os.mcp import build_mcp_server  # noqa: E402
from agno.os.mcp_tasks import TaskHandle  # noqa: E402
from agno.run.base import RunStatus  # noqa: E402
from agno.tools.decorator import tool  # noqa: E402


class WaitingModel(Model):
    """An offline model that answers once ``release`` is set, so a test can see the run working."""

    def __init__(self, release: Optional[asyncio.Event] = None):
        super().__init__(id="waiting", name="waiting", provider="test")
        self.release = release

    async def _answer(self, messages: Any) -> ModelResponse:
        if self.release is not None:
            await self.release.wait()
        user = next((m for m in reversed(messages or []) if getattr(m, "role", None) == "user"), None)
        return ModelResponse(role="assistant", content=f"answer to {user.content}", response_usage=MessageMetrics())

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        raise NotImplementedError

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return await self._answer(kwargs.get("messages"))

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        raise NotImplementedError

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield await self._answer(kwargs.get("messages"))

    def parse_args(self, *args: Any, **kwargs: Any) -> dict:
        return {}

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def _worker(db: Any, release: Optional[asyncio.Event] = None, enable_tasks: bool = True) -> AgentOS:
    """One AgentOS worker: its own agent instance and MCP server, the shared database."""
    agent = Agent(id="writer", model=WaitingModel(release), db=db, telemetry=False)
    return AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, enable_tasks=enable_tasks), telemetry=False)


class PlainClient(Client):
    """A client without the tasks extension, which importing fastmcp_tasks adds to every Client."""

    _auto_internal_extensions = False


@pytest.fixture
def started_tasks(monkeypatch) -> list:
    """The runs a tool call started as tasks."""
    from agno.os import mcp_tasks

    started: list = []
    start = mcp_tasks.start_run_task

    async def recording_start(*args: Any, **kwargs: Any) -> Any:
        created = await start(*args, **kwargs)
        started.append(created)
        return created

    monkeypatch.setattr(mcp_tasks, "start_run_task", recording_start)
    return started


def _text(result: Any) -> str:
    return result.content[0].text


async def _wait_for(task: ToolTask, status: str, timeout: float = 5.0) -> Any:
    async def poll() -> Any:
        while True:
            current = await task.status()
            if current.status == status:
                return current
            await asyncio.sleep(0.05)

    return await asyncio.wait_for(poll(), timeout)


@pytest.fixture
def db(tmp_path):
    return SqliteDb(db_file=str(tmp_path / "runs.db"))


async def test_a_task_started_on_one_worker_is_followed_on_another(db):
    release = asyncio.Event()
    worker_a, worker_b = _worker(db, release), _worker(db)
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
            started = await call_tool_task(client_a, "run_agent", {"agent_id": "writer", "message": "hello"})
            followed = ToolTask(client_b, "run_agent", started.create_result)

            assert (await followed.status()).status == "working"
            release.set()
            await _wait_for(followed, "completed")
            assert "answer to hello" in _text(await followed.result())


async def test_a_queued_task_runs_on_whichever_worker_claims_it(db):
    store = InMemoryQueueStore()
    worker_a, worker_b = _worker(db), _worker(db)

    def resolver(agent_os: AgentOS) -> Any:
        return lambda component_type, component_id, scope=None: agent_os.agents[0]

    queue_a = QueueWorker(store, resolver(worker_a), QueueConfig(durable=True), worker_id="a")
    queue_b = QueueWorker(store, resolver(worker_b), QueueConfig(durable=True), worker_id="b")
    set_active_queue_worker(queue_a)
    try:
        async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
            async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
                started = await call_tool_task(client_a, "run_agent", {"agent_id": "writer", "message": "queued"})
                followed = ToolTask(client_b, "run_agent", started.create_result)

                # Accepted as a ticket, and nothing runs it until a worker claims it
                [job] = store._jobs.values()
                assert job["status"] == "queued"
                assert (await followed.status()).status == "working"

                # Worker B claims the ticket worker A accepted, and runs it
                queue_b._running = True
                await queue_b._claim_burst()
                await asyncio.gather(*queue_b._in_flight.values())

                await _wait_for(followed, "completed")
                assert "answer to queued" in _text(await followed.result())
    finally:
        set_active_queue_worker(None)


async def test_cancel_on_another_worker_stops_the_run(db):
    release = asyncio.Event()
    worker_a, worker_b = _worker(db, release), _worker(db)
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
            started = await call_tool_task(client_a, "run_agent", {"agent_id": "writer", "message": "stop me"})
            followed = ToolTask(client_b, "run_agent", started.create_result)
            await _wait_for(followed, "working")

            await followed.cancel()
            release.set()
            await _wait_for(followed, "cancelled")
            handle = TaskHandle.decode(started.task_id)
            run = await worker_b.agents[0].aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
            assert run.status == RunStatus.cancelled


async def test_a_finished_task_keeps_its_result_after_cancel(db):
    worker = _worker(db)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        task = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "done"})
        await _wait_for(task, "completed")
        await task.cancel()
        assert (await task.status()).status == "completed"


async def test_a_client_that_does_not_ask_for_a_task_gets_the_answer(db, started_tasks):
    worker = _worker(db)
    async with PlainClient(build_mcp_server(worker), mode="auto") as client:
        result = await client.call_tool("run_agent", {"agent_id": "writer", "message": "inline"})
    assert "answer to inline" in _text(result)
    assert started_tasks == []


async def test_a_tasks_client_making_a_plain_call_gets_the_answer_through_the_task(db, started_tasks):
    # fastmcp's tasks client polls the task to its end, so call_tool reads as an ordinary call
    worker = _worker(db)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        result = await client.call_tool("run_agent", {"agent_id": "writer", "message": "polled"})
    assert "answer to polled" in _text(result)
    assert len(started_tasks) == 1


async def test_tasks_are_off_unless_enabled(db, started_tasks):
    worker = _worker(db, enable_tasks=False)
    server = build_mcp_server(worker)
    assert not (await server.get_tool("run_agent")).task_config.supports_tasks()
    assert (await build_mcp_server(_worker(db)).get_tool("run_agent")).task_config.mode == "optional"
    async with Client(server, mode="auto") as client:
        result = await client.call_tool("run_agent", {"agent_id": "writer", "message": "inline"})
    assert "answer to inline" in _text(result)
    assert started_tasks == []


async def test_an_agent_without_storage_answers_inline(started_tasks):
    agent = Agent(id="writer", model=WaitingModel(), telemetry=False)
    worker = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        result = await client.call_tool("run_agent", {"agent_id": "writer", "message": "unstored"})
    assert "answer to unstored" in _text(result)
    # Asked for a task, but no later tasks/get could read an unstored run
    assert started_tasks == [None]


async def test_an_unknown_or_malformed_task_id_is_not_found(db):
    from fastmcp_tasks.client import _send_get
    from mcp.shared.exceptions import MCPError

    worker = _worker(db)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        for task_id in ("not-a-task", TaskHandle(ComponentType.AGENT, "writer", "s1", "missing").encode()):
            with pytest.raises(MCPError, match="not found"):
                await _send_get(client.session, task_id)


async def test_a_task_that_cannot_be_read_is_an_internal_error_not_missing(db, monkeypatch):
    from fastmcp_tasks.client import _send_get
    from mcp.shared.exceptions import MCPError
    from mcp_types import INTERNAL_ERROR

    import agno.os.mcp as os_mcp

    worker = _worker(db)
    task_id = TaskHandle(ComponentType.AGENT, "writer", "s1", "r1").encode()

    async def database_down(*args, **kwargs):
        raise ConnectionError("database is down")

    monkeypatch.setattr(os_mcp, "_resolve_run_component", database_down)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        with pytest.raises(MCPError) as raised:
            await _send_get(client.session, task_id)
    # A live task is not reported missing during a blip: the client can retry it
    assert raised.value.error.code == INTERNAL_ERROR and "not found" not in str(raised.value)


async def test_a_poll_reads_the_stored_run_once(db, monkeypatch):
    from fastmcp_tasks.client import _send_get

    from agno.agents import _hitl

    release = asyncio.Event()
    worker = _worker(db, release)
    reads: list = []
    real_db_call = _hitl.db_call

    async def counting_db_call(database, name, *args, **kwargs):
        if name == "get_run":
            reads.append(args[0])
        return await real_db_call(database, name, *args, **kwargs)

    async with Client(build_mcp_server(worker), mode="auto") as client:
        started = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "poll me"})
        await _wait_for(started, "working")
        monkeypatch.setattr(_hitl, "db_call", counting_db_call)
        assert (await _send_get(client.session, started.task_id)).status == "working"
        monkeypatch.setattr(_hitl, "db_call", real_db_call)
        release.set()
        await _wait_for(started, "completed")
    # The update time and the continuation claim come from the same read
    assert reads == [TaskHandle.decode(started.task_id).run_id]


async def test_a_poll_is_not_audited_but_an_answer_is(db, monkeypatch):
    import agno.os.mcp as os_mcp

    checks: list = []

    async def recording_scopes(method, path, *, check_only=False):
        checks.append((method, path.rsplit("/", 1)[-1], check_only))
        return True

    monkeypatch.setattr(os_mcp, "_require_tool_scopes", recording_scopes)
    worker = _hitl_worker(db)
    async with Client(build_mcp_server(worker), mode="auto", elicitation_handler=_approve) as client:
        started = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "clean up"})
        await _wait_for(started, "input_required")
        assert "done: deleted a.txt" in _text(await started.result())
    task_checks = [(method, check_only) for method, last, check_only in checks if method == "GET" or last == "continue"]
    # Polls ask without writing an audit row; the answer is checked and audited
    assert ("GET", True) in task_checks and ("GET", False) not in task_checks
    assert ("POST", False) in task_checks


@pytest.mark.parametrize("durable", [False, True])
def test_tasks_without_a_durable_queue_warn_that_they_do_not_survive_a_restart(db, monkeypatch, durable):
    import agno.utils.log as agno_log

    warnings: list = []
    monkeypatch.setattr(agno_log, "log_warning", lambda message, *args, **kwargs: warnings.append(message))
    worker = _worker(db)
    if durable:
        worker.queue = QueueConfig(durable=True)
    build_mcp_server(worker)
    warned = [message for message in warnings if "durable queue" in message]
    assert bool(warned) is not durable


async def test_a_task_run_starts_outside_the_tool_call_trace(db, monkeypatch):
    import contextvars
    from contextlib import contextmanager

    import agno.os.mcp as os_mcp

    detached = contextvars.ContextVar("detached", default=False)
    started_detached: list = []

    @contextmanager
    def recording_detach():
        token = detached.set(True)
        try:
            yield
        finally:
            detached.reset(token)

    real_arun = Agent.arun

    def recording_arun(self, *args, **kwargs):
        if kwargs.get("background"):
            started_detached.append(detached.get())
        return real_arun(self, *args, **kwargs)

    monkeypatch.setattr(os_mcp, "_detached_trace_context", recording_detach)
    monkeypatch.setattr(Agent, "arun", recording_arun)
    async with Client(build_mcp_server(_worker(db)), mode="auto") as client:
        task = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "traced"})
        await _wait_for(task, "completed")
    # The background run copies the context it starts in: it starts detached from the tool-call span
    assert started_detached == [True]


def test_task_handles_round_trip():
    import base64
    import json

    for component_type, segment in ((ComponentType.AGENT, "agents"), (ComponentType.TEAM, "teams")):
        handle = TaskHandle(component_type, "id/with:odd chars", "session", "run")
        assert TaskHandle.decode(handle.encode()) == handle
        # An id names its component by REST path segment, as ids handed out before the enum do
        encoded = handle.encode()
        assert json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))["type"] == segment


@pytest.mark.parametrize(
    "decoded",
    [
        "[]",
        '["agents"]',
        '"text"',
        "1",
        "null",
        '{"v": 1}',
        '{"v": 1, "type": "agents", "id": 1}',
        "not json",
        # Only agent, team and workflow runs are tasks
        '{"v": 1, "type": "knowledge", "id": "k", "session": "s", "run": "r"}',
    ],
)
def test_any_other_task_id_is_not_found(decoded):
    import base64

    from mcp.shared.exceptions import MCPError

    task_id = base64.urlsafe_b64encode(decoded.encode()).decode().rstrip("=")
    with pytest.raises(MCPError, match="not found"):
        TaskHandle.decode(task_id)


# ---------------------------------------------------------------------------
# A paused run asks through its task (input_required) and tasks/update answers
# ---------------------------------------------------------------------------

DELETED: list = []


@tool(requires_confirmation=True)
def delete_file(path: str) -> str:
    """Delete a file.

    Args:
        path (str): The file to delete.
    """
    DELETED.append(path)
    return f"deleted {path}"


class ScriptedModel(Model):
    """An offline model that calls delete_file once, then answers with the tool's result."""

    def __init__(self):
        super().__init__(id="scripted", name="scripted", provider="test")

    def _next(self, messages: Any) -> ModelResponse:
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        last_tool = next((m for m in reversed(messages or []) if getattr(m, "role", None) == "tool"), None)
        if last_tool is None:
            response.tool_calls = [
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "delete_file", "arguments": '{"path": "a.txt"}'},
                }
            ]
        else:
            response.content = f"done: {last_tool.content}"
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
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


@pytest.fixture(autouse=True)
def _clear_deleted():
    DELETED.clear()


def _hitl_worker(db: Any) -> AgentOS:
    agent = Agent(id="writer", model=ScriptedModel(), tools=[delete_file], db=db, telemetry=False)
    return AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)


async def _approve(message, response_type, params, context):
    return {"confirm": True}


async def test_a_paused_run_asks_through_its_task_and_continues_on_another_worker(db):
    worker_a, worker_b = _hitl_worker(db), _hitl_worker(db)
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto", elicitation_handler=_approve) as client_b:
            started = await call_tool_task(client_a, "run_agent", {"agent_id": "writer", "message": "clean up"})
            followed = ToolTask(client_b, "run_agent", started.create_result)

            asking = await _wait_for(followed, "input_required")
            [question] = asking.input_requests.values()
            assert 'Allow delete_file to run with {"path": "a.txt"}?' in str(question)

            # result() answers through worker B's elicitation handler, then waits for the end
            assert "done: deleted a.txt" in _text(await followed.result())
    assert DELETED == ["a.txt"]


class AnswersWhenReleasedModel(ScriptedModel):
    """A scripted model that holds the continuation after the tool ran, until ``release`` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.release = asyncio.Event()

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        if any(getattr(m, "role", None) == "tool" for m in kwargs.get("messages") or []):
            await self.release.wait()
        return await super().ainvoke(*args, **kwargs)


async def test_an_answered_task_reports_working_while_this_worker_continues_it(db):
    from fastmcp_tasks.client import _send_update

    model = AnswersWhenReleasedModel()
    agent = Agent(id="writer", model=model, tools=[delete_file], db=db, telemetry=False)
    worker = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        started = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "clean up"})
        asking = await _wait_for(started, "input_required")
        [key] = asking.input_requests
        await _send_update(client.session, started.task_id, {key: {"action": "accept", "content": {"confirm": True}}})

        # Stored as paused until the continuation saves it, yet the task does not ask again
        handle = TaskHandle.decode(started.task_id)
        stored = await agent.aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
        assert stored.status == RunStatus.paused
        assert (await started.status()).status == "working"

        model.release.set()
        await _wait_for(started, "completed")
    assert DELETED == ["a.txt"]


async def test_an_answer_whose_continuation_fails_before_taking_it_is_reported(db, monkeypatch):
    from fastmcp_tasks.client import _send_update
    from mcp.shared.exceptions import MCPError

    from agno.os.services import runs as run_service

    worker = _hitl_worker(db)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        started = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "clean up"})
        asking = await _wait_for(started, "input_required")
        [key] = asking.input_requests
        answer = {key: {"action": "accept", "content": {"confirm": True}}}

        # The continuation's read of the stored pause fails, as a database error would
        async def database_down(*args: Any, **kwargs: Any) -> None:
            raise ConnectionError("database is down")

        monkeypatch.setattr(run_service, "_refuse_a_replayed_answer", database_down)
        with pytest.raises(MCPError, match="could not take this answer; retry it"):
            await _send_update(client.session, started.task_id, answer)
        # Not acknowledged, and not applied: the task still asks
        assert (await started.status()).status == "input_required"
        assert DELETED == []

        # Once the database is back, the same answer is taken
        monkeypatch.undo()
        await _send_update(client.session, started.task_id, answer)
        await _wait_for(started, "completed")
    assert DELETED == ["a.txt"]


async def test_a_retry_shares_the_failure_of_the_answer_it_waited_on(db, monkeypatch):
    from fastmcp_tasks.client import _send_update
    from mcp.shared.exceptions import MCPError

    from agno.os.services import runs as run_service

    worker = _hitl_worker(db)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        started = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "clean up"})
        asking = await _wait_for(started, "input_required")
        [key] = asking.input_requests
        answer = {key: {"action": "accept", "content": {"confirm": True}}}

        # The first answer's read of the stored pause is slow, then fails as a database error would
        reading, fail = asyncio.Event(), asyncio.Event()

        async def database_down(*args: Any, **kwargs: Any) -> None:
            reading.set()
            await fail.wait()
            raise ConnectionError("database is down")

        monkeypatch.setattr(run_service, "_refuse_a_replayed_answer", database_down)
        first = asyncio.ensure_future(_send_update(client.session, started.task_id, answer))
        await asyncio.wait_for(reading.wait(), 5)
        # A retry while the first is in flight waits for its outcome instead of acknowledging at once
        retry = asyncio.ensure_future(_send_update(client.session, started.task_id, answer))
        await asyncio.sleep(0.2)
        assert not retry.done()
        fail.set()
        outcomes = await asyncio.gather(first, retry, return_exceptions=True)
        assert all(isinstance(o, MCPError) and "retry it" in str(o) for o in outcomes), outcomes
        # Neither was acknowledged, nothing ran, and the task still asks
        assert (await started.status()).status == "input_required"
    assert DELETED == []


async def _answer_twice(client: Client, task_id: str, key: str) -> None:
    from fastmcp_tasks.client import _send_update

    answer = {key: {"action": "accept", "content": {"confirm": True}}}
    await asyncio.gather(_send_update(client.session, task_id, answer), _send_update(client.session, task_id, answer))


async def test_the_same_answer_twice_continues_the_run_once(db):
    worker_a, worker_b = _hitl_worker(db), _hitl_worker(db)
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
            started = await call_tool_task(client_a, "run_agent", {"agent_id": "writer", "message": "clean up"})
            asking = await _wait_for(started, "input_required")
            [key] = asking.input_requests

            # One answer through each worker, at the same time: one claim wins
            from fastmcp_tasks.client import _send_update

            answer = {key: {"action": "accept", "content": {"confirm": True}}}
            await asyncio.gather(
                _send_update(client_a.session, started.task_id, answer),
                _send_update(client_b.session, started.task_id, answer),
            )
            await _wait_for(started, "completed")
            # A late repeat of the answer changes nothing
            await _answer_twice(client_b, started.task_id, key)
    assert DELETED == ["a.txt"]


ORDERED: list = []


@tool(requires_user_input=True, user_input_fields=["quantity"])
def place_order(item: str, quantity: Optional[int] = None) -> str:
    """Place an order.

    Args:
        item (str): What to order.
        quantity (int): How many, supplied by the person.
    """
    ORDERED.append(f"{quantity} x {item}")
    return f"ordered {quantity} x {item}"


class OrderModel(ScriptedModel):
    def _next(self, messages: Any) -> ModelResponse:
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        last_tool = next((m for m in reversed(messages or []) if getattr(m, "role", None) == "tool"), None)
        if last_tool is None:
            response.tool_calls = [
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "place_order", "arguments": '{"item": "tea"}'},
                }
            ]
        else:
            response.content = f"done: {last_tool.content}"
        return response


@pytest.mark.parametrize("question", ["confirmation", "form"])
@pytest.mark.parametrize("reply", ["decline", "cancel"])
async def test_a_declined_or_dismissed_question_is_asked_once_and_the_call_returns(db, question, reply):
    from fastmcp.client.elicitation import ElicitResult

    ORDERED.clear()
    if question == "form":
        agent = Agent(id="writer", model=OrderModel(), tools=[place_order], db=db, telemetry=False)
        worker = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)
    else:
        worker = _hitl_worker(db)
    asked = []

    async def handler(message, response_type, params, context):
        asked.append(message)
        return ElicitResult(action=reply)

    async with Client(build_mcp_server(worker), mode="auto", elicitation_handler=handler) as client:
        task = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "go"})
        # A task left paused would ask again at every poll: the reply ends the question instead
        result = await asyncio.wait_for(task.result(), 10)
    assert len(asked) == 1
    # The tool does not run, the model is told, and the run completes
    assert DELETED == [] and ORDERED == []
    assert "done:" in _text(result)


@pytest.mark.parametrize(
    "responses,reason",
    [
        ({}, "is not answered"),
        (
            {"unknown": {"action": "accept", "content": {"confirm": True}}},
            "'unknown' is not one of this task's questions",
        ),
        ("bad action", "is not an accept, decline or cancel reply"),
    ],
)
async def test_an_update_that_cannot_be_used_is_an_error(db, responses, reason):
    from fastmcp_tasks.client import _send_update
    from mcp.shared.exceptions import MCPError

    worker = _hitl_worker(db)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        started = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "clean up"})
        asking = await _wait_for(started, "input_required")
        [key] = asking.input_requests
        if responses == "bad action":
            responses = {key: {"action": "banana"}}
        with pytest.raises(MCPError, match=reason):
            await _send_update(client.session, started.task_id, responses)
        # Nothing was applied: the task still asks the same question
        again = await started.status()
        assert again.status == "input_required" and list(again.input_requests) == [key]
    assert DELETED == []


async def test_a_queued_paused_run_continues_through_its_ticket(db):
    from fastmcp_tasks.client import _send_update

    store = InMemoryQueueStore()
    worker_a, worker_b = _hitl_worker(db), _hitl_worker(db)
    queue_b = QueueWorker(store, lambda *a, **k: worker_b.agents[0], QueueConfig(durable=True), worker_id="b")
    queue_b._running = True

    async def drain() -> None:
        await queue_b._claim_burst()
        await asyncio.gather(*queue_b._in_flight.values())

    set_active_queue_worker(queue_b)
    try:
        async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
            async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
                started = await call_tool_task(client_a, "run_agent", {"agent_id": "writer", "message": "clean up"})
                await drain()  # runs to the pause; the ticket parks as paused
                followed = ToolTask(client_b, "run_agent", started.create_result)
                asking = await _wait_for(followed, "input_required")
                [key] = asking.input_requests
                assert store._jobs[TaskHandle.decode(started.task_id).run_id]["status"] == "paused"

                answer = {key: {"action": "accept", "content": {"confirm": True}}}
                await _send_update(client_b.session, started.task_id, answer)
                await _send_update(client_a.session, started.task_id, answer)  # attaches, runs nothing
                # Accepted on the ticket: the task stops asking before any worker claims it
                assert (await followed.status()).status == "working"

                await drain()
                await _wait_for(followed, "completed")
                assert "done: deleted a.txt" in _text(await followed.result())
    finally:
        set_active_queue_worker(None)
    assert DELETED == ["a.txt"]


async def test_an_answer_the_queue_cannot_take_is_refused_and_the_run_keeps_asking(db, monkeypatch):
    from fastmcp_tasks.client import _send_update
    from mcp.shared.exceptions import MCPError

    import agno.os.job_queue as job_queue

    store = InMemoryQueueStore()
    worker = _hitl_worker(db)
    queue = QueueWorker(store, lambda *a, **k: worker.agents[0], QueueConfig(durable=True), worker_id="w")
    queue._running = True
    set_active_queue_worker(queue)
    try:
        async with Client(build_mcp_server(worker), mode="auto") as client:
            started = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "clean up"})
            await queue._claim_burst()
            await asyncio.gather(*queue._in_flight.values())
            asking = await _wait_for(started, "input_required")
            [key] = asking.input_requests
            run_id = TaskHandle.decode(started.task_id).run_id

            # Since the run started, its agent became one a queue worker cannot rebuild
            monkeypatch.setattr(job_queue, "component_is_queueable", lambda *args, **kwargs: False)
            answer = {key: {"action": "accept", "content": {"confirm": True}}}
            with pytest.raises(MCPError, match="cannot be queued now"):
                await _send_update(client.session, started.task_id, answer)
            # The ticket was not requeued, and the run still asks
            assert store._jobs[run_id]["status"] == "paused"
            assert (await started.status()).status == "input_required"
    finally:
        set_active_queue_worker(None)
    assert DELETED == []


async def test_an_agent_exposed_as_its_own_tool_runs_as_a_task(db, started_tasks):
    agent = Agent(id="writer", model=WaitingModel(), db=db, telemetry=False)
    worker = AgentOS(agents=[agent], mcp=MCPConfig(tools=[agent], enable_tasks=True), telemetry=False)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        task = await call_tool_task(client, "writer", {"message": "exposed"})
        await _wait_for(task, "completed")
        assert "answer to exposed" in _text(await task.result())
    assert len(started_tasks) == 1


async def test_a_built_task_id_cannot_reach_an_agent_the_server_does_not_publish(db):
    from fastmcp_tasks.client import _send_cancel, _send_get, _send_update
    from mcp.shared.exceptions import MCPError

    public = Agent(id="public", model=ScriptedModel(), db=db, telemetry=False)
    private = Agent(id="writer", model=ScriptedModel(), tools=[delete_file], db=db, telemetry=False)
    paused = await private.arun("clean up", session_id="s1")
    assert paused.is_paused
    task_id = TaskHandle(ComponentType.AGENT, "writer", "s1", paused.run_id).encode()
    answer = {paused.active_requirements[0].id: {"action": "accept", "content": {"confirm": True}}}

    # Only "public" is published: the private run is not found, whatever the method
    worker = AgentOS(agents=[public, private], mcp=MCPConfig(tools=[public], enable_tasks=True), telemetry=False)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        for send in (
            lambda: _send_get(client.session, task_id),
            lambda: _send_update(client.session, task_id, answer),
            lambda: _send_cancel(client.session, task_id),
        ):
            with pytest.raises(MCPError, match="not found"):
                await send()
    run = await private.aget_run_output(run_id=paused.run_id, session_id="s1")
    assert run.status == RunStatus.paused and DELETED == []

    # The same id reaches the run once the server publishes its agent
    worker = AgentOS(
        agents=[public, private], mcp=MCPConfig(tools=[public, private], enable_tasks=True), telemetry=False
    )
    async with Client(build_mcp_server(worker), mode="auto") as client:
        assert (await _send_get(client.session, task_id)).status == "input_required"


# ---------------------------------------------------------------------------
# Callers with real tokens: scopes, ownership and the approval gate
# ---------------------------------------------------------------------------

_JWT_SECRET = "test-jwt-secret-of-at-least-32-bytes"
_RUN_AND_READ = ["agents:run", "agents:read"]


def _token(sub: str, scopes: list) -> str:
    import time

    import jwt

    return jwt.encode({"sub": sub, "scopes": scopes, "exp": int(time.time()) + 3600}, _JWT_SECRET, algorithm="HS256")


def _authorized_worker(db: Any, agent: Agent) -> AgentOS:
    from agno.os.authz import Authorization

    return AgentOS(
        agents=[agent],
        db=db,
        mcp=MCPConfig(default_tools=True, enable_tasks=True),
        authorization=Authorization(verification_keys=[_JWT_SECRET], algorithm="HS256"),
        user_isolation=True,
        telemetry=False,
    )


@asynccontextmanager
async def _serving(agent_os: AgentOS) -> AsyncIterator[Callable[[str], Client]]:
    """The app served in process; yields a function making an MCP client for a token's bearer."""
    import httpx
    from fastmcp.client.transports import StreamableHttpTransport

    app = agent_os.get_app()

    def http_client(headers: Any = None, timeout: Any = None, auth: Any = None, **kwargs: Any) -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=app)
        return httpx.AsyncClient(
            transport=transport, base_url="http://localhost", headers=headers, timeout=timeout, auth=auth
        )

    def client_for(token: str, **kwargs: Any) -> Client:
        transport = StreamableHttpTransport(
            "http://localhost/mcp", headers={"Authorization": f"Bearer {token}"}, httpx_client_factory=http_client
        )
        return Client(transport, mode="auto", **kwargs)

    async with app.router.lifespan_context(app):
        yield client_for


async def test_a_caller_who_cannot_read_runs_gets_the_answer_inline(db, started_tasks):
    # A task is handed out only to a caller who may poll it: tasks/get reads the run, as REST does
    async with _serving(_authorized_worker(db, Agent(id="writer", model=WaitingModel(), db=db))) as client_for:
        async with client_for(_token("alice", ["agents:run"])) as client:
            result = await client.call_tool("run_agent", {"agent_id": "writer", "message": "run only"})
            assert "answer to run only" in _text(result)
        assert started_tasks == []
        async with client_for(_token("alice", _RUN_AND_READ)) as client:
            task = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "run and read"})
            await _wait_for(task, "completed")
        assert len(started_tasks) == 1


async def test_another_user_cannot_reach_a_task(db):
    from fastmcp_tasks.client import _send_cancel, _send_get, _send_update
    from mcp.shared.exceptions import MCPError

    agent = Agent(id="writer", model=ScriptedModel(), tools=[delete_file], db=db)
    async with _serving(_authorized_worker(db, agent)) as client_for:
        async with client_for(_token("alice", _RUN_AND_READ)) as alice:
            task = await call_tool_task(alice, "run_agent", {"agent_id": "writer", "message": "clean up"})
            asking = await _wait_for(task, "input_required")
            [key] = asking.input_requests
            # The run belongs to the token's user, whatever user_id an argument names
            handle = TaskHandle.decode(task.task_id)
            stored = await agent.aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
            assert stored.user_id == "alice"

        # Bob holds the same scopes and alice's task id: every tasks method reads as not found
        async with client_for(_token("bob", _RUN_AND_READ)) as bob:
            answer = {key: {"action": "accept", "content": {"confirm": True}}}
            for attempt in (
                _send_get(bob.session, task.task_id),
                _send_update(bob.session, task.task_id, answer),
                _send_cancel(bob.session, task.task_id),
            ):
                with pytest.raises(MCPError, match="not found"):
                    await attempt

        async with client_for(_token("alice", _RUN_AND_READ)) as alice:
            assert (await ToolTask(alice, "run_agent", task.create_result).status()).status == "input_required"
    assert DELETED == []


async def test_an_answer_waits_for_an_admin_approval_the_run_still_needs(db, monkeypatch):
    from fastmcp_tasks.client import _send_update
    from mcp.shared.exceptions import MCPError

    agent = Agent(id="writer", model=ScriptedModel(), tools=[delete_file], db=db)
    async with _serving(_authorized_worker(db, agent)) as client_for:
        async with client_for(_token("alice", _RUN_AND_READ)) as alice:
            task = await call_tool_task(alice, "run_agent", {"agent_id": "writer", "message": "clean up"})
            asking = await _wait_for(task, "input_required")
            [key] = asking.input_requests

            async def awaiting_approval(*args: Any, **kwargs: Any) -> str:
                return "Run is awaiting admin approval"

            # The gate continue_run applies, here reporting a pending approval in storage
            monkeypatch.setattr("agno.os.auth.run_continuation_blocked_reason", awaiting_approval)
            with pytest.raises(MCPError, match="awaiting admin approval"):
                await _send_update(
                    alice.session, task.task_id, {key: {"action": "accept", "content": {"confirm": True}}}
                )
            assert (await task.status()).status == "input_required"
    assert DELETED == []


# ---------------------------------------------------------------------------
# A pause the task cannot ask about
# ---------------------------------------------------------------------------


@tool(external_execution=True)
def send_invoice(customer: str) -> str:
    """Send an invoice. The caller's own system sends it and reports back.

    Args:
        customer (str): Who to invoice.
    """
    return ""


class InvoiceModel(ScriptedModel):
    def _next(self, messages: Any) -> ModelResponse:
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        last_tool = next((m for m in reversed(messages or []) if getattr(m, "role", None) == "tool"), None)
        if last_tool is None:
            response.tool_calls = [
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "send_invoice", "arguments": '{"customer": "acme"}'},
                }
            ]
        else:
            response.content = f"done: {last_tool.content}"
        return response


async def test_a_pause_the_task_cannot_ask_about_keeps_it_working_until_continued(db):
    agent = Agent(id="writer", model=InvoiceModel(), tools=[send_invoice], db=db, telemetry=False)
    worker = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        task = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "invoice acme"})
        handle = TaskHandle.decode(task.task_id)

        async def paused() -> None:
            while (
                await agent.aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
            ).status != RunStatus.paused:
                await asyncio.sleep(0.05)

        await asyncio.wait_for(paused(), 5)
        # Not finished, so never a stale terminal result: it says how to continue the run
        status = await task.status()
        assert status.status == "working"
        message = status.status_message
        for needed in ("continue_run", "agent_id writer", f"run_id {handle.run_id}", f"session_id {handle.session_id}"):
            assert needed in message
        assert "requirements" in message and "its result" in message

        # Continued over MCP exactly as the message says; the task then completes with the run's real result
        run = await agent.aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
        [requirement] = run.active_requirements
        requirement.set_external_execution_result("invoice sent")
        await client.call_tool(
            "continue_run",
            {
                "agent_id": "writer",
                "run_id": handle.run_id,
                "session_id": handle.session_id,
                "requirements": [requirement.to_dict()],
            },
        )
        await _wait_for(task, "completed")
        assert "done: invoice sent" in _text(await task.result())


async def test_a_queued_pause_the_task_cannot_ask_about_points_to_the_rest_route(db):
    from fastmcp.exceptions import ToolError

    agent = Agent(id="writer", model=InvoiceModel(), tools=[send_invoice], db=db, telemetry=False)
    worker = AgentOS(agents=[agent], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)
    store = InMemoryQueueStore()
    queue = QueueWorker(store, lambda *a, **k: worker.agents[0], QueueConfig(durable=True), worker_id="w")
    queue._running = True
    set_active_queue_worker(queue)
    try:
        async with Client(build_mcp_server(worker), mode="auto") as client:
            task = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "invoice acme"})
            await queue._claim_burst()
            await asyncio.gather(*queue._in_flight.values())
            handle = TaskHandle.decode(task.task_id)
            assert store._jobs[handle.run_id]["status"] == "paused"

            status = await task.status()
            assert status.status == "working"
            # The queue owns the continuation: the message names the REST route that requeues it
            message = status.status_message
            assert f"POST /agents/writer/runs/{handle.run_id}/continue" in message and "background=true" in message
            assert "continue_run" not in message

            # As the message says, continue_run cannot continue a queued run
            run = await agent.aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
            [requirement] = run.active_requirements
            requirement.set_external_execution_result("invoice sent")
            arguments = {
                "agent_id": "writer",
                "run_id": handle.run_id,
                "session_id": handle.session_id,
                "requirements": [requirement.to_dict()],
            }
            with pytest.raises(ToolError, match="durable queue"):
                await client.call_tool("continue_run", arguments)
    finally:
        set_active_queue_worker(None)


async def test_polling_an_unchanged_task_keeps_its_last_update_time(db):
    worker = _hitl_worker(db)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        task = await call_tool_task(client, "run_agent", {"agent_id": "writer", "message": "clean up"})
        first = await _wait_for(task, "input_required")
        await asyncio.sleep(1.1)
        again = await task.status()
    # Nothing changed between the two reads, so neither does the time
    assert again.status == "input_required"
    assert again.last_updated_at == first.last_updated_at


# ---------------------------------------------------------------------------
# Teams: run_team runs as a task, and a team's or a member's question asks through it
# ---------------------------------------------------------------------------


def _team_worker(db: Any, release: Optional[asyncio.Event] = None) -> AgentOS:
    """One AgentOS worker serving a team: its own team instance and MCP server, the shared database."""
    from agno.team import Team

    member = Agent(id="helper", name="Helper", model=WaitingModel(), telemetry=False)
    team = Team(id="planner", members=[member], model=WaitingModel(release), db=db, telemetry=False)
    return AgentOS(teams=[team], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)


async def test_a_team_task_is_followed_and_cancelled_on_another_worker(db, started_tasks):
    release = asyncio.Event()
    worker_a, worker_b = _team_worker(db, release), _team_worker(db)
    assert (await build_mcp_server(worker_a).get_tool("run_team")).task_config.mode == "optional"
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
            finished = await call_tool_task(client_a, "run_team", {"team_id": "planner", "message": "plan"})
            followed = ToolTask(client_b, "run_team", finished.create_result)
            assert (await followed.status()).status == "working"
            assert TaskHandle.decode(finished.task_id).component_type == ComponentType.TEAM
            release.set()
            await _wait_for(followed, "completed")
            assert "answer to plan" in _text(await followed.result())

            release.clear()
            stopped = await call_tool_task(client_a, "run_team", {"team_id": "planner", "message": "stop me"})
            followed = ToolTask(client_b, "run_team", stopped.create_result)
            await _wait_for(followed, "working")
            await followed.cancel()
            release.set()
            await _wait_for(followed, "cancelled")
    assert len(started_tasks) == 2


class DelegateModel(ScriptedModel):
    """A team lead that delegates to its helper once, then answers with the member's result."""

    def _next(self, messages: Any) -> ModelResponse:
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        last_tool = next((m for m in reversed(messages or []) if getattr(m, "role", None) == "tool"), None)
        if last_tool is None:
            arguments = '{"member_id": "helper", "task": "clean up"}'
            response.tool_calls = [
                {
                    "id": "lead-1",
                    "type": "function",
                    "function": {"name": "delegate_task_to_member", "arguments": arguments},
                }
            ]
        else:
            response.content = f"done: {last_tool.content}"
        return response


def _hitl_team_worker(db: Any, where: str) -> AgentOS:
    """A team whose own tool, or whose member's tool, asks for a confirmation."""
    from agno.team import Team

    on_member = where == "member"
    member = Agent(
        id="helper",
        name="Helper",
        model=ScriptedModel() if on_member else WaitingModel(),
        tools=[delete_file] if on_member else [],
        telemetry=False,
    )
    team = Team(
        id="planner",
        members=[member],
        model=DelegateModel() if on_member else ScriptedModel(),
        tools=[] if on_member else [delete_file],
        db=db,
        telemetry=False,
    )
    return AgentOS(teams=[team], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)


@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_paused_team_asks_through_its_task_and_continues_on_another_worker(db, where):
    worker_a, worker_b = _hitl_team_worker(db, where), _hitl_team_worker(db, where)
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto", elicitation_handler=_approve) as client_b:
            started = await call_tool_task(client_a, "run_team", {"team_id": "planner", "message": "clean up"})
            followed = ToolTask(client_b, "run_team", started.create_result)

            asking = await _wait_for(followed, "input_required")
            [question] = asking.input_requests.values()
            asker = "Helper: " if where == "member" else ""
            assert f'{asker}Allow delete_file to run with {{"path": "a.txt"}}?' in str(question)

            # result() answers through worker B's elicitation handler, then waits for the end
            assert "deleted a.txt" in _text(await followed.result())
    assert DELETED == ["a.txt"]


@pytest.mark.parametrize("where", ["team", "member"])
async def test_a_queued_paused_team_continues_through_its_ticket(db, where):
    from fastmcp_tasks.client import _send_update

    store = InMemoryQueueStore()
    worker_a, worker_b = _hitl_team_worker(db, where), _hitl_team_worker(db, where)
    queue_b = QueueWorker(store, lambda *a, **k: worker_b.teams[0], QueueConfig(durable=True), worker_id="b")
    queue_b._running = True

    async def drain() -> None:
        await queue_b._claim_burst()
        await asyncio.gather(*queue_b._in_flight.values())

    set_active_queue_worker(queue_b)
    try:
        async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
            async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
                started = await call_tool_task(client_a, "run_team", {"team_id": "planner", "message": "clean up"})
                run_id = TaskHandle.decode(started.task_id).run_id
                assert store._jobs[run_id]["component_type"] == "team"
                await drain()  # runs to the pause; the ticket parks as paused
                followed = ToolTask(client_b, "run_team", started.create_result)
                asking = await _wait_for(followed, "input_required")
                [key] = asking.input_requests
                assert store._jobs[run_id]["status"] == "paused"

                answer = {key: {"action": "accept", "content": {"confirm": True}}}
                await _send_update(client_b.session, started.task_id, answer)
                await _send_update(client_a.session, started.task_id, answer)  # attaches, runs nothing
                # Accepted on the ticket: the task stops asking before any worker claims it
                assert (await followed.status()).status == "working"

                await drain()
                await _wait_for(followed, "completed")
                assert "deleted a.txt" in _text(await followed.result())
    finally:
        set_active_queue_worker(None)
    assert DELETED == ["a.txt"]


async def test_a_team_exposed_as_its_own_tool_runs_as_a_task(db, started_tasks):
    from agno.team import Team

    team = Team(
        id="planner",
        members=[Agent(id="helper", model=WaitingModel(), telemetry=False)],
        model=WaitingModel(),
        db=db,
        telemetry=False,
    )
    worker = AgentOS(teams=[team], mcp=MCPConfig(tools=[team], enable_tasks=True), telemetry=False)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        task = await call_tool_task(client, "planner", {"message": "exposed"})
        await _wait_for(task, "completed")
        assert "answer to exposed" in _text(await task.result())
    assert len(started_tasks) == 1


def test_a_team_task_that_cannot_ask_points_to_the_team_routes():
    from agno.os.mcp_tasks import _handed_off_message

    handle = TaskHandle(ComponentType.TEAM, "planner", "s1", "r1")
    queued = _handed_off_message(handle, on_queue=True)
    assert "POST /teams/planner/runs/r1/continue" in queued and "requirements holding the resolved" in queued
    inline = _handed_off_message(handle, on_queue=False)
    assert "continue_run with team_id planner" in inline


# ---------------------------------------------------------------------------
# Workflows: run_workflow runs as a task, and a step's or an agent's question asks through it
# ---------------------------------------------------------------------------


def _waiting_step(release: Optional[asyncio.Event]) -> Any:
    from agno.workflow.types import StepInput, StepOutput

    async def write(step_input: StepInput) -> StepOutput:
        if release is not None:
            await release.wait()
        return StepOutput(content=f"answer to {step_input.input}")

    return write


def _workflow_worker(db: Any, release: Optional[asyncio.Event] = None, pause: Optional[str] = None) -> AgentOS:
    """One AgentOS worker serving a workflow: its own workflow instance and MCP server, the shared database.

    ``pause`` makes the workflow ask first: a step confirmation, or an agent's tool confirmation inside a step.
    """
    from agno.workflow import Step, Workflow
    from agno.workflow.types import HumanReview, UserInputField

    if pause == "step":
        review = HumanReview(requires_confirmation=True)
        steps = [Step(name="deploy", executor=_waiting_step(None), human_review=review)]
    elif pause == "input":
        review = HumanReview(
            requires_user_input=True,
            user_input_message="Which version?",
            user_input_schema=[UserInputField(name="version", field_type="str")],
        )
        steps = [Step(name="release", executor=_waiting_step(None), human_review=review)]
    elif pause == "executor":
        helper = Agent(id="helper", name="Helper", model=ScriptedModel(), tools=[delete_file], telemetry=False)
        steps = [Step(name="clean", agent=helper)]
    else:
        steps = [Step(name="write", executor=_waiting_step(release))]
    workflow = Workflow(id="pipeline", name="Pipeline", steps=steps, db=db, telemetry=False)
    return AgentOS(workflows=[workflow], mcp=MCPConfig(default_tools=True, enable_tasks=True), telemetry=False)


async def test_a_workflow_task_is_followed_on_another_worker(db, started_tasks):
    release = asyncio.Event()
    worker_a, worker_b = _workflow_worker(db, release), _workflow_worker(db)
    assert (await build_mcp_server(worker_a).get_tool("run_workflow")).task_config.mode == "optional"
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
            started = await call_tool_task(client_a, "run_workflow", {"workflow_id": "pipeline", "message": "report"})
            followed = ToolTask(client_b, "run_workflow", started.create_result)
            assert (await followed.status()).status == "working"
            assert TaskHandle.decode(started.task_id).component_type == ComponentType.WORKFLOW
            release.set()
            await _wait_for(followed, "completed")
            assert "answer to report" in _text(await followed.result())
    assert len(started_tasks) == 1


async def test_a_workflow_task_is_cancelled(db):
    release = asyncio.Event()
    worker = _workflow_worker(db, release)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        started = await call_tool_task(client, "run_workflow", {"workflow_id": "pipeline", "message": "stop me"})
        await _wait_for(started, "working")
        await started.cancel()
        release.set()
        await _wait_for(started, "cancelled")


@pytest.mark.parametrize(
    "pause, question",
    [("step", "Run the step deploy?"), ("executor", 'clean: Allow delete_file to run with {"path": "a.txt"}?')],
)
async def test_a_paused_workflow_asks_through_its_task_and_continues_on_another_worker(db, pause, question):
    worker_a, worker_b = _workflow_worker(db, pause=pause), _workflow_worker(db, pause=pause)
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        async with Client(build_mcp_server(worker_b), mode="auto", elicitation_handler=_approve) as client_b:
            started = await call_tool_task(client_a, "run_workflow", {"workflow_id": "pipeline", "message": "go"})
            followed = ToolTask(client_b, "run_workflow", started.create_result)

            asking = await _wait_for(followed, "input_required")
            [asked] = asking.input_requests.values()
            assert question in str(asked)

            # result() answers through worker B's elicitation handler, then waits for the end
            await followed.result()
            await _wait_for(followed, "completed")
    assert DELETED == (["a.txt"] if pause == "executor" else [])


async def test_a_queued_paused_workflow_continues_through_its_ticket(db):
    from fastmcp_tasks.client import _send_update

    store = InMemoryQueueStore()
    worker_a, worker_b = _workflow_worker(db, pause="executor"), _workflow_worker(db, pause="executor")
    queue_b = QueueWorker(store, lambda *a, **k: worker_b.workflows[0], QueueConfig(durable=True), worker_id="b")
    queue_b._running = True

    async def drain() -> None:
        await queue_b._claim_burst()
        await asyncio.gather(*queue_b._in_flight.values())

    set_active_queue_worker(queue_b)
    try:
        async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
            async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
                started = await call_tool_task(client_a, "run_workflow", {"workflow_id": "pipeline", "message": "go"})
                run_id = TaskHandle.decode(started.task_id).run_id
                assert store._jobs[run_id]["component_type"] == "workflow"
                await drain()  # runs to the pause; the ticket parks as paused
                followed = ToolTask(client_b, "run_workflow", started.create_result)
                asking = await _wait_for(followed, "input_required")
                [key] = asking.input_requests
                assert store._jobs[run_id]["status"] == "paused"

                answer = {key: {"action": "accept", "content": {"confirm": True}}}
                await _send_update(client_b.session, started.task_id, answer)
                await _send_update(client_a.session, started.task_id, answer)  # attaches, runs nothing
                # Accepted on the ticket: the task stops asking before any worker claims it
                assert (await followed.status()).status == "working"

                await drain()
                await _wait_for(followed, "completed")
    finally:
        set_active_queue_worker(None)
    assert DELETED == ["a.txt"]


async def test_a_workflow_exposed_as_its_own_tool_runs_as_a_task(db, started_tasks):
    from agno.workflow import Step, Workflow

    workflow = Workflow(
        id="pipeline", name="Pipeline", steps=[Step(name="write", executor=_waiting_step(None))], db=db, telemetry=False
    )
    worker = AgentOS(workflows=[workflow], mcp=MCPConfig(tools=[workflow], enable_tasks=True), telemetry=False)
    async with Client(build_mcp_server(worker), mode="auto") as client:
        task = await call_tool_task(client, "pipeline", {"message": "exposed"})
        await _wait_for(task, "completed")
        assert "answer to exposed" in _text(await task.result())
    assert len(started_tasks) == 1


def test_a_workflow_task_that_cannot_ask_points_to_the_workflow_routes():
    from agno.os.mcp_tasks import _handed_off_message

    handle = TaskHandle(ComponentType.WORKFLOW, "pipeline", "s1", "r1")
    queued = _handed_off_message(handle, on_queue=True)
    assert "POST /workflows/pipeline/runs/r1/continue" in queued and "step_requirements holding" in queued
    inline = _handed_off_message(handle, on_queue=False)
    assert "continue_run with workflow_id pipeline" in inline


@pytest.fixture(autouse=True)
def _forget_declined():
    from agno.os import mcp_tasks

    mcp_tasks._declined.clear()
    yield
    mcp_tasks._declined.clear()


async def _decline_the_form(client: Client) -> Any:
    """Start the input workflow as a task, and decline its form through tasks/update."""
    from fastmcp_tasks.client import _send_update

    started = await call_tool_task(client, "run_workflow", {"workflow_id": "pipeline", "message": "go"})
    asking = await _wait_for(started, "input_required")
    [key] = asking.input_requests
    await _send_update(client.session, started.task_id, {key: {"action": "decline"}})
    return started


async def test_a_declined_workflow_form_hands_the_run_to_continue_run(db):
    worker = _workflow_worker(db, pause="input")
    async with Client(build_mcp_server(worker), mode="auto") as client:
        started = await _decline_the_form(client)

        # The run stays paused for continue_run, and the task stops asking the declined question
        for _ in range(2):
            status = await started.status()
            assert status.status == "working"
            assert "declined" in status.status_message
            assert "continue_run with workflow_id pipeline" in status.status_message
        handle = TaskHandle.decode(started.task_id)
        paused = await worker.workflows[0].aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
        assert paused.status == RunStatus.paused

        # The user answers through continue_run after all, and the task completes with the run
        [step] = paused.step_requirements
        step.set_user_input(version="1.4.2")
        await client.call_tool(
            "continue_run",
            {
                "workflow_id": "pipeline",
                "run_id": handle.run_id,
                "session_id": handle.session_id,
                "requirements": [step.to_dict()],
            },
        )
        await _wait_for(started, "completed")


async def test_another_worker_asks_a_declined_question_again(db):
    from agno.os import mcp_tasks

    worker_a, worker_b = _workflow_worker(db, pause="input"), _workflow_worker(db, pause="input")
    async with Client(build_mcp_server(worker_a), mode="auto") as client_a:
        started = await _decline_the_form(client_a)
        assert (await started.status()).status == "working"
        # The decline is remembered only in memory: another worker, or a restart, has none of it
        mcp_tasks._declined.clear()
        async with Client(build_mcp_server(worker_b), mode="auto") as client_b:
            followed = ToolTask(client_b, "run_workflow", started.create_result)
            assert (await followed.status()).status == "input_required"


def test_declined_questions_are_kept_by_run_and_pause_and_bounded(monkeypatch):
    from agno.os import mcp_tasks

    question = SimpleNamespace(id="0.release")
    mcp_tasks._remember_declined("run-1", ["0.release"])

    # Only the declined pause of that run is suppressed: the same step paused again, or another run, is asked
    assert mcp_tasks._was_declined("run-1", [(question, "", {})])
    assert not mcp_tasks._was_declined("run-1", [(SimpleNamespace(id="1.release"), "", {})])
    assert not mcp_tasks._was_declined("run-2", [(question, "", {})])

    monkeypatch.setattr(mcp_tasks, "_DECLINED_LIMIT", 2)
    mcp_tasks._remember_declined("run-2", ["0.a"])
    mcp_tasks._remember_declined("run-3", ["0.b"])
    # The oldest is forgotten first
    assert not mcp_tasks._was_declined("run-1", [(question, "", {})])
    assert len(mcp_tasks._declined) == 2
