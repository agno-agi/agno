"""A queue retry resumes a checkpointed run from its last checkpoint.

Each test runs the first attempt on the real worker with a real Agent or Team, stops it while a
later tool batch is running, the way a worker that lost its lease is stopped, and then runs the
second attempt on another worker.
"""

import asyncio
import contextlib
import json
import uuid
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional

import pytest
from pydantic import BaseModel

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.db.schemas.jobs import QueuedJob
from agno.exceptions import RunNotContinuableError
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.models.base import Model
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.os.job_queue import QueueWorker
from agno.run import RunStatus
from agno.run.concurrency import get_worker_ownership
from agno.team.team import Team
from agno.tools import tool

RUN_ID = "r1"
SESSION_ID = "s1"


class _TranscriptModel(Model):
    """Calls the first batch of the plan that has a tool with no result in the transcript, then answers."""

    def __init__(self, plan: List[List[tuple]], fail_on_call: Optional[int] = None):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._plan = plan
        self._fail_on_call = fail_on_call
        self.calls = 0
        self.final_content = "done"
        # What each call was given: its response format and how many messages came from earlier turns.
        self.seen: List[Dict[str, Any]] = []

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        from agno.metrics import MessageMetrics

        self.calls += 1
        if self.calls == self._fail_on_call:
            raise RuntimeError("model unavailable")
        messages = kwargs.get("messages") or (args[0] if args else [])
        self.seen.append(
            {
                "response_format": kwargs.get("response_format"),
                "history": sum(1 for m in messages if m.from_history),
            }
        )
        done = [m.tool_name for m in messages if m.role == "tool" and not m.from_history]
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
            response.content = self.final_content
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


PLAN = [[("create_record", {"label": "A"})], [("slow_step", {})], [("finish", {})]]
APPROVAL_PLAN = [[("send_email", {"to": "a@example.com"})]]


class _Harness:
    """One component, one queue store, two workers, and a record of what the tools did."""

    def __init__(
        self,
        component_type: str = "agent",
        checkpoint: Optional[str] = "tool-batch",
        plan: Optional[List[List[tuple]]] = None,
        fail_on_call: Optional[int] = None,
        history: bool = False,
        component_options: Optional[Dict[str, Any]] = None,
        **config: Any,
    ):
        self.component_type = component_type
        self.history = history
        self.component_options = component_options or {}
        self.tool_calls: List[str] = []
        self.dependencies_seen: List[Any] = []
        self.second_batch_started = asyncio.Event()
        self.model = _TranscriptModel(plan or PLAN, fail_on_call=fail_on_call)
        self.component: Any = self._component(checkpoint)
        self.store = InMemoryQueueStore()
        settings: Dict[str, Any] = dict(durable=True, poll_interval=0.02, lock_grace_seconds=60, timeout_seconds=None)
        settings.update(retry_delay_seconds=0, **config)
        self.first_worker = self._worker("first-worker", QueueConfig(**settings))
        self.second_worker = self._worker("second-worker", QueueConfig(**settings))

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
                self.second_batch_started.set()
                await asyncio.Event().wait()
            return "slow step done"

        @tool
        def finish(run_context: Any) -> str:
            """Finish."""
            self.tool_calls.append("finish")
            self.dependencies_seen.append(run_context.dependencies)
            return "finished"

        @tool(requires_confirmation=True)
        def send_email(to: str) -> str:
            """Send an email."""
            self.tool_calls.append("send_email")
            return f"email sent to {to}"

        return [create_record, slow_step, finish, send_email]

    def _component(self, checkpoint: Optional[str]) -> Any:
        if self.component_type == "team":
            return Team(
                id="component-1",
                model=self.model,
                members=[Agent(id="member", name="Member", model=_TranscriptModel([]), telemetry=False)],
                tools=self._tools(),
                db=InMemoryDb(),
                checkpoint=checkpoint,  # type: ignore[arg-type]
                add_history_to_context=self.history,
                telemetry=False,
                **self.component_options,
            )
        return Agent(
            id="component-1",
            model=self.model,
            tools=self._tools(),
            db=InMemoryDb(),
            checkpoint=checkpoint,  # type: ignore[arg-type]
            add_history_to_context=self.history,
            telemetry=False,
            **self.component_options,
        )

    async def run_earlier_turn(self) -> None:
        """A finished turn in the same session, with no tool calls."""
        plan, self.model._plan = self.model._plan, []
        await self.component.arun("hello", session_id=SESSION_ID, run_id="r0")
        self.model._plan = plan

    def _worker(self, worker_id: str, config: QueueConfig) -> QueueWorker:
        return QueueWorker(
            store=self.store,
            resolve_component=lambda ctype, cid: self.component if cid == "component-1" else None,
            config=config,
            worker_id=worker_id,
        )

    async def enqueue(self, max_attempts: int = 2, **payload: Any) -> None:
        job = QueuedJob(
            id=RUN_ID,
            component_type=self.component_type,
            component_id="component-1",
            session_id=SESSION_ID,
            payload={"input": "go", "kwargs": {}, **payload},
            max_attempts=max_attempts,
        )
        await self.store.enqueue_job(job.to_dict())

    async def lose_first_worker_mid_run(self) -> None:
        """Run attempt 1 until its second tool batch, then stop it without letting it write anything more."""
        claimed = await self.store.claim_job("first-worker")
        assert claimed is not None
        attempt = asyncio.create_task(self.first_worker._execute_claimed(claimed))
        await asyncio.wait_for(self.second_batch_started.wait(), timeout=5)
        await self._stop(attempt)

    async def _stop(self, attempt: "asyncio.Task[None]") -> None:
        ownership = get_worker_ownership(RUN_ID)
        assert ownership is not None
        ownership.cancellation_cause = "lease_lost"
        attempt.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await attempt
        self.store._jobs[RUN_ID]["locked_at"] -= 1000

    async def run_second_attempt(self) -> Dict[str, Any]:
        claimed = await self.store.claim_job("second-worker")
        assert claimed is not None, "the ticket must be claimable again"
        await self.second_worker._execute_claimed(claimed)
        ticket = await self.store.get_job(RUN_ID)
        assert ticket is not None
        return ticket

    async def stored_run(self) -> Any:
        return await self.component.aget_run_output(RUN_ID, SESSION_ID)


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_reclaimed_run_resumes_from_its_last_checkpoint(component_type: str):
    harness = _Harness(component_type)
    await harness.enqueue()
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert harness.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]
    assert (ticket["status"], ticket["attempt"]) == ("completed", 2)
    run = await harness.stored_run()
    assert run.status == RunStatus.completed
    assert [m.content for m in run.messages if m.role == "tool"] == [
        "record A created",
        "slow step done",
        "finished",
    ]


@pytest.mark.asyncio
async def test_resume_is_not_written_to_the_ticket():
    harness = _Harness()
    await harness.enqueue()
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert "continue" not in ticket["payload"]


@pytest.mark.asyncio
async def test_run_without_checkpointing_starts_over():
    harness = _Harness(checkpoint=None)
    await harness.enqueue()
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert harness.tool_calls == ["create_record", "slow_step", "create_record", "slow_step", "finish"]
    assert ticket["status"] == "completed"


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_run_with_history_in_its_context_resumes(component_type: str):
    harness = _Harness(component_type, history=True)
    await harness.run_earlier_turn()
    await harness.enqueue()
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert harness.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]
    assert ticket["status"] == "completed"


@pytest.mark.asyncio
async def test_requeue_of_a_failed_run_resumes_from_its_last_checkpoint():
    harness = _Harness()
    await harness.enqueue(max_attempts=1)
    await harness.lose_first_worker_mid_run()
    await harness.second_worker._sweep_exhausted()
    assert (await harness.store.get_job(RUN_ID))["status"] == "failed"  # type: ignore[index]
    assert (await harness.stored_run()).status == RunStatus.error

    assert await harness.store.requeue_job(RUN_ID)
    ticket = await harness.run_second_attempt()

    assert harness.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]
    assert ticket["status"] == "completed"
    assert (await harness.stored_run()).status == RunStatus.completed


@pytest.mark.asyncio
async def test_run_that_failed_by_itself_resumes_on_its_retry():
    # The model's second call, the one after the first tool batch, fails once.
    harness = _Harness(plan=[[("create_record", {"label": "A"})], [("finish", {})]], fail_on_call=2)
    await harness.enqueue()
    claimed = await harness.store.claim_job("first-worker")
    await harness.first_worker._execute_claimed(claimed)  # type: ignore[arg-type]
    assert (await harness.store.get_job(RUN_ID))["status"] == "queued"  # type: ignore[index]

    ticket = await harness.run_second_attempt()

    assert harness.tool_calls == ["create_record", "finish"]
    assert ticket["status"] == "completed"


@pytest.mark.parametrize("error", [RuntimeError("boom"), RunNotContinuableError("cannot continue")])
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resume_that_raises_is_followed_by_a_run_from_the_input(component_type: str, error: Exception):
    harness = _Harness(component_type)
    await harness.enqueue(max_attempts=3)
    await harness.lose_first_worker_mid_run()

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise error

    harness.component.acontinue_run = refuse
    assert (await harness.run_second_attempt())["status"] == "queued"
    third = await harness.run_second_attempt()

    assert (third["status"], third["attempt"]) == ("completed", 3)
    assert harness.tool_calls == ["create_record", "slow_step", "create_record", "slow_step", "finish"]
    assert (await harness.stored_run()).status == RunStatus.completed


@pytest.mark.asyncio
async def test_resumed_run_that_fails_where_it_resumed_is_followed_by_a_run_from_the_input():
    # The model's third call is the first one of the resumed attempt.
    harness = _Harness(fail_on_call=3)
    await harness.enqueue(max_attempts=3)
    await harness.lose_first_worker_mid_run()

    assert (await harness.run_second_attempt())["status"] == "queued"
    third = await harness.run_second_attempt()

    assert (third["status"], third["attempt"]) == ("completed", 3)
    assert harness.tool_calls == ["create_record", "slow_step", "create_record", "slow_step", "finish"]


@pytest.mark.asyncio
async def test_resumed_run_that_fails_after_another_batch_is_resumed_again():
    # The model's fourth call comes after the resumed attempt finished the second tool batch.
    harness = _Harness(fail_on_call=4)
    await harness.enqueue(max_attempts=3)
    await harness.lose_first_worker_mid_run()

    assert (await harness.run_second_attempt())["status"] == "queued"
    third = await harness.run_second_attempt()

    assert (third["status"], third["attempt"]) == ("completed", 3)
    assert harness.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]


@pytest.mark.asyncio
async def test_resumed_attempt_is_marked_running_under_its_own_attempt(monkeypatch: pytest.MonkeyPatch):
    import agno.run.status_persist as status_persist

    writes: List[Dict[str, Any]] = []
    real = status_persist.apersist_run_status

    async def recording(*args: Any, **kwargs: Any) -> Any:
        writes.append({"fields": kwargs.get("fields"), "expected_attempt": kwargs.get("expected_attempt")})
        return await real(*args, **kwargs)

    harness = _Harness()
    await harness.enqueue()
    await harness.lose_first_worker_mid_run()
    monkeypatch.setattr(status_persist, "apersist_run_status", recording)

    await harness.run_second_attempt()

    assert writes[:2] == [
        {"fields": {"queue_attempt": 2}, "expected_attempt": 2},
        {"fields": {"status": "RUNNING", "error_cause": None}, "expected_attempt": 2},
    ]


@pytest.mark.asyncio
async def test_resumed_attempt_keeps_the_arguments_the_run_was_submitted_with():
    harness = _Harness()
    # replace_original is an extra field a run ignores and a continue refuses.
    await harness.enqueue(kwargs={"dependencies": {"tenant": "acme"}, "replace_original": True})
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert ticket["status"] == "completed"
    assert harness.tool_calls.count("create_record") == 1
    assert harness.dependencies_seen == [{"tenant": "acme"}]


class _Summary(BaseModel):
    company: str
    processed: bool


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resumed_attempt_keeps_the_options_the_run_was_submitted_with(component_type: str):
    harness = _Harness(component_type)
    harness.model.final_content = json.dumps({"answer": "ok"})
    await harness.run_earlier_turn()
    schema = {
        "type": "json_schema",
        "json_schema": {"name": "Out", "schema": {"type": "object", "properties": {"answer": {"type": "string"}}}},
    }
    # Both are off on the component: only the request asks for them.
    await harness.enqueue(kwargs={"output_schema": schema, "add_history_to_context": True})
    await harness.lose_first_worker_mid_run()
    first_attempt = list(harness.model.seen[1:])

    ticket = await harness.run_second_attempt()

    assert ticket["status"] == "completed"
    resumed = harness.model.seen[1 + len(first_attempt) :]
    assert first_attempt and resumed
    assert {str(call["response_format"]) for call in resumed} == {str(first_attempt[0]["response_format"])}
    assert first_attempt[0]["response_format"] is not None
    assert [call["history"] for call in resumed] == [2] * len(resumed)


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resumed_attempt_keeps_the_output_schema_of_its_component(component_type: str):
    harness = _Harness(component_type, component_options={"output_schema": _Summary})
    harness.model.final_content = json.dumps({"company": "Acme Corp", "processed": True})
    await harness.enqueue()
    await harness.lose_first_worker_mid_run()
    first_attempt = list(harness.model.seen)

    ticket = await harness.run_second_attempt()

    assert ticket["status"] == "completed"
    resumed = harness.model.seen[len(first_attempt) :]
    assert first_attempt[0]["response_format"] is not None
    assert {str(call["response_format"]) for call in resumed} == {str(first_attempt[0]["response_format"])}
    run = await harness.stored_run()
    assert run.content_type == "_Summary"


def _set_tenant(run_context: Any) -> None:
    run_context.dependencies = {**(run_context.dependencies or {}), "tenant": "acme"}


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resumed_attempt_runs_the_pre_hooks_again(component_type: str, stream: bool, event_stream: Any):
    harness = _Harness(component_type, component_options={"pre_hooks": [_set_tenant]})
    await harness.enqueue(**({"stream": True} if stream else {}))
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert ticket["status"] == "completed"
    # The tool of the resumed attempt sees what the pre-hook put on the run context.
    assert harness.dependencies_seen == [{"tenant": "acme"}]


class _FollowupModel(_TranscriptModel):
    """Answers the followups call with two suggestions."""

    def __init__(self) -> None:
        super().__init__([])
        self.final_content = json.dumps({"suggestions": ["one", "two"]})


@pytest.fixture
def event_stream() -> Iterator[Any]:
    """An event stream of this test's own."""
    import agno.os.event_streams as event_streams
    from agno.os.event_streams import InMemoryEventStream, set_event_stream
    from agno.os.managers import EventsBuffer, SSESubscriberManager

    original = event_streams._event_stream
    stream = InMemoryEventStream(events_buffer=EventsBuffer(), subscriber_manager=SSESubscriberManager())
    set_event_stream(stream)
    try:
        yield stream
    finally:
        event_streams._event_stream = original


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resumed_attempt_suggests_followups(component_type: str, stream: bool, event_stream: Any):
    followup_model = _FollowupModel()
    harness = _Harness(component_type, component_options={"followups": True, "followup_model": followup_model})
    await harness.enqueue(**({"stream": True} if stream else {}))
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert ticket["status"] == "completed"
    assert followup_model.calls == 1
    run = await harness.stored_run()
    assert run.followups == ["one", "two"]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resumed_attempt_counts_the_tool_calls_it_kept_toward_the_limit(
    component_type: str, stream: bool, event_stream: Any
):
    harness = _Harness(component_type, component_options={"tool_call_limit": 2})
    await harness.enqueue(**({"stream": True} if stream else {}))
    await harness.lose_first_worker_mid_run()

    ticket = await harness.run_second_attempt()

    assert ticket["status"] == "completed"
    # create_record was kept, so the resumed attempt has one call left: finish is refused.
    assert harness.tool_calls == ["create_record", "slow_step", "slow_step"]
    run = await harness.stored_run()
    refused = [m for m in run.messages if m.role == "tool" and m.tool_name == "finish"]
    assert len(refused) == 1 and refused[0].tool_call_error


@pytest.mark.asyncio
async def test_streaming_resume_keeps_the_events_of_the_first_attempt():
    import agno.os.event_streams as event_streams
    from agno.os.event_streams import InMemoryEventStream, set_event_stream
    from agno.os.managers import EventsBuffer, SSESubscriberManager

    original = event_streams._event_stream
    stream = InMemoryEventStream(events_buffer=EventsBuffer(), subscriber_manager=SSESubscriberManager())
    set_event_stream(stream)
    try:
        harness = _Harness()
        await harness.enqueue(stream=True)
        await harness.lose_first_worker_mid_run()
        before = [index for index, _ in await stream.replay(RUN_ID)]
        assert before

        ticket = await harness.run_second_attempt()

        after = [index for index, _ in await stream.replay(RUN_ID)]
        assert after[: len(before)] == before
        assert len(after) > len(before)
        assert harness.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]
        assert ticket["status"] == "completed"
        assert await stream.get_run_status(RUN_ID) == RunStatus.completed
    finally:
        event_streams._event_stream = original


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_reclaim_of_a_run_that_already_paused_parks_the_ticket(component_type: str):
    harness = _Harness(component_type, plan=APPROVAL_PLAN)
    await harness.enqueue()

    # Attempt 1 pauses for the approval and saves that, then is lost before it parks its ticket.
    paused = asyncio.Event()

    async def never_settles(*args: Any, **kwargs: Any) -> None:
        paused.set()
        await asyncio.Event().wait()

    harness.first_worker._asettle_ticket = never_settles  # type: ignore[method-assign]
    claimed = await harness.store.claim_job("first-worker")
    attempt = asyncio.create_task(harness.first_worker._execute_claimed(claimed))  # type: ignore[arg-type]
    await asyncio.wait_for(paused.wait(), timeout=5)
    await harness._stop(attempt)
    assert (await harness.stored_run()).status == RunStatus.paused

    ticket = await harness.run_second_attempt()

    assert (ticket["status"], ticket["attempt"]) == ("paused", 2)
    assert harness.model.calls == 1
    assert harness.tool_calls == []
    run = await harness.stored_run()
    assert run.status == RunStatus.paused
    assert [t.tool_name for t in run.tools or []] == ["send_email"]


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resume_endpoint_of_a_replica_that_saw_only_the_resumed_attempt_replays_the_whole_run(
    component_type: str, event_stream: Any
):
    import httpx

    from agno.os import AgentOS
    from agno.os.event_streams import InMemoryEventStream, set_event_stream
    from agno.os.managers import EventsBuffer, SSESubscriberManager

    harness = _Harness(component_type, component_options={"store_events": True})
    await harness.enqueue(stream=True)
    await harness.lose_first_worker_mid_run()
    # The second attempt runs on a replica whose stream has never seen the run.
    replica_stream = InMemoryEventStream(events_buffer=EventsBuffer(), subscriber_manager=SSESubscriberManager())
    set_event_stream(replica_stream)
    await harness.run_second_attempt()
    buffered = [index for index, _ in await replica_stream.replay(RUN_ID)]
    assert buffered[0] > 0

    components = {f"{component_type}s": [harness.component]}
    app = AgentOS(telemetry=False, **components).get_app()
    set_event_stream(replica_stream)
    app.state.queue_worker = harness.second_worker
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            f"/{component_type}s/component-1/runs/{RUN_ID}/resume", data={"session_id": SESSION_ID}
        )

    assert response.status_code == 200
    frames = [json.loads(line[len("data: ") :]) for line in response.text.splitlines() if line.startswith("data: ")]
    meta, events = frames[0], frames[1:]
    indices = [event["event_index"] for event in events]
    assert events[0]["event"].endswith("RunStarted")
    assert indices == sorted(set(indices))
    assert indices[-len(buffered) :] == buffered
    assert meta["total_events"] == len(events)
