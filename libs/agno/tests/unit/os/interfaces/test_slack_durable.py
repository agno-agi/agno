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
from agno.os import AgentOS, OSManager, event_streams
from agno.os.authz.provider import AuthorizationContext
from agno.os.event_streams import InMemoryEventStream
from agno.os.interfaces.slack import Slack, executor
from agno.os.interfaces.slack.executor import continue_run, run_event, stop_runs
from agno.os.job_queue import QueueWorker, aenqueue_ticket, aprepare_queued_run, set_active_queue_worker
from agno.os.managers import EventsBuffer, SSESubscriberManager
from agno.run.authorization import AUTHORIZATION_KEY, RunAuthorization
from agno.run.base import RunStatus
from agno.team import Team
from agno.tools import tool

from .conftest import SIGNING_SECRET, TOKEN, make_client, make_ctx, make_message_event_context
from .test_slack_executor import _DANGER_CALL, FakeModel, stream_text

MANAGER_ID = "superagent"


def _fresh_stream() -> InMemoryEventStream:
    """An event stream of its own, as each replica's in-memory one is."""
    return InMemoryEventStream(events_buffer=EventsBuffer(), subscriber_manager=SSESubscriberManager())


class Harness:
    """A Slack interface serving the manager team of an AgentOS that runs a durable queue."""

    def __init__(self, tmp_path: Any, tools: Optional[List[Any]] = None, tool_call: Optional[dict] = None):
        self.model = FakeModel(tool_call)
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
    loggers = [logging.getLogger(name) for name in ("agno", "agno-team")]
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
    async def test_reply_arrives_when_another_replica_runs_the_ticket(self, durable):
        harness = durable()
        event_context = harness.event_context()
        turn = asyncio.create_task(run_event(event_context, harness.client, harness.ctx))
        await harness.wait_for_ticket(event_context.run_id, "queued")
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


class TestAgentOS:
    @pytest.mark.asyncio
    async def test_super_agent_turn_runs_on_the_queue_agentos_started(self, durable, tmp_path):
        """The interface AgentOS builds for its manager team finds the queue worker of the served app."""
        model = FakeModel()
        store = InMemoryQueueStore()
        agent_os = AgentOS(
            id="slack-durable-os",
            db=SqliteDb(db_file=str(tmp_path / "os.db")),
            manager=OSManager(model=model, access_docs=False),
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
        assert "final answer" in stream_text(client)
        assert ticket is not None and ticket["component_id"] == agent_os.manager.id
        assert (ticket["attempt"], ticket["max_attempts"]) == (1, 1)
        assert model.calls == 1
