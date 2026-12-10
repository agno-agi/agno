"""A continue of a run whose queue ticket failed goes back on that ticket.

Each test runs a real Agent or Team on the real worker, loses the worker mid-run so the ticket is
swept to failed, and then continues the run through a real door: the HTTP continue endpoint or the
service behind the MCP continue_run tool. The continue must execute on a queue worker whatever the
caller asked for.
"""

import asyncio
import contextlib
import json
import uuid
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional

import httpx
import pytest
import pytest_asyncio

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.db.schemas.jobs import QueuedJob
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.models.base import Model
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.os import AgentOS
from agno.os.job_queue import (
    QueueWorker,
    acontinue_after_failure,
    araise_if_ticket_owns_continue,
    await_continued_leg,
    set_active_queue_worker,
)
from agno.run import RunStatus
from agno.run.concurrency import get_worker_ownership
from agno.run.status_persist import RunPersistOutcome, apersist_run_status
from agno.team.team import Team
from agno.tools import tool

RUN_ID = "r1"
SESSION_ID = "s1"
PLAN = [[("create_record", {"label": "A"})], [("slow_step", {})], [("finish", {})]]


class _TranscriptModel(Model):
    """Calls the first batch of the plan that has a tool with no result in the transcript, then answers."""

    def __init__(self, plan: List[List[tuple]]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._plan = plan
        self.fail_calls = 0

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        from agno.metrics import MessageMetrics

        if self.fail_calls:
            self.fail_calls -= 1
            raise RuntimeError("model unavailable")
        messages = kwargs.get("messages") or (args[0] if args else [])
        done = [m.tool_name for m in messages if m.role == "tool"]
        response = ModelResponse(role="assistant")
        for batch in self._plan:
            if any(name not in done for name, _ in batch):
                response.tool_calls = [
                    {
                        "id": f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(call_args)},
                    }
                    for name, call_args in batch
                ]
                break
        else:
            response.content = "done"
            response.event = ModelResponseEvent.assistant_response.value
        response.response_usage = MessageMetrics(input_tokens=1, output_tokens=1, total_tokens=2)
        return response

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(args, kwargs)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(args, kwargs)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next(args, kwargs)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next(args, kwargs)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()


class _Harness:
    """One component behind a real AgentOS app, one queue store, and a record of what the tools did."""

    def __init__(self, component_type: str = "agent"):
        self.component_type = component_type
        self.tool_calls: List[str] = []
        # The queue attempt each finish call ran under, or None when it ran outside a worker.
        self.finished_under_attempt: List[Optional[int]] = []
        self.slow_step_started = asyncio.Event()
        self.hold_second_slow_step: Optional[asyncio.Event] = None
        self.component: Any = self._component()
        self.store = InMemoryQueueStore()
        self.config = QueueConfig(
            durable=True, poll_interval=0.02, lock_grace_seconds=60, timeout_seconds=None, retry_delay_seconds=0
        )
        self.lost_worker = self._worker("lost-worker")
        self.worker = self._worker("live-worker")
        agents = [self.component] if component_type == "agent" else []
        teams = [self.component] if component_type == "team" else []
        self.app = AgentOS(agents=agents, teams=teams, telemetry=False).get_app()
        self.app.state.queue_worker = self.worker

    def _tools(self) -> List[Any]:
        @tool
        def create_record(label: str) -> str:
            """Create a record."""
            self.tool_calls.append("create_record")
            return f"record {label} created"

        @tool
        async def slow_step() -> str:
            """A step the first attempt never finishes."""
            self.tool_calls.append("slow_step")
            if self.tool_calls.count("slow_step") == 1:
                self.slow_step_started.set()
                await asyncio.Event().wait()
            self.slow_step_started.set()
            if self.hold_second_slow_step is not None:
                await self.hold_second_slow_step.wait()
            return "slow step done"

        @tool
        def finish(run_context: Any) -> str:
            """Finish."""
            self.tool_calls.append("finish")
            ownership = get_worker_ownership(run_context.run_id)
            self.finished_under_attempt.append(ownership.attempt if ownership is not None else None)
            return "finished"

        return [create_record, slow_step, finish]

    def _component(self) -> Any:
        if self.component_type == "team":
            return Team(
                id="component-1",
                model=_TranscriptModel(PLAN),
                members=[Agent(id="member", name="Member", model=_TranscriptModel([]), telemetry=False)],
                tools=self._tools(),
                db=InMemoryDb(),
                checkpoint="tool-batch",
                telemetry=False,
            )
        return Agent(
            id="component-1",
            model=_TranscriptModel(PLAN),
            tools=self._tools(),
            db=InMemoryDb(),
            checkpoint="tool-batch",
            telemetry=False,
        )

    def _worker(self, worker_id: str) -> QueueWorker:
        return QueueWorker(
            store=self.store,
            resolve_component=lambda ctype, cid: self.component if cid == "component-1" else None,
            config=self.config,
            worker_id=worker_id,
        )

    @property
    def continue_url(self) -> str:
        return f"/{self.component_type}s/component-1/runs/{RUN_ID}/continue"

    async def lose_worker_mid_run(self, stream: bool = False) -> None:
        """Run the only attempt until its second tool batch and stop it there, leaving the ticket running."""
        payload: Dict[str, Any] = {"input": "go", "kwargs": {}}
        if stream:
            payload["stream"] = True
        job = QueuedJob(
            id=RUN_ID,
            component_type=self.component_type,
            component_id="component-1",
            session_id=SESSION_ID,
            payload=payload,
            max_attempts=1,
        )
        await self.store.enqueue_job(job.to_dict())
        claimed = await self.store.claim_job("lost-worker")
        assert claimed is not None
        attempt = asyncio.create_task(self.lost_worker._execute_claimed(claimed))
        await asyncio.wait_for(self.slow_step_started.wait(), timeout=5)
        self.slow_step_started.clear()
        ownership = get_worker_ownership(RUN_ID)
        assert ownership is not None
        ownership.cancellation_cause = "lease_lost"
        attempt.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await attempt

    async def fail_the_ticket(self) -> None:
        """The lease expires and the sweeper fails the ticket: the state a person finds and retries."""
        self.store._jobs[RUN_ID]["locked_at"] -= 1000
        await self.worker._sweep_exhausted()
        assert (await self.ticket())["status"] == "failed"
        assert (await self.stored_run()).status == RunStatus.error

    async def ticket(self) -> Dict[str, Any]:
        ticket = await self.store.get_job(RUN_ID)
        assert ticket is not None
        return ticket

    async def stored_run(self) -> Any:
        return await self.component.aget_run_output(RUN_ID, SESSION_ID)

    async def wait_for_ticket(self, status: str) -> Dict[str, Any]:
        async def poll() -> Dict[str, Any]:
            while True:
                ticket = await self.ticket()
                if ticket["status"] == status:
                    return ticket
                await asyncio.sleep(0.01)

        return await asyncio.wait_for(poll(), timeout=5)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test")


@pytest_asyncio.fixture
async def failed(request: pytest.FixtureRequest):
    """A run whose only attempt was lost and whose ticket was swept to failed, with a live worker running."""
    harness = _Harness(getattr(request, "param", "agent"))
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    await harness.worker.start()
    try:
        yield harness
    finally:
        await harness.worker.stop()


def _form(**fields: Any) -> Dict[str, str]:
    return {"session_id": SESSION_ID, **{name: str(value).lower() for name, value in fields.items()}}


@pytest.mark.parametrize("failed", ["agent", "team"], indirect=True)
@pytest.mark.asyncio
async def test_plain_continue_runs_on_a_worker_and_returns_the_finished_run(failed: _Harness):
    async with failed.client() as client:
        response = await client.post(failed.continue_url, data=_form(stream=False, background=False))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "COMPLETED"
    assert failed.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]
    assert failed.finished_under_attempt == [2]
    ticket = await failed.ticket()
    assert (ticket["status"], ticket["attempt"]) == ("completed", 2)
    assert (await failed.stored_run()).status == RunStatus.completed


@pytest.mark.asyncio
async def test_background_continue_is_accepted_and_runs_on_a_worker(failed: _Harness):
    async with failed.client() as client:
        response = await client.post(failed.continue_url, data=_form(stream=False, background=True))

    assert response.status_code == 202, response.text
    assert response.json() == {"run_id": RUN_ID, "session_id": SESSION_ID, "status": "PENDING"}
    await failed.wait_for_ticket("completed")
    assert failed.finished_under_attempt == [2]
    assert failed.tool_calls.count("create_record") == 1


@pytest.mark.asyncio
async def test_continue_behind_another_turn_of_its_session_says_what_it_waits_for():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    harness.store._jobs[RUN_ID]["payload"].update(serialize_session=True, session_seq=1)
    other_turn = QueuedJob(
        id="r2",
        component_type="agent",
        component_id="component-1",
        session_id=SESSION_ID,
        payload={"input": "next", "kwargs": {}, "serialize_session": True, "session_seq": 2},
    )
    await harness.store.enqueue_job(other_turn.to_dict())

    # No worker is running: the continue stays behind the other turn.
    async with harness.client() as client:
        response = await client.post(harness.continue_url, data=_form(stream=False, background=True))

    assert response.status_code == 202, response.text
    assert response.json() == {"run_id": RUN_ID, "session_id": SESSION_ID, "status": "PENDING", "waiting_on": "r2"}


@pytest.mark.parametrize("failed", ["agent", "team"], indirect=True)
@pytest.mark.parametrize(
    "fields",
    [{"input": "also email Bob", "additional_instructions": "be brief"}, {"replace_original": True}],
    ids=["additional_instructions with input", "replace_original without regenerate"],
)
@pytest.mark.parametrize("background", [False, True])
@pytest.mark.asyncio
async def test_fields_the_inline_continue_refuses_are_refused_here_too(
    failed: _Harness, fields: Dict[str, Any], background: bool
):
    async with failed.client() as client:
        response = await client.post(failed.continue_url, data=_form(stream=False, background=background, **fields))

    assert response.status_code == 400, response.text
    assert (await failed.ticket())["status"] == "failed"
    assert failed.tool_calls == ["create_record", "slow_step"]


@pytest.mark.parametrize("failed", ["agent", "team"], indirect=True)
@pytest.mark.asyncio
async def test_streaming_continue_of_a_run_submitted_without_streaming_is_refused(failed: _Harness):
    async with failed.client() as client:
        streaming = await client.post(failed.continue_url, data=_form(stream=True, background=False))
        # Nothing ran outside a worker, so the next continue is the only execution.
        assert streaming.status_code == 409, streaming.text
        assert (await failed.ticket())["status"] == "failed"
        assert failed.tool_calls == ["create_record", "slow_step"]

        plain = await client.post(failed.continue_url, data=_form(stream=False, background=False))

    assert plain.status_code == 200, plain.text
    assert failed.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]
    assert failed.finished_under_attempt == [2]


@pytest.mark.asyncio
async def test_continue_survives_the_caller_going_away(failed: _Harness):
    failed.hold_second_slow_step = asyncio.Event()

    async with failed.client() as client:
        request = asyncio.create_task(client.post(failed.continue_url, data=_form(stream=False, background=False)))
        await asyncio.wait_for(failed.slow_step_started.wait(), timeout=5)
        request.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await request

    failed.hold_second_slow_step.set()
    ticket = await failed.wait_for_ticket("completed")
    assert ticket["attempt"] == 2
    assert failed.finished_under_attempt == [2]
    assert (await failed.stored_run()).status == RunStatus.completed


@pytest.mark.asyncio
async def test_continue_while_the_leg_runs_is_refused_and_nothing_runs_twice(failed: _Harness):
    failed.hold_second_slow_step = asyncio.Event()

    async with failed.client() as client:
        first = await client.post(failed.continue_url, data=_form(stream=False, background=True))
        await asyncio.wait_for(failed.slow_step_started.wait(), timeout=5)
        second = await client.post(failed.continue_url, data=_form(stream=False, background=False))

    assert first.status_code == 202
    # The leg is executing: the second caller is told so and nothing runs twice.
    assert second.status_code == 409
    assert int(second.headers["Retry-After"]) >= 1
    failed.hold_second_slow_step.set()
    await failed.wait_for_ticket("completed")
    assert failed.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]


@pytest.mark.asyncio
async def test_streaming_continue_tails_the_leg_a_worker_runs():
    import agno.os.event_streams as event_streams
    from agno.os.event_streams import InMemoryEventStream, set_event_stream
    from agno.os.managers import EventsBuffer, SSESubscriberManager

    original = event_streams._event_stream
    set_event_stream(InMemoryEventStream(events_buffer=EventsBuffer(), subscriber_manager=SSESubscriberManager()))
    harness = _Harness()
    try:
        await harness.lose_worker_mid_run(stream=True)
        await harness.fail_the_ticket()
        await harness.worker.start()

        async with harness.client() as client:
            response = await client.post(harness.continue_url, data=_form(stream=True, background=False))

        assert response.status_code == 200, response.text
        events = [line.split(": ", 1)[1] for line in response.text.splitlines() if line.startswith("event: ")]
        assert events[0] == "RunContinued"
        assert events[-1] == "RunCompleted"
        assert "RunStarted" not in events
        assert harness.finished_under_attempt == [2]
        assert (await harness.wait_for_ticket("completed"))["attempt"] == 2
    finally:
        await harness.worker.stop()
        event_streams._event_stream = original


@pytest.mark.asyncio
async def test_mcp_continue_runs_on_a_worker_and_returns_the_finished_run(failed: _Harness):
    from agno.os.services.runs import continue_paused_run

    set_active_queue_worker(failed.worker)
    try:
        result = await continue_paused_run(failed.component, run_id=RUN_ID, session_id=SESSION_ID)
    finally:
        set_active_queue_worker(None)

    assert result.status == RunStatus.completed
    assert failed.finished_under_attempt == [2]
    assert (await failed.ticket())["status"] == "completed"


@pytest.mark.asyncio
async def test_mcp_continue_no_worker_starts_is_returned_as_queued(monkeypatch: pytest.MonkeyPatch):
    import agno.os.job_queue as job_queue
    from agno.os.services.runs import continue_paused_run

    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    failed_words = (await harness.stored_run()).content
    wait = job_queue.await_continued_leg

    async def short_wait(*args: Any, **kwargs: Any) -> bool:
        return await wait(*args, start_timeout=0.1, **kwargs)

    monkeypatch.setattr(job_queue, "await_continued_leg", short_wait)
    set_active_queue_worker(harness.worker)
    try:
        result = await continue_paused_run(harness.component, run_id=RUN_ID, session_id=SESSION_ID)
    finally:
        set_active_queue_worker(None)

    assert (await harness.ticket())["status"] == "queued"
    assert result.status == RunStatus.pending
    assert failed_words and failed_words not in result.content
    assert "queued" in result.content


@pytest.mark.asyncio
async def test_run_row_reads_pending_from_the_moment_the_continue_is_accepted(monkeypatch: pytest.MonkeyPatch):
    import agno.run.status_persist as status_persist

    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    writes: List[Dict[str, Any]] = []

    async def recording(*args: Any, **kwargs: Any) -> Any:
        writes.append({"fields": kwargs.get("fields"), "expected_attempt": kwargs.get("expected_attempt")})
        return status_persist.RunPersistOutcome.UPDATED

    monkeypatch.setattr(status_persist, "apersist_run_status", recording)

    # No worker is running: only the accepting door can have written.
    accepted = await acontinue_after_failure(
        harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {"continue_from": "end"}
    )

    assert accepted is not None and accepted["outcome"] == "queued"
    assert writes == [{"fields": {"status": "PENDING"}, "expected_attempt": 1}]

    # The worker stamps the leg again under its own attempt, so a row that was cancelled since is honored.
    writes.clear()
    claimed = await harness.store.claim_job("live-worker")
    await harness.worker._execute_claimed(claimed)  # type: ignore[arg-type]
    assert writes[:2] == [
        {"fields": {"queue_attempt": 2}, "expected_attempt": 2},
        {"fields": {"status": "RUNNING", "error_cause": None}, "expected_attempt": 2},
    ]


@pytest.mark.asyncio
async def test_in_memory_run_row_reads_pending_right_after_the_continue_is_accepted():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    harness.store._jobs[RUN_ID]["payload"].update(serialize_session=True, session_seq=1)
    other_turn = QueuedJob(
        id="r2",
        component_type="agent",
        component_id="component-1",
        session_id=SESSION_ID,
        payload={"input": "next", "kwargs": {}, "serialize_session": True, "session_seq": 2},
    )
    await harness.store.enqueue_job(other_turn.to_dict())

    # No worker is running: only the accepting door can have written the row.
    async with harness.client() as client:
        accepted = await client.post(harness.continue_url, data=_form(stream=False, background=True))
        polled = await client.get(f"/agents/component-1/runs/{RUN_ID}", params={"session_id": SESSION_ID})

    assert accepted.status_code == 202, accepted.text
    assert polled.status_code == 200, polled.text
    assert (polled.json()["status"], polled.json().get("waiting_on")) == ("PENDING", "r2")
    stored = harness.component.db.get_run(RUN_ID, deserialize=False)
    assert (stored["status"], stored["queue_attempt"]) == ("PENDING", 1)


@pytest.mark.asyncio
async def test_in_memory_stale_attempt_cannot_write_over_the_leg_that_replaced_it():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    accepted = await acontinue_after_failure(
        harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {"continue_from": "end"}
    )
    assert accepted is not None and accepted["outcome"] == "queued"
    harness.hold_second_slow_step = asyncio.Event()
    claimed = await harness.store.claim_job("live-worker")
    leg = asyncio.create_task(harness.worker._execute_claimed(claimed))  # type: ignore[arg-type]
    await asyncio.wait_for(harness.slow_step_started.wait(), timeout=5)

    # The failed attempt writes late, as the accepting door does when a worker claimed first.
    late = await apersist_run_status(
        harness.component, "agent", SESSION_ID, RUN_ID, {"status": "PENDING"}, expected_attempt=1
    )

    assert late is RunPersistOutcome.STALE_ATTEMPT
    stored = harness.component.db.get_run(RUN_ID, deserialize=False)
    assert (stored["status"], stored["queue_attempt"]) == ("RUNNING", 2)
    harness.hold_second_slow_step.set()
    await leg
    assert (await harness.stored_run()).status == RunStatus.completed


@pytest.mark.asyncio
async def test_second_continue_before_a_worker_claims_joins_the_first():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()

    async def accept(text: str) -> Any:
        return await acontinue_after_failure(
            harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {"input": text}
        )

    first, second = await accept("first"), await accept("second")

    assert (first["outcome"], second["outcome"]) == ("queued", "attach")
    ticket = await harness.ticket()
    assert ticket["payload"]["continue"]["input"] == "first"
    assert (ticket["attempt"], ticket["max_attempts"]) == (1, 2)


@pytest.mark.asyncio
async def test_second_continue_joins_the_first_when_the_row_already_reads_pending():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()

    async def accept() -> Any:
        return await acontinue_after_failure(
            harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {}
        )

    first = await accept()
    # What a database with the fenced status write holds after the first accept.
    row = await harness.stored_run()
    row.status = RunStatus.pending

    async def pending_row(*args: Any, **kwargs: Any) -> Any:
        return row

    harness.component.aget_run_output = pending_row
    second = await accept()

    assert (first["outcome"], second["outcome"]) == ("queued", "attach")


@pytest.mark.asyncio
async def test_run_still_held_by_a_worker_is_refused_with_the_time_left_on_its_lease():
    harness = _Harness()
    await harness.lose_worker_mid_run()

    # The lease has not expired: nothing can tell a lost worker from a slow one yet.
    assert (
        await acontinue_after_failure(
            harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {}
        )
        is None
    )
    with pytest.raises(Exception) as refused:
        await araise_if_ticket_owns_continue(harness.worker, RUN_ID, "agent", "component-1")

    assert refused.value.status_code == 409  # type: ignore[attr-defined]
    assert 1 <= int(refused.value.headers["Retry-After"]) <= 60  # type: ignore[attr-defined]
    assert harness.tool_calls == ["create_record", "slow_step"]


@pytest.mark.asyncio
async def test_run_with_no_ticket_is_continued_as_before():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    # The same failed run, as it looks once retention has removed its ticket.
    del harness.store._jobs[RUN_ID]

    assert (
        await acontinue_after_failure(
            harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {}
        )
        is None
    )


class TestStore:
    @staticmethod
    async def _failed(store: InMemoryQueueStore, job_id: str = "j1", **payload: Any) -> None:
        job = QueuedJob(
            id=job_id,
            component_type="agent",
            component_id="a1",
            session_id=SESSION_ID,
            payload={"input": "hi", "kwargs": {}, **payload},
        )
        await store.enqueue_job(job.to_dict())
        claimed = await store.claim_job("w1")
        assert claimed is not None
        assert await store.complete_job(job_id, "w1", claimed["attempt"], "failed", "worker lost")

    @pytest.mark.asyncio
    async def test_failed_ticket_is_flipped_only_when_asked(self):
        store = InMemoryQueueStore()
        await self._failed(store)

        assert (await store.continue_job("j1", {"a": 1}))["outcome"] == "conflict"
        flipped = await store.continue_job("j1", {"a": 1}, from_failed=True)

        assert flipped["outcome"] == "queued"
        job = flipped["job"]
        assert (job["status"], job["attempt"], job["max_attempts"]) == ("queued", 1, 2)
        assert job["payload"]["continue"] == {"a": 1, "leg_attempt": 2}
        assert job["payload"]["input"] == "hi"

    @pytest.mark.parametrize("status", ["completed", "cancelled"])
    @pytest.mark.asyncio
    async def test_finished_or_cancelled_ticket_is_never_flipped(self, status: str):
        store = InMemoryQueueStore()
        await self._failed(store)
        store._jobs["j1"]["status"] = status

        assert (await store.continue_job("j1", {}, from_failed=True))["outcome"] == "conflict"

    @pytest.mark.asyncio
    async def test_flipped_ticket_rejoins_its_session_behind_the_live_turns(self):
        store = InMemoryQueueStore()
        await self._failed(store, serialize_session=True, session_seq=1)
        later = QueuedJob(
            id="j2",
            component_type="agent",
            component_id="a1",
            session_id=SESSION_ID,
            payload={"input": "next", "kwargs": {}, "serialize_session": True, "session_seq": 2},
        )
        await store.enqueue_job(later.to_dict())

        flipped = await store.continue_job("j1", {}, from_failed=True)

        assert flipped["job"]["payload"]["session_seq"] > (await store.get_job("j2"))["payload"]["session_seq"]  # type: ignore[index]


@pytest.mark.asyncio
async def test_requeue_of_a_lost_continued_leg_uses_the_continue_input_once():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    harness.hold_second_slow_step = asyncio.Event()
    accepted = await acontinue_after_failure(
        harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {"input": "also email Bob"}
    )
    assert accepted is not None and accepted["outcome"] == "queued"

    # The continued leg is lost too, and its ticket is failed after its one execution.
    claimed = await harness.store.claim_job("lost-worker")
    leg = asyncio.create_task(harness.lost_worker._execute_claimed(claimed))  # type: ignore[arg-type]
    await asyncio.wait_for(harness.slow_step_started.wait(), timeout=5)
    ownership = get_worker_ownership(RUN_ID)
    assert ownership is not None
    ownership.cancellation_cause = "lease_lost"
    leg.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await leg
    await harness.fail_the_ticket()

    assert await harness.store.requeue_job(RUN_ID)
    harness.hold_second_slow_step.set()
    claimed = await harness.store.claim_job("live-worker")
    await harness.worker._execute_claimed(claimed)  # type: ignore[arg-type]

    run = await harness.stored_run()
    assert run.status == RunStatus.completed
    assert [m.content for m in run.messages if m.role == "user"] == ["go", "also email Bob"]
    assert harness.tool_calls.count("create_record") == 1


@pytest.mark.parametrize("role", ["user", "human"])
@pytest.mark.asyncio
async def test_requeue_of_a_failed_continued_leg_does_not_add_its_input_again(role: str):
    harness = _Harness()
    harness.component.user_message_role = role
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    accepted = await acontinue_after_failure(
        harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {"input": "also email Bob"}
    )
    assert accepted is not None and accepted["outcome"] == "queued"

    # The leg saves the run with its input, then fails on its own.
    harness.component.model.fail_calls = 1
    claimed = await harness.store.claim_job("live-worker")
    await harness.worker._execute_claimed(claimed)  # type: ignore[arg-type]
    assert (await harness.ticket())["status"] == "failed"
    assert [m.content for m in (await harness.stored_run()).messages if m.role == role] == ["go", "also email Bob"]

    assert await harness.store.requeue_job(RUN_ID)
    claimed = await harness.store.claim_job("live-worker")
    await harness.worker._execute_claimed(claimed)  # type: ignore[arg-type]

    run = await harness.stored_run()
    assert run.status == RunStatus.completed
    assert [m.content for m in run.messages if m.role == role] == ["go", "also email Bob"]


@pytest.mark.asyncio
async def test_accept_does_not_reopen_the_stream_of_a_leg_that_already_ended():
    import agno.os.event_streams as event_streams
    from agno.os.event_streams import InMemoryEventStream, get_event_stream, set_event_stream
    from agno.os.managers import EventsBuffer, SSESubscriberManager

    original = event_streams._event_stream
    set_event_stream(InMemoryEventStream(events_buffer=EventsBuffer(), subscriber_manager=SSESubscriberManager()))
    harness = _Harness()
    try:
        await harness.lose_worker_mid_run(stream=True)
        await harness.fail_the_ticket()
        continue_job = harness.store.continue_job

        async def fast_worker(*args: Any, **kwargs: Any) -> Dict[str, Any]:
            # A worker claims the leg and fails it before the accepting door reopens the stream.
            result = await continue_job(*args, **kwargs)
            await get_event_stream().begin_attempt(RUN_ID, 2)
            await get_event_stream().complete_run(RUN_ID, RunStatus.error)
            return result

        harness.store.continue_job = fast_worker  # type: ignore[method-assign]
        accepted = await acontinue_after_failure(
            harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {}, True
        )

        assert accepted is not None and accepted["outcome"] == "queued"
        assert await get_event_stream().get_run_status(RUN_ID) == RunStatus.error
    finally:
        event_streams._event_stream = original


@pytest.mark.asyncio
async def test_company_task_run_is_not_continued_on_its_ticket():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()
    harness.store._jobs[RUN_ID]["payload"]["company_task_id"] = "task-1"

    accepted = await acontinue_after_failure(
        harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {}
    )

    assert accepted is None
    assert (await harness.ticket())["status"] == "failed"


@pytest.mark.asyncio
async def test_store_that_cannot_flip_a_failed_ticket_is_declined():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()

    async def continue_job(job_id: str, continue_payload: Dict[str, Any]) -> Dict[str, Any]:
        raise AssertionError("never called")

    harness.store.continue_job = continue_job  # type: ignore[method-assign,assignment]

    assert (
        await acontinue_after_failure(
            harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {}
        )
        is None
    )
    assert (await harness.ticket())["status"] == "failed"


@pytest.mark.asyncio
async def test_type_error_inside_a_store_is_not_taken_for_an_old_store():
    harness = _Harness()
    await harness.lose_worker_mid_run()
    await harness.fail_the_ticket()

    async def continue_job(job_id: str, continue_payload: Dict[str, Any], from_failed: bool = False) -> Any:
        raise TypeError("bad row")

    harness.store.continue_job = continue_job  # type: ignore[method-assign]

    with pytest.raises(TypeError, match="bad row"):
        await acontinue_after_failure(
            harness.worker, harness.component, "agent", "component-1", RUN_ID, SESSION_ID, None, {}
        )


class _Component:
    def __init__(self, *statuses: RunStatus):
        self._statuses = list(statuses)

    async def aget_run_output(self, run_id: str, session_id: Optional[str] = None, user_id: Optional[str] = None):
        status = self._statuses.pop(0) if len(self._statuses) > 1 else self._statuses[0]
        return type("Run", (), {"status": status})()


class _Store:
    def __init__(self, *tickets: Optional[Dict[str, Any]]):
        self._tickets = list(tickets)

    async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        return self._tickets.pop(0) if len(self._tickets) > 1 else self._tickets[0]


class _Request:
    def __init__(self, gone: bool):
        self.gone = gone

    async def is_disconnected(self) -> bool:
        return self.gone


@pytest.mark.asyncio
async def test_wait_ends_when_the_caller_goes_away():
    worker = type("Worker", (), {"store": _Store({"status": "queued"})})()

    ended = await asyncio.wait_for(
        await_continued_leg(worker, _Component(RunStatus.running), RUN_ID, SESSION_ID, None, request=_Request(True)),
        timeout=1,
    )

    assert ended is False


@pytest.mark.asyncio
async def test_wait_gives_up_on_a_leg_no_worker_starts():
    worker = type("Worker", (), {"store": _Store({"status": "queued"})})()

    ended = await asyncio.wait_for(
        await_continued_leg(worker, _Component(RunStatus.running), RUN_ID, SESSION_ID, None, start_timeout=0.3),
        timeout=2,
    )

    assert ended is False


@pytest.mark.asyncio
async def test_wait_keeps_going_while_a_started_leg_runs():
    worker = type("Worker", (), {"store": _Store(*[{"status": "running"}] * 4, {"status": "completed"})})()

    ended = await asyncio.wait_for(
        await_continued_leg(worker, _Component(RunStatus.running), RUN_ID, SESSION_ID, None, start_timeout=0),
        timeout=5,
    )

    assert ended is True


@pytest.mark.asyncio
async def test_unreadable_ticket_is_not_taken_for_a_finished_leg():
    # The store cannot be read twice while the run row still says RUNNING, then the leg is found finished.
    worker = type("Worker", (), {"store": _Store(None, None, {"status": "completed"})})()
    component = _Component(RunStatus.running, RunStatus.running, RunStatus.completed)

    ended = await asyncio.wait_for(await_continued_leg(worker, component, RUN_ID, SESSION_ID, None), timeout=5)

    assert ended is True
    assert worker.store._tickets == [{"status": "completed"}]
