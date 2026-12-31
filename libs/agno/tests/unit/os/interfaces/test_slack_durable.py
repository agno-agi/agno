"""Slack turns for Super Agent on the durable job queue.

A real Team runs through a real QueueWorker over the in-memory queue store and event stream. The
Slack interface is the one AgentOS builds for its manager team: its context holds the AgentOS, and
its app holds the queue worker.
"""

import asyncio
import json
import logging
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Iterator, List, Optional
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio

from agno.agent import Agent
from agno.db.schemas.jobs import QueuedJob
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.media import File
from agno.models.response import ModelResponse
from agno.os import AgentOS, OSManager, event_streams
from agno.os.authz.provider import AuthorizationContext
from agno.os.event_streams import InMemoryEventStream
from agno.os.interfaces.slack import Slack, executor
from agno.os.interfaces.slack import delivery as delivery_module
from agno.os.interfaces.slack.context import new_event_context
from agno.os.interfaces.slack.delivery import ReplyDelivery
from agno.os.interfaces.slack.durable import reply_mark, steer_reaches
from agno.os.interfaces.slack.events import STOPPED_TEXT
from agno.os.interfaces.slack.executor import continue_run, run_event, stop_runs
from agno.os.interfaces.slack.pause import _CARD_FAILED_MESSAGE
from agno.os.interfaces.slack.runs import SlackRuns
from agno.os.job_queue import QueueWorker, aenqueue_ticket, aprepare_queued_run, set_active_queue_worker
from agno.os.managers import EventsBuffer, SSESubscriberManager
from agno.run import steer as steer_module
from agno.run.authorization import AUTHORIZATION_KEY, RunAuthorization
from agno.run.base import RunStatus
from agno.run.steering_management import InMemoryRunSteeringManager
from agno.team import Team
from agno.tools import tool

from .conftest import (
    SIGNING_SECRET,
    TOKEN,
    make_client,
    make_ctx,
    make_event_body,
    make_message_event_context,
    slack_error,
)
from .test_slack_executor import _DANGER_CALL, _SKIP, FakeModel, TextBeforeSkipModel, posted, stream_text

MANAGER_ID = "superagent"


def _fresh_stream() -> InMemoryEventStream:
    """An event stream of its own, as each replica's in-memory one is."""
    return InMemoryEventStream(events_buffer=EventsBuffer(), subscriber_manager=SSESubscriberManager())


class Harness:
    """A Slack interface serving the manager team of an AgentOS that runs a durable queue."""

    def __init__(
        self,
        tmp_path: Any,
        tools: Optional[List[Any]] = None,
        tool_call: Optional[dict] = None,
        model: Optional[FakeModel] = None,
    ):
        self.model = model or FakeModel(tool_call)
        self.team = Team(
            id=MANAGER_ID,
            name="Super Agent",
            model=self.model,
            members=[Agent(model=FakeModel())],
            tools=tools or [],
            db=AsyncSqliteDb(db_file=str(tmp_path / "manager.db")),
        )
        self.store = InMemoryQueueStore()
        self.worker = QueueWorker(
            store=self.store,
            resolve_component=self._resolve,
            # More than one attempt, so a ticket limited to one shows the limit is its own
            config=QueueConfig(durable=True, max_attempts=3, poll_interval=0.02, lock_grace_seconds=60),
            worker_id="slack-durable-worker",
        )
        self.ctx = make_ctx(agent=None, team=self.team, streaming=True)
        # What AgentOS sets on the Slack interface of its manager team
        self.ctx.company = SimpleNamespace(agent_os=SimpleNamespace(teams=[self.team], db=None))
        self.ctx.app = SimpleNamespace(state=SimpleNamespace(queue_worker=self.worker))
        self.client = make_client()

    def _resolve(self, component_type: str, component_id: str, scope: Any = None) -> Any:
        # A copy per execution, as AgentOS resolves a registered team for its queue worker
        return self.team.deep_copy() if (component_type, component_id) == ("team", MANAGER_ID) else None

    def event_context(self, **event_fields: Any) -> Any:
        event_context = make_message_event_context(self.ctx, **event_fields)
        self.ctx.runs.register(event_context)
        return event_context

    async def ticket(self, run_id: str) -> Optional[dict]:
        return await self.store.get_job(run_id)

    async def stored(self, event_context: Any) -> Any:
        return await self.team.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)

    async def wait_for_stored(self, event_context: Any, timeout: float = 5.0) -> Any:
        """The run row, which the accept writes right after the ticket."""

        async def poll() -> Any:
            while True:
                run = await self.stored(event_context)
                if run is not None:
                    return run
                await asyncio.sleep(0.01)

        return await asyncio.wait_for(poll(), timeout)

    async def wait_for_ticket(self, run_id: str, status: str, timeout: float = 5.0) -> dict:
        async def poll() -> dict:
            while True:
                job = await self.store.get_job(run_id)
                if job is not None and job["status"] == status:
                    return job
                await asyncio.sleep(0.01)

        return await asyncio.wait_for(poll(), timeout)


@pytest_asyncio.fixture
async def durable(tmp_path):
    """Give each test its own event stream and active worker, and stop whatever it started."""
    original_stream = event_streams._event_stream
    event_streams._event_stream = _fresh_stream()
    started: List[Harness] = []

    def build(**kwargs: Any) -> Harness:
        harness = Harness(tmp_path, **kwargs)
        set_active_queue_worker(harness.worker)
        started.append(harness)
        return harness

    try:
        yield build
    finally:
        for harness in started:
            await harness.worker.stop()
        set_active_queue_worker(None)
        event_streams._event_stream = original_stream


@contextmanager
def _bypass_warnings() -> Iterator[List[str]]:
    """The warnings logged that a turn bypassed the durable queue."""
    messages: List[str] = []
    handler = logging.Handler(level=logging.WARNING)
    handler.emit = lambda record: messages.append(record.getMessage())  # type: ignore[method-assign]
    loggers = [logging.getLogger(name) for name in ("agno", "agno-team", "agno-workflow")]
    for agno_logger in loggers:
        agno_logger.addHandler(handler)
    try:
        yield messages
    finally:
        for agno_logger in loggers:
            agno_logger.removeHandler(handler)
        messages[:] = [message for message in messages if "bypasses the durable queue" in message]


def _danger(ran: list) -> Any:
    def danger(x: str) -> str:
        """Do a dangerous thing."""
        ran.append(x)
        return "done " + x

    return tool(requires_confirmation=True, name="danger")(danger)


class TestQueuedTurn:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("streaming", [True, False])
    async def test_skip_reply_survives_a_worker_and_a_delivery_restart(self, durable, no_grace, streaming):
        harness = durable(tool_call=dict(_SKIP))
        harness.ctx.streaming = streaming
        await harness.worker.start()
        event = harness.event_context(channel_type="channel", thread_ts="99.0")
        event.thread_context = [{"speaker": "assistant", "text": "Done."}]
        await asyncio.wait_for(run_event(event, harness.client, harness.ctx), 10)
        ticket = await harness.wait_for_ticket(event.run_id, "completed")
        assert ticket["payload"]["slack"]["followup"] is True
        run = await harness.stored(event)
        assert [tool.tool_name for tool in run.tools] == ["skip_reply"]
        assert harness.model.calls == 1
        await _sweeper(harness, harness.client).sweep()
        assert not harness.client.fake.msgs and not _posted(harness.client)
        harness.client.assistant_threads_setStatus.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_turn_is_a_ticket_and_a_pending_run_before_any_model_call(self, durable):
        harness = durable()
        event_context = harness.event_context(text="deploy the site")
        # No worker is running, so nothing can execute the turn
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        try:
            ticket = await harness.wait_for_ticket(event_context.run_id, "queued")
            stored = await harness.wait_for_stored(event_context)
            assert ticket["component_type"] == "team" and ticket["component_id"] == MANAGER_ID
            assert ticket["session_id"] == event_context.session_id
            assert ticket["payload"]["input"] == "deploy the site"
            assert stored.status == RunStatus.pending
            assert stored.input.input_content == "deploy the site"
            assert harness.model.calls == 0
        finally:
            turn.cancel()
            await asyncio.gather(turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_ticket_has_one_attempt_whatever_the_queue_allows(self, durable):
        harness = durable()
        assert harness.worker.config.max_attempts == 3
        event_context = harness.event_context()
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        try:
            ticket = await harness.wait_for_ticket(event_context.run_id, "queued")
            assert ticket["max_attempts"] == 1
        finally:
            turn.cancel()
            await asyncio.gather(turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_ticket_carries_the_slack_context_and_the_senders_authority(self, durable):
        harness = durable()
        event_context = harness.event_context(text="who am I")
        event_context.display_name = "Ada"
        event_context.channel_name = "ops"
        provider = SimpleNamespace(authorize_route=lambda *_: True, aauthorize_route=AsyncMock(return_value=True))
        event_context.authority = RunAuthorization(
            provider,  # type: ignore[arg-type]
            AuthorizationContext(principal_id="ada@example.com", claims={"sub": "ada@example.com"}, roles=["ops"]),
            enforce_tools=False,
        )
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        try:
            ticket = await harness.wait_for_ticket(event_context.run_id, "queued")
        finally:
            turn.cancel()
            await asyncio.gather(turn, return_exceptions=True)
        kwargs = ticket["payload"]["kwargs"]
        assert kwargs["dependencies"]["Slack channel"] == "#ops"
        assert kwargs["dependencies"]["Slack user"] == "Ada"
        assert kwargs["add_dependencies_to_context"] is True
        assert kwargs["metadata"]["slack_message_ts"] == event_context.message_ts
        # The ticket survives the queue table as it is: JSON all the way down
        assert json.loads(json.dumps(ticket["payload"])) == ticket["payload"]
        snapshot = ticket["payload"][AUTHORIZATION_KEY]
        assert snapshot["context"]["principal_id"] == "ada@example.com"
        assert snapshot["context"]["roles"] == ["ops"]
        assert snapshot["enforce_tools"] is False

    @pytest.mark.asyncio
    async def test_slack_receives_the_reply_of_a_queued_turn(self, durable):
        harness = durable()
        await harness.worker.start()
        event_context = harness.event_context()
        await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert "final answer" in stream_text(harness.client)
        assert (await harness.wait_for_ticket(event_context.run_id, "completed"))["attempt"] == 1
        assert (await harness.stored(event_context)).status == RunStatus.completed
        assert harness.model.calls == 1
        assert harness.ctx.runs.find_run(event_context.run_id) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("skip", [False, True])
    async def test_reply_arrives_when_another_replica_runs_the_ticket(self, durable, skip):
        harness = durable(model=TextBeforeSkipModel(dict(_SKIP)) if skip else FakeModel())
        event_context = harness.event_context(channel_type="channel", thread_ts="99.0")
        if skip:
            event_context.thread_context = [{"speaker": "assistant", "text": "Done."}]
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        await harness.wait_for_ticket(event_context.run_id, "queued")
        await harness.wait_for_stored(event_context)
        # A worker of another replica claims the ticket; this replica's in-memory stream never sees its events
        other = QueueWorker(
            store=harness.store,
            resolve_component=harness._resolve,
            config=harness.worker.config,
            worker_id="other-replica",
        )
        other_stream = _fresh_stream()
        claimed = await harness.store.claim_job(other.worker_id)
        local_stream = event_streams._event_stream
        event_streams._event_stream = other_stream
        try:
            await other._execute_claimed(claimed)
        finally:
            event_streams._event_stream = local_stream
        with patch("agno.os.utils._TAIL_CLAIM_RECHECK_SECONDS", 0.05):
            await asyncio.wait_for(turn, 15)
        if skip:
            run = await harness.stored(event_context)
            assert [tool.tool_name for tool in run.tools] == ["skip_reply"]
            assert not harness.client.fake.msgs and not _posted(harness.client)
            harness.client.assistant_threads_setStatus.assert_not_awaited()
        else:
            assert "final answer" in stream_text(harness.client)

    @pytest.mark.asyncio
    async def test_non_streaming_reply_is_read_from_the_stored_run(self, durable):
        harness = durable()
        harness.ctx.streaming = False
        await harness.worker.start()
        event_context = harness.event_context()
        await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        await harness.wait_for_ticket(event_context.run_id, "completed")
        assert "final answer" in [c.kwargs.get("text") for c in harness.client.chat_postMessage.call_args_list]

    @pytest.mark.asyncio
    async def test_second_delivery_joins_the_first_ticket(self, durable):
        harness = durable()
        first = harness.event_context()
        turn = asyncio.create_task(run_event(first, harness.client, harness.ctx))
        await harness.wait_for_ticket(first.run_id, "queued")
        # The same message delivered to a process that does not hold the first delivery
        again = make_message_event_context(harness.ctx)
        second_client = make_client()
        second = asyncio.create_task(run_event(again, second_client, harness.ctx))
        await harness.worker.start()
        await asyncio.wait_for(asyncio.gather(turn, second), 10)
        assert len(harness.store._jobs) == 1
        assert harness.model.calls == 1
        assert "final answer" in stream_text(second_client)


class ChunkedModel(FakeModel):
    """Streams its answer in several chunks."""

    def __init__(self, chunks: List[str]):
        super().__init__()
        self.chunks = chunks

    async def ainvoke_stream(self, *args: Any, **kwargs: Any):
        self.calls += 1
        for chunk in self.chunks:
            yield ModelResponse(role="assistant", content=chunk)


@contextmanager
def _lost_content(lost: List[str]) -> Iterator[None]:
    """A queue stream that fails to take the given content chunks, as while its backend is down."""
    stream = event_streams._event_stream
    add_event = stream.add_event

    async def add_or_lose(run_id: str, event: Any, **kwargs: Any) -> int:
        if getattr(event, "event", None) == "TeamRunContent" and event.content in lost:
            raise ConnectionError("stream backend is down")
        return await add_event(run_id, event, **kwargs)

    with patch.object(stream, "add_event", add_or_lose):
        yield


class TestLostEvents:
    LINES = [f"line {number} of the answer\n" for number in range(1, 7)]

    @pytest.mark.asyncio
    async def test_reply_cut_short_by_lost_events_is_completed_from_the_stored_run(self, durable):
        harness = durable(model=ChunkedModel(self.LINES))
        await harness.worker.start()
        event_context = harness.event_context()
        with _lost_content(self.LINES[4:]):
            await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert (await harness.stored(event_context)).content == "".join(self.LINES)
        # Every line once: the lost end is added, and nothing already shown is repeated
        assert stream_text(harness.client) == "".join(self.LINES)

    @pytest.mark.asyncio
    async def test_reply_with_events_lost_in_the_middle_ends_with_the_whole_answer(self, durable):
        harness = durable(model=ChunkedModel(self.LINES))
        await harness.worker.start()
        event_context = harness.event_context()
        with _lost_content(self.LINES[2:4]):
            await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert stream_text(harness.client).endswith("".join(self.LINES))

    @pytest.mark.asyncio
    async def test_complete_reply_is_not_repeated(self, durable):
        harness = durable(model=ChunkedModel(self.LINES))
        await harness.worker.start()
        event_context = harness.event_context()
        await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert stream_text(harness.client) == "".join(self.LINES)


def _other_replica(harness: Harness) -> QueueWorker:
    """The queue worker of another replica on the same queue store."""
    return QueueWorker(
        store=harness.store, resolve_component=harness._resolve, config=harness.worker.config, worker_id="other-replica"
    )


@pytest.fixture
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    monkeypatch.setattr(executor, "_STEER_POLL_SECONDS", 0.01)
    return fresh


class TestShutdown:
    @pytest.mark.asyncio
    async def test_shutdown_does_not_say_a_waiting_turn_stopped(self, durable):
        harness = durable()
        event_context = harness.event_context()
        # No worker is running here: the ticket waits, as behind a busy queue
        harness.ctx.runs.spawn(run_event(event_context, harness.client, harness.ctx))
        await harness.wait_for_ticket(event_context.run_id, "queued")
        await harness.ctx.runs.aclose(timeout=0.05)
        # The ticket runs after the restart, so nothing in the thread may say it stopped
        assert (await harness.ticket(event_context.run_id))["status"] == "queued"
        assert STOPPED_TEXT not in stream_text(harness.client)

    @pytest.mark.asyncio
    async def test_shutdown_does_not_say_a_turn_another_replica_runs_stopped(self, durable):
        harness = durable()
        event_context = harness.event_context()
        harness.ctx.runs.spawn(run_event(event_context, harness.client, harness.ctx))
        await harness.wait_for_ticket(event_context.run_id, "queued")
        await harness.store.claim_job(_other_replica(harness).worker_id)
        await harness.ctx.runs.aclose(timeout=0.05)
        assert (await harness.ticket(event_context.run_id))["status"] == "running"
        assert STOPPED_TEXT not in stream_text(harness.client)

    @pytest.mark.asyncio
    async def test_shutdown_still_says_a_turn_run_in_this_process_stopped(self, durable):
        thinking = asyncio.Event()
        harness = durable(model=FakeModel(on_call=thinking.wait))
        # Not the manager's interface, so the turn runs in this process and ends with it
        harness.ctx.company = None
        event_context = harness.event_context()
        harness.ctx.runs.spawn(run_event(event_context, harness.client, harness.ctx))
        while harness.ctx.runs.stream_for(event_context.run_id) is None:
            await asyncio.sleep(0.01)
        await harness.ctx.runs.aclose(timeout=0.05)
        assert STOPPED_TEXT in stream_text(harness.client)

    @pytest.mark.asyncio
    async def test_shutdown_while_a_message_waits_to_steer_gives_it_a_ticket(self, durable, manager):
        looking, release = asyncio.Event(), asyncio.Event()

        async def until(condition: Any) -> None:
            while not condition():
                await asyncio.sleep(0.01)

        # A tool that cannot be interrupted keeps the steer waiting until it ends
        @tool(interruptible=False)
        async def lookup() -> str:
            """Look something up."""
            looking.set()
            await release.wait()
            return "found"

        call = {"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        harness = durable(tools=[lookup], tool_call=call)
        await harness.worker.start()
        first = harness.event_context(ts="100.1")
        first_turn = asyncio.create_task(run_event(first, harness.client, harness.ctx))
        await asyncio.wait_for(looking.wait(), 5)
        waiting = harness.event_context(ts="100.2", thread_ts="100.1")
        waiting_turn = asyncio.create_task(run_event(waiting, make_client(), harness.ctx))
        try:
            await asyncio.wait_for(until(lambda: manager.get_pending_steers(first.run_id)), 5)
            # A shutdown cancels the task of the message waiting to steer
            waiting_turn.cancel()
            await asyncio.gather(waiting_turn, return_exceptions=True)
            assert manager.get_pending_steers(first.run_id) == []
            # The message keeps the durable ticket a second message gets, which survives the restart
            assert (await harness.ticket(waiting.run_id))["status"] in ("queued", "running")
        finally:
            release.set()
            first_turn.cancel()
            await asyncio.gather(first_turn, return_exceptions=True)


class TestStop:
    @pytest.mark.asyncio
    async def test_stop_says_so_when_it_cannot_reach_a_turn_another_replica_runs(self, durable):
        harness = durable()
        event_context = harness.event_context()
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        try:
            await harness.wait_for_ticket(event_context.run_id, "queued")
            await harness.store.claim_job(_other_replica(harness).worker_id)
            # The cancellation manager is the in-memory one, so a cancel here never reaches the other replica
            await stop_runs(harness.ctx, harness.client, "U123", "C123", "100.1", [])
            assert STOPPED_TEXT not in stream_text(harness.client)
            assert event_context.stopped is False
            notices = [call.kwargs["text"] for call in harness.client.chat_postEphemeral.call_args_list]
            assert len(notices) == 1 and "another server" in notices[0]
        finally:
            turn.cancel()
            await asyncio.gather(turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_stop_reaches_a_turn_another_replica_runs_when_cancels_are_shared(self, durable):
        harness = durable()
        event_context = harness.event_context()
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        try:
            await harness.wait_for_ticket(event_context.run_id, "queued")
            await harness.store.claim_job(_other_replica(harness).worker_id)
            # Any manager but the in-memory one is shared between replicas, as the Redis one is
            with patch("agno.os.interfaces.slack.durable.get_cancellation_manager", return_value=object()):
                await stop_runs(harness.ctx, harness.client, "U123", "C123", "100.1", [])
            assert event_context.stopped is True
            assert STOPPED_TEXT in stream_text(harness.client)
            harness.client.chat_postEphemeral.assert_not_called()
        finally:
            turn.cancel()
            await asyncio.gather(turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_thread_stop_says_stopped_when_the_turn_ends_before_the_stop_does(self, durable):
        harness = durable()
        event_context = harness.event_context()
        # No worker is running here: the ticket waits
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        await harness.wait_for_ticket(event_context.run_id, "queued")
        await harness.wait_for_stored(event_context)
        cancel = executor.cancel_component_run

        async def cancel_then_linger(*args: Any, **kwargs: Any) -> None:
            # Cancelling the ticket ends the turn's events, so the turn finishes while the Stop is still at work
            await cancel(*args, **kwargs)
            await asyncio.wait_for(turn, 5)

        with patch.object(executor, "cancel_component_run", cancel_then_linger):
            await stop_runs(harness.ctx, harness.client, "U123", "C123", "100.1", [])
        assert (await harness.ticket(event_context.run_id))["status"] == "cancelled"
        assert STOPPED_TEXT in stream_text(harness.client)

    @pytest.mark.asyncio
    async def test_thread_stop_says_a_waiting_turn_stopped(self, durable):
        thinking = asyncio.Event()
        harness = durable(model=FakeModel(on_call=thinking.wait))
        await harness.worker.start()
        first = harness.event_context(ts="100.1")
        first_turn = asyncio.create_task(run_event(first, harness.client, harness.ctx))
        await harness.wait_for_ticket(first.run_id, "running")
        # Another person's message in the thread waits behind the first, which holds the session
        waiting = harness.event_context(ts="100.2", thread_ts="100.1", user="U456")
        waiting_client = make_client()
        waiting_turn = asyncio.create_task(run_event(waiting, waiting_client, harness.ctx))
        await harness.wait_for_ticket(waiting.run_id, "queued")
        try:
            await stop_runs(harness.ctx, harness.client, "U456", "C123", "100.1", [])
            assert STOPPED_TEXT in stream_text(waiting_client)
            thinking.set()
            # Cancelled while it waited, or at its first step if a worker claimed it as the first turn stopped
            await harness.wait_for_ticket(waiting.run_id, "cancelled")
        finally:
            thinking.set()
            for turn in (first_turn, waiting_turn):
                turn.cancel()
            await asyncio.gather(first_turn, waiting_turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_a_turn_sent_after_a_stop_is_told_it_waits(self, durable):
        release = asyncio.Event()

        async def lookup() -> str:
            """Look something up."""
            await release.wait()
            return "found"

        call = {"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        harness = durable(tools=[lookup], tool_call=call)
        await harness.worker.start()
        first = harness.event_context(ts="100.1")
        first_turn = asyncio.create_task(run_event(first, harness.client, harness.ctx))
        waiting_client = make_client()
        harness.ctx.web = lambda: waiting_client

        async def until(condition: Any) -> None:
            while not condition():
                await asyncio.sleep(0.01)

        try:
            await asyncio.wait_for(until(lambda: first.streaming_message_ts), 5)
            await stop_runs(harness.ctx, harness.client, "U123", "C123", "100.1", list(first.streaming_message_ts))
            # The tool runs on until its step ends, and the turn holds the session until then
            assert (await harness.ticket(first.run_id))["status"] == "running"

            waiting = harness.event_context(ts="100.2", thread_ts="100.1")
            waiting_turn = asyncio.create_task(run_event(waiting, waiting_client, harness.ctx))
            await harness.wait_for_ticket(waiting.run_id, "queued")
            await asyncio.wait_for(until(lambda: waiting_client.chat_postEphemeral.call_args_list), 5)
            notice = waiting_client.chat_postEphemeral.call_args.kwargs
            assert (notice["user"], notice["thread_ts"]) == ("U123", "100.1")
            assert "stopped reply ends at its next step" in notice["text"]

            release.set()
            await asyncio.wait_for(waiting_turn, 10)
            assert (await harness.ticket(first.run_id))["status"] == "cancelled"
            assert "final answer" in stream_text(waiting_client)
        finally:
            release.set()
            first_turn.cancel()
            await asyncio.gather(first_turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_a_turn_behind_a_turn_not_stopped_is_not_told_it_waits(self, durable):
        release = asyncio.Event()

        async def lookup() -> str:
            """Look something up."""
            await release.wait()
            return "found"

        call = {"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        harness = durable(tools=[lookup], tool_call=call)
        await harness.worker.start()
        first = harness.event_context(ts="100.1")
        first_turn = asyncio.create_task(run_event(first, harness.client, harness.ctx))
        waiting_client = make_client()
        harness.ctx.web = lambda: waiting_client

        async def until(condition: Any) -> None:
            while not condition():
                await asyncio.sleep(0.01)

        try:
            await asyncio.wait_for(until(lambda: first.streaming_message_ts), 5)
            # Another person's message, which waits behind the first instead of steering it
            waiting = harness.event_context(ts="100.2", thread_ts="100.1", user="U456")
            waiting_turn = asyncio.create_task(run_event(waiting, waiting_client, harness.ctx))
            await harness.wait_for_ticket(waiting.run_id, "queued")
            await harness.wait_for_stored(waiting)

            release.set()
            await asyncio.wait_for(waiting_turn, 10)
            assert (await harness.ticket(first.run_id))["status"] == "completed"
            assert "final answer" in stream_text(waiting_client)
            waiting_client.chat_postEphemeral.assert_not_called()
        finally:
            release.set()
            first_turn.cancel()
            await asyncio.gather(first_turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_a_turn_behind_a_stop_is_answered_when_the_stop_cannot_be_read(self, durable):
        release = asyncio.Event()

        async def lookup() -> str:
            """Look something up."""
            await release.wait()
            return "found"

        call = {"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        harness = durable(tools=[lookup], tool_call=call)
        await harness.worker.start()
        first = harness.event_context(ts="100.1")
        first_turn = asyncio.create_task(run_event(first, harness.client, harness.ctx))
        waiting_client = make_client()
        harness.ctx.web = lambda: waiting_client

        async def until(condition: Any) -> None:
            while not condition():
                await asyncio.sleep(0.01)

        try:
            await asyncio.wait_for(until(lambda: first.streaming_message_ts), 5)
            await stop_runs(harness.ctx, harness.client, "U123", "C123", "100.1", list(first.streaming_message_ts))
            waiting = harness.event_context(ts="100.2", thread_ts="100.1")
            # A cancellation store that fails the read leaves out only the notice
            unreadable = AsyncMock(side_effect=RuntimeError("cancellation store unavailable"))
            with patch("agno.os.interfaces.slack.durable.ais_cancelled", unreadable):
                waiting_turn = asyncio.create_task(run_event(waiting, waiting_client, harness.ctx))
                await harness.wait_for_ticket(waiting.run_id, "queued")
                await harness.wait_for_stored(waiting)

                release.set()
                await asyncio.wait_for(waiting_turn, 10)
            assert unreadable.await_count == 1
            assert "final answer" in stream_text(waiting_client)
            waiting_client.chat_postEphemeral.assert_not_called()
        finally:
            release.set()
            first_turn.cancel()
            await asyncio.gather(first_turn, return_exceptions=True)

    @pytest.mark.asyncio
    async def test_thread_stop_says_a_message_waiting_to_steer_stopped(self, durable, manager):
        looking, release = asyncio.Event(), asyncio.Event()

        async def until(condition: Any) -> None:
            while not condition():
                await asyncio.sleep(0.01)

        # A tool that cannot be interrupted keeps the steer waiting until it ends
        @tool(interruptible=False)
        async def lookup() -> str:
            """Look something up."""
            looking.set()
            await release.wait()
            return "found"

        call = {"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        harness = durable(tools=[lookup], tool_call=call)
        await harness.worker.start()
        first = harness.event_context(ts="100.1")
        first_turn = asyncio.create_task(run_event(first, harness.client, harness.ctx))
        await asyncio.wait_for(looking.wait(), 5)
        # A second message of the same person waits for the running turn to take it in, with no ticket of its own
        waiting = harness.event_context(ts="100.2", thread_ts="100.1")
        waiting_client = make_client()
        waiting_turn = asyncio.create_task(run_event(waiting, waiting_client, harness.ctx))
        try:
            await asyncio.wait_for(until(lambda: manager.get_pending_steers(first.run_id)), 5)
            await stop_runs(harness.ctx, harness.client, "U123", "C123", "100.1", [])
            await asyncio.wait_for(waiting_turn, 5)
            assert STOPPED_TEXT in posted(waiting_client)
            assert manager.get_pending_steers(first.run_id) == []
            assert await harness.ticket(waiting.run_id) is None
        finally:
            release.set()
            for turn in (first_turn, waiting_turn):
                turn.cancel()
            await asyncio.gather(first_turn, waiting_turn, return_exceptions=True)


class TestSteerReaches:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "ticket,reaches",
        [
            (None, True),
            # A worker of another process may claim a ticket waiting in a shared queue
            ({"status": "queued", "locked_by": None}, False),
            ({"status": "running", "locked_by": "this-worker"}, True),
            ({"status": "running", "locked_by": "other-worker"}, False),
        ],
    )
    async def test_in_memory_steer_reaches_only_runs_of_this_process(self, manager, ticket, reaches):
        worker = SimpleNamespace(worker_id="this-worker", store=SimpleNamespace(get_job=AsyncMock(return_value=ticket)))
        with patch("agno.os.interfaces.slack.durable.get_active_queue_worker", return_value=worker):
            assert await steer_reaches("run-1") is reaches

    @pytest.mark.asyncio
    async def test_in_memory_steer_reaches_a_ticket_waiting_in_the_in_memory_queue(self, manager, monkeypatch):
        store = InMemoryQueueStore()
        monkeypatch.setattr(store, "get_job", AsyncMock(return_value={"status": "queued", "locked_by": None}))
        worker = SimpleNamespace(worker_id="this-worker", store=store)
        with patch("agno.os.interfaces.slack.durable.get_active_queue_worker", return_value=worker):
            assert await steer_reaches("run-1") is True

    @pytest.mark.asyncio
    async def test_shared_steer_reaches_runs_of_every_process(self, manager, monkeypatch):
        monkeypatch.setattr(manager, "reaches_other_processes", True)
        ticket = {"status": "running", "locked_by": "other-worker"}
        worker = SimpleNamespace(worker_id="this-worker", store=SimpleNamespace(get_job=AsyncMock(return_value=ticket)))
        with patch("agno.os.interfaces.slack.durable.get_active_queue_worker", return_value=worker):
            assert await steer_reaches("run-1") is True


class TestFallback:
    @pytest.mark.asyncio
    async def test_file_attachment_runs_in_process_and_says_so(self, durable):
        harness = durable()
        await harness.worker.start()
        event_context = harness.event_context()
        attachment = File(content=b"notes", filename="notes.txt", mime_type="text/plain")
        downloaded = AsyncMock(return_value=([attachment], [], [], [], []))
        with patch.object(executor, "download_event_files_async", downloaded), _bypass_warnings() as warned:
            await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert await harness.ticket(event_context.run_id) is None
        assert "final answer" in stream_text(harness.client)
        assert harness.model.calls == 1
        assert len(warned) == 1 and "files" in warned[0]

    @pytest.mark.asyncio
    async def test_entity_other_than_the_manager_runs_in_process(self, durable):
        harness = durable()
        await harness.worker.start()
        # A Slack interface of any other team: AgentOS sets no company on it
        harness.ctx.company = None
        event_context = harness.event_context()
        with _bypass_warnings() as warned:
            await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert await harness.ticket(event_context.run_id) is None
        assert "final answer" in stream_text(harness.client)
        assert warned == []

    @pytest.mark.asyncio
    async def test_without_a_durable_queue_the_turn_runs_in_process(self, durable):
        harness = durable()
        # No QueueConfig(durable=True): the app has no queue worker
        harness.ctx.app = SimpleNamespace(state=SimpleNamespace())
        set_active_queue_worker(None)
        event_context = harness.event_context()
        with _bypass_warnings() as warned:
            await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert harness.store._jobs == {}
        assert "final answer" in stream_text(harness.client)
        assert (await harness.stored(event_context)).status == RunStatus.completed
        assert warned == []


class TestApprovals:
    @pytest.mark.asyncio
    async def test_queued_confirmation_keeps_the_decider_separate_from_the_owner(self, durable):
        from agno.run.authorization import _confirmation, _confirmation_scope

        seen = []

        @tool(requires_confirmation=True)
        def danger(x: str) -> str:
            seen.append(_confirmation.get())
            return x

        harness = durable(tools=[danger], tool_call=_DANGER_CALL)
        await harness.worker.start()
        event = harness.event_context()
        await asyncio.wait_for(run_event(event, harness.client, harness.ctx), 10)
        await harness.wait_for_ticket(event.run_id, "paused")
        requirements = list((await harness.stored(event)).active_requirements)
        requirements[0].confirm()
        decision = {"run_id": event.run_id, "user_id": "bob", "authority": None, "approved": []}
        with _confirmation_scope(decision):
            assert await asyncio.wait_for(
                continue_run(event, harness.client, harness.ctx, requirements, clicker="U2"), 10
            )
        assert seen == [decision]
        assert (await harness.stored(event)).user_id == event.user_id
        assert _confirmation.get() is None

    @pytest.mark.asyncio
    async def test_approval_from_slack_continues_a_queued_turn_through_its_ticket(self, durable):
        ran: list = []
        harness = durable(tools=[_danger(ran)], tool_call=_DANGER_CALL)
        await harness.worker.start()
        event_context = harness.event_context()
        await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        assert harness.ctx.runs.is_parked(event_context.run_id)
        assert (await harness.wait_for_ticket(event_context.run_id, "paused"))["attempt"] == 1

        paused = await harness.stored(event_context)
        requirements = list(paused.active_requirements)
        for requirement in requirements:
            requirement.confirm()
        with patch.object(harness.team, "acontinue_run", wraps=harness.team.acontinue_run) as in_process:
            resumed = await asyncio.wait_for(
                continue_run(event_context, harness.client, harness.ctx, requirements, clicker="U123"), 10
            )
        # The worker's own copy of the team continued the run; the Slack process never did
        in_process.assert_not_called()
        assert resumed is True
        assert ran == ["boom"]
        assert "final answer" in stream_text(harness.client)
        assert (await harness.wait_for_ticket(event_context.run_id, "completed"))["attempt"] == 2
        assert (await harness.stored(event_context)).status == RunStatus.completed

    @pytest.mark.asyncio
    async def test_paused_ticket_started_elsewhere_is_continued_from_slack(self, durable):
        """A paused durable ticket refuses an inline continue, so Slack hands it the decision instead."""
        ran: list = []
        harness = durable(tools=[_danger(ran)], tool_call=_DANGER_CALL)
        event_context = harness.event_context()
        job = QueuedJob(
            id=event_context.run_id,
            component_type="team",
            component_id=MANAGER_ID,
            session_id=event_context.session_id,
            user_id=event_context.user_id,
            payload={"input": "do it", "kwargs": {}, "stream": True},
        ).to_dict()
        await aenqueue_ticket(harness.worker, job, harness.team)
        await aprepare_queued_run(
            harness.team, "team", event_context.run_id, event_context.session_id, event_context.user_id, "do it"
        )
        await harness.worker.start()
        await harness.wait_for_ticket(event_context.run_id, "paused")
        harness.ctx.runs.park_paused(event_context)

        paused = await harness.stored(event_context)
        requirements = list(paused.active_requirements)
        for requirement in requirements:
            requirement.confirm()
        before_continue = AsyncMock()
        resumed = await asyncio.wait_for(
            continue_run(event_context, harness.client, harness.ctx, requirements, before_continue=before_continue),
            10,
        )
        assert resumed is True
        before_continue.assert_awaited_once()
        assert ran == ["boom"]
        assert "final answer" in stream_text(harness.client)
        assert (await harness.wait_for_ticket(event_context.run_id, "completed"))["attempt"] == 2

    @pytest.mark.asyncio
    async def test_approval_continued_by_another_replica_waits_for_its_outcome(self, durable):
        ran: list = []
        harness = durable(tools=[_danger(ran)], tool_call=_DANGER_CALL)
        other = _other_replica(harness)
        other_stream = _fresh_stream()
        local_stream = event_streams._event_stream

        async def run_elsewhere() -> None:
            # This replica's in-memory stream never sees the events of a ticket the other replica runs
            claimed = await harness.store.claim_job(other.worker_id)
            await asyncio.sleep(0.3)
            event_streams._event_stream = other_stream
            try:
                await other._execute_claimed(claimed)
            finally:
                event_streams._event_stream = local_stream

        with patch("agno.os.utils._TAIL_CLAIM_RECHECK_SECONDS", 0.05):
            event_context = harness.event_context()
            turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
            await harness.wait_for_ticket(event_context.run_id, "queued")
            await run_elsewhere()
            await asyncio.wait_for(turn, 15)
            cards = [c for c in harness.client.chat_postMessage.call_args_list if c.kwargs.get("blocks")]
            assert len(cards) == 1

            paused = await harness.stored(event_context)
            requirements = list(paused.active_requirements)
            for requirement in requirements:
                requirement.confirm()
            resume = asyncio.create_task(
                continue_run(event_context, harness.client, harness.ctx, requirements, clicker="U123")
            )
            await harness.wait_for_ticket(event_context.run_id, "queued")
            # The stored run still says paused, from the leg before, until the other replica finishes this one
            await run_elsewhere()
            assert await asyncio.wait_for(resume, 15) is True
        assert ran == ["boom"]
        assert "final answer" in stream_text(harness.client)
        # The approval already decided is not asked for again
        cards = [c for c in harness.client.chat_postMessage.call_args_list if c.kwargs.get("blocks")]
        assert len(cards) == 1

    @pytest.mark.asyncio
    async def test_stop_on_a_paused_queued_turn_cancels_its_ticket(self, durable):
        ran: list = []
        harness = durable(tools=[_danger(ran)], tool_call=_DANGER_CALL)
        await harness.worker.start()
        event_context = harness.event_context()
        await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        await harness.wait_for_ticket(event_context.run_id, "paused")

        with patch.object(harness.team, "acontinue_run", wraps=harness.team.acontinue_run) as in_process:
            await stop_runs(
                harness.ctx, harness.client, "U123", "C123", "100.1", list(event_context.streaming_message_ts)
            )
        in_process.assert_not_called()
        assert ran == []
        assert harness.model.calls == 1
        # A paused ticket holds its session, so the Stop must end the ticket with the run
        assert (await harness.ticket(event_context.run_id))["status"] == "cancelled"
        assert (await harness.stored(event_context)).status == RunStatus.cancelled

    @pytest.mark.asyncio
    async def test_stop_before_the_worker_parks_the_ticket_still_ends_the_ticket(self, durable):
        ran: list = []
        harness = durable(tools=[_danger(ran)], tool_call=_DANGER_CALL)
        parking = asyncio.Event()
        settle = harness.worker._asettle_ticket

        async def settle_late(job_id: str, attempt: int, status: str, *args: Any, **kwargs: Any) -> bool:
            # The run row already says paused; the ticket says so only once this returns
            if status == "paused":
                await parking.wait()
            return await settle(job_id, attempt, status, *args, **kwargs)

        with patch.object(harness.worker, "_asettle_ticket", settle_late):
            await harness.worker.start()
            event_context = harness.event_context()
            await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
            assert (await harness.stored(event_context)).status == RunStatus.paused
            assert (await harness.ticket(event_context.run_id))["status"] == "running"
            with patch.object(harness.team, "acontinue_run", wraps=harness.team.acontinue_run) as in_process:
                stop = asyncio.create_task(
                    stop_runs(
                        harness.ctx, harness.client, "U123", "C123", "100.1", list(event_context.streaming_message_ts)
                    )
                )
                await asyncio.sleep(0.2)
                parking.set()
                await asyncio.wait_for(stop, 10)
        in_process.assert_not_called()
        assert ran == []
        # Left paused, the ticket would hold its session and the thread's next message would never run
        assert (await harness.ticket(event_context.run_id))["status"] == "cancelled"
        assert (await harness.stored(event_context)).status == RunStatus.cancelled


def _marks(client: Any) -> List[dict]:
    """The Slack message metadata of everything the client posted, as conversations.replies returns it."""
    posted = client.chat_postMessage.call_args_list + client.chat_stopStream.call_args_list
    return [call.kwargs["metadata"] for call in posted if call.kwargs.get("metadata")]


def _posted(client: Any) -> List[str]:
    return [call.kwargs.get("text") for call in client.chat_postMessage.call_args_list]


def _cards(client: Any) -> list:
    return [call for call in client.chat_postMessage.call_args_list if call.kwargs.get("blocks")]


def _sweeper(harness: Harness, client: Any) -> ReplyDelivery:
    """The reply delivery of a process started now: it remembers nothing, and reads the thread from Slack."""
    client.conversations_replies = AsyncMock(
        side_effect=lambda **_: {"messages": [{"metadata": mark} for mark in _marks(client)]}
    )
    harness.ctx.web = lambda: client
    harness.ctx.runs = SlackRuns()
    return ReplyDelivery(harness.ctx)


async def _abandoned_turn(harness: Harness, **event_fields: Any) -> Any:
    """A turn accepted by a process that shut down before its ticket ran."""
    event_context = harness.event_context(**event_fields)
    harness.ctx.runs.spawn(run_event(event_context, harness.client, harness.ctx))
    await harness.wait_for_ticket(event_context.run_id, "queued")
    await harness.ctx.runs.aclose(timeout=0.05)
    return event_context


@pytest.fixture
def no_grace(monkeypatch):
    monkeypatch.setattr(delivery_module, "_REPLY_GRACE_SECONDS", 0)


class TestReplyDelivery:
    @pytest.mark.asyncio
    async def test_turn_whose_process_shut_down_is_answered_once_its_ticket_ends(self, durable, no_grace):
        harness = durable()
        event_context = await _abandoned_turn(harness)
        assert _posted(harness.client) == []
        # After the restart the ticket runs, and nothing follows it
        await harness.worker.start()
        await harness.wait_for_ticket(event_context.run_id, "completed")
        await _sweeper(harness, harness.client).sweep()
        assert _posted(harness.client) == ["final answer"]
        reply = harness.client.chat_postMessage.call_args
        assert (reply.kwargs["channel"], reply.kwargs["thread_ts"]) == ("C123", "100.1")
        assert _marks(harness.client) == [reply_mark(event_context.run_id, 1)]
        # Another restart reads the mark from the thread and posts nothing more
        await _sweeper(harness, harness.client).sweep()
        assert _posted(harness.client) == ["final answer"]

    @pytest.mark.asyncio
    async def test_reply_is_posted_when_the_messages_left_streaming_cannot_be_read(self, durable, no_grace):
        harness = durable()
        event_context = await _abandoned_turn(harness)
        await harness.worker.start()
        await harness.wait_for_ticket(event_context.run_id, "completed")
        delivery = _sweeper(harness, harness.client)
        read_marks = harness.client.conversations_replies.side_effect

        async def refuse_listing(**kwargs: Any) -> dict:
            # The thread is read for the reply's mark, then Slack refuses the read for messages left streaming
            if not kwargs.get("include_all_metadata"):
                raise slack_error("internal_error")
            return read_marks(**kwargs)

        harness.client.conversations_replies = AsyncMock(side_effect=refuse_listing)
        await delivery.sweep()
        assert _posted(harness.client) == ["final answer"]
        assert (event_context.run_id, 1) in delivery._done

    @pytest.mark.asyncio
    @pytest.mark.parametrize("queue_per_session,closed", [(True, [("100.2", "lookup: stopped")]), (False, [])])
    async def test_message_the_turn_left_streaming_is_closed_by_its_outcome(
        self, durable, no_grace, queue_per_session, closed
    ):
        async def fail() -> None:
            raise RuntimeError("model is down")

        harness = durable(model=FakeModel(on_call=fail))
        harness.worker.config.queue_per_session = queue_per_session
        event_context = await _abandoned_turn(harness)
        await harness.worker.start()
        while (await harness.ticket(event_context.run_id))["status"] in ("queued", "running"):
            await asyncio.sleep(0.01)
        client = make_client()
        delivery = _sweeper(harness, client)
        # A turn of this process still streams in the thread
        harness.event_context(ts="100.3", thread_ts="100.1").streaming_message_ts.append("100.4")
        read_marks = client.conversations_replies.side_effect
        card = {"type": "task_card", "task_id": "tc1", "title": "lookup", "status": "in_progress"}
        streaming = [
            {"ts": "100.2", "streaming_state": "in_progress", "blocks": [card]},
            {"ts": "100.4", "streaming_state": "in_progress"},
            {"ts": "9999999999.1", "streaming_state": "in_progress"},
        ]

        async def read_thread(**kwargs: Any) -> dict:
            # Left by the process that died, followed by this one, and a later turn's
            return read_marks(**kwargs) if kwargs.get("include_all_metadata") else {"messages": streaming}

        client.conversations_replies = AsyncMock(side_effect=read_thread)
        # Slack takes the stop of a message another process posted
        client.chat_stopStream = AsyncMock(return_value={"ok": True})
        await delivery.sweep()
        stops = client.chat_stopStream.call_args_list
        assert [(stop.kwargs["ts"], stop.kwargs["chunks"][0]["title"]) for stop in stops] == closed
        assert len(_posted(client)) == 1 and "error" in _posted(client)[0]

    @pytest.mark.asyncio
    async def test_reply_posted_by_the_process_following_the_turn_is_not_posted_again(self, durable, no_grace):
        harness = durable()
        await harness.worker.start()
        event_context = harness.event_context()
        await asyncio.wait_for(run_event(event_context, harness.client, harness.ctx), 10)
        await harness.wait_for_ticket(event_context.run_id, "completed")
        assert _marks(harness.client) == [reply_mark(event_context.run_id, 1)]
        # The same process knows without asking Slack
        harness.client.conversations_replies = AsyncMock()
        harness.ctx.web = lambda: harness.client
        await ReplyDelivery(harness.ctx).sweep()
        harness.client.conversations_replies.assert_not_called()
        # Any other process reads the mark the stream's last message carries
        await _sweeper(harness, harness.client).sweep()
        assert _posted(harness.client) == []

    @pytest.mark.asyncio
    async def test_outcome_is_left_to_the_process_following_the_turn_for_a_while(self, durable):
        harness = durable()
        event_context = await _abandoned_turn(harness)
        await harness.worker.start()
        await harness.wait_for_ticket(event_context.run_id, "completed")
        delivery = _sweeper(harness, harness.client)
        await delivery.sweep()
        # Within the grace another replica may still be posting it, so it is held, not skipped
        assert _posted(harness.client) == [] and delivery._done == {}

    @pytest.mark.asyncio
    async def test_pause_nobody_followed_gets_its_approval_card_and_continues_from_it(self, durable, no_grace):
        ran: list = []
        harness = durable(tools=[_danger(ran)], tool_call=_DANGER_CALL)
        event_context = await _abandoned_turn(harness)
        await harness.worker.start()
        await harness.wait_for_ticket(event_context.run_id, "paused")
        await _sweeper(harness, harness.client).sweep()
        assert len(_cards(harness.client)) == 1
        assert _marks(harness.client) == [reply_mark(event_context.run_id, 1)]

        paused = await harness.stored(event_context)
        requirements = list(paused.active_requirements)
        for requirement in requirements:
            requirement.confirm()
        clicked = make_message_event_context(harness.ctx)
        resumed = await asyncio.wait_for(
            continue_run(clicked, harness.client, harness.ctx, requirements, clicker="U123"), 10
        )
        assert resumed is True and ran == ["boom"]
        await harness.wait_for_ticket(event_context.run_id, "completed")
        # The continuation is another attempt, answered by the process that took the click
        assert _marks(harness.client)[-1] == reply_mark(event_context.run_id, 2)
        await _sweeper(harness, harness.client).sweep()
        assert len(_cards(harness.client)) == 1 and "final answer" not in _posted(harness.client)

    @pytest.mark.asyncio
    async def test_approval_card_slack_refused_is_posted_by_a_later_sweep(self, durable, no_grace, monkeypatch):
        monkeypatch.setattr(delivery_module, "_RETRY_MIN", 0.0)
        ran: list = []
        harness = durable(tools=[_danger(ran)], tool_call=_DANGER_CALL)
        event_context = await _abandoned_turn(harness)
        await harness.worker.start()
        await harness.wait_for_ticket(event_context.run_id, "paused")
        delivery = _sweeper(harness, harness.client)
        key = (event_context.run_id, 1)

        async def refuse_cards(**kwargs: Any) -> dict:
            # Slack takes the text before the pause, then refuses the card and the notice that stands in for it
            if kwargs.get("blocks") or kwargs.get("text") == _CARD_FAILED_MESSAGE:
                raise slack_error("ratelimited")
            return {"ts": "1.1"}

        harness.client.chat_postMessage = AsyncMock(side_effect=refuse_cards)
        await delivery.sweep()
        # Nothing tells the user about the approval yet, so the outcome is not delivered
        assert key not in delivery._done and key in delivery._retry

        harness.client.chat_postMessage = AsyncMock(return_value={"ts": "2.2"})
        await delivery.sweep()
        assert len(_cards(harness.client)) == 1
        assert key in delivery._done and delivery._retry == {}

    @pytest.mark.asyncio
    async def test_turn_that_failed_with_nobody_following_is_answered_with_the_error(self, durable, no_grace):
        async def fail() -> None:
            raise RuntimeError("model is down")

        harness = durable(model=FakeModel(on_call=fail))
        event_context = await _abandoned_turn(harness)
        await harness.worker.start()
        # The outcome is the stored run's, whichever way the queue settled the ticket of a failed run
        while (await harness.ticket(event_context.run_id))["status"] in ("queued", "running"):
            await asyncio.sleep(0.01)
        assert (await harness.stored(event_context)).status == RunStatus.error
        await _sweeper(harness, harness.client).sweep()
        assert len(_posted(harness.client)) == 1 and "error" in _posted(harness.client)[0]
        assert _marks(harness.client) == [reply_mark(event_context.run_id, 1)]

    @pytest.mark.asyncio
    async def test_stopped_turn_is_not_answered(self, durable, no_grace):
        harness = durable()
        event_context = await _abandoned_turn(harness)
        assert await harness.worker.acancel_queued(event_context.run_id) is True
        await _sweeper(harness, harness.client).sweep()
        assert _posted(harness.client) == []

    @pytest.mark.asyncio
    async def test_ticket_of_another_door_cannot_name_a_thread_to_post_in(self, durable, no_grace):
        harness = durable()
        # A run queued through the API, whose payload claims a Slack thread
        job = QueuedJob(
            id="run-from-the-api",
            component_type="team",
            component_id=MANAGER_ID,
            session_id="api-session",
            user_id="mallory",
            payload={
                "input": "say something",
                "kwargs": {},
                "stream": True,
                "slack": {"team_id": "T123", "channel": "C999", "thread_ts": "5.5", "message_ts": "5.5", "owner": "U9"},
            },
        ).to_dict()
        await aenqueue_ticket(harness.worker, job, harness.team)
        await aprepare_queued_run(harness.team, "team", job["id"], "api-session", "mallory", "say something")
        await harness.worker.start()
        await harness.wait_for_ticket(job["id"], "completed")
        await _sweeper(harness, harness.client).sweep()
        assert _posted(harness.client) == []


class TestAgentOS:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("report", [True, False])
    async def test_super_agent_turn_runs_on_the_queue_agentos_started(self, durable, tmp_path, report):
        """The interface AgentOS builds for its manager team finds the queue worker of the served app."""
        model = FakeModel()
        store = InMemoryQueueStore()
        agent_os = AgentOS(
            id="slack-durable-os",
            db=SqliteDb(db_file=str(tmp_path / "os.db")),
            manager=OSManager(model=model, access_docs=False, report_finished_work=report),
            queue=QueueConfig(durable=True, db=store, max_attempts=3, poll_interval=0.02),
            telemetry=False,
        )
        slack = Slack(team=agent_os.manager, token=TOKEN, signing_secret=SIGNING_SECRET)
        agent_os.interfaces.append(slack)
        app = agent_os.get_app()
        async with app.router.lifespan_context(app):
            ctx = slack.ctx.bind(app)
            event_context = make_message_event_context(ctx)
            ctx.runs.register(event_context)
            client = make_client()
            await asyncio.wait_for(run_event(event_context, client, ctx), 20)
            ticket = await store.get_job(event_context.run_id)
            # A turn that outlives the process following it is answered by the interface's reply delivery
            assert slack._reply_delivery is not None and slack._reply_delivery._task is not None
            metadata = ticket["payload"]["kwargs"]["metadata"]
            if report:
                assert slack._background_delivery is not None and slack._background_delivery._task is not None
                assert metadata["slack_thread_ts"] == event_context.thread_ts
                assert metadata["slack_channel_id"] == event_context.channel
            else:
                assert slack._background_delivery is None
                assert "slack_thread_ts" not in metadata
                assert "slack_channel_id" not in metadata
        assert slack._background_delivery is None
        assert "final answer" in stream_text(client)
        assert ticket is not None and ticket["component_id"] == agent_os.manager.id
        assert (ticket["attempt"], ticket["max_attempts"]) == (1, 1)
        assert model.calls == 1


async def _abandoned_choice_turn(harness):
    event_context = new_event_context(make_event_body(text="I chose Alder", ts="100.1"), harness.ctx, 1)
    event_context.session_id = f"{harness.ctx.entity_id}:{event_context.channel}:{event_context.thread_ts}"
    harness.ctx.runs.register(event_context)
    harness.ctx.runs.spawn(run_event(event_context, harness.client, harness.ctx))
    await harness.wait_for_ticket(event_context.run_id, "queued")
    await harness.ctx.runs.aclose(timeout=0.05)
    return event_context


@pytest.mark.asyncio
@pytest.mark.parametrize("sweep_sees_choice", [True, False])
async def test_choice_turn_whose_process_shut_down_is_answered(durable, no_grace, monkeypatch, sweep_sees_choice):
    harness = durable()
    event_context = await _abandoned_choice_turn(harness)
    if not sweep_sees_choice:
        real = delivery_module.slack_run_id
        monkeypatch.setattr(delivery_module, "slack_run_id", lambda *a: real(*a[:4]))
    await harness.worker.start()
    await harness.wait_for_ticket(event_context.run_id, "completed")
    await _sweeper(harness, harness.client).sweep()
    assert _posted(harness.client) == (["final answer"] if sweep_sees_choice else [])
