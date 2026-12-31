"""The parts a run uses to be stopped by a steer: the managers' wait, RunInterrupt and the stoppable await."""

import asyncio
import json
import threading
from types import SimpleNamespace
from typing import AsyncIterator, Iterable, List

import pytest

from agno.exceptions import RunInterrupted
from agno.models.message import Message
from agno.run import steer as steer_module
from agno.run.steer import (
    RunInterrupt,
    ToolBatchInterrupt,
    ainterruptible,
    arun_interruptible,
    asteer_run,
    steer_run,
    stored_steers,
    uninterrupted,
)
from agno.run.steering_management import BaseRunSteeringManager, InMemoryRunSteeringManager, RunSteer

RUN_ID = "r1"


@pytest.fixture(autouse=True)
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    return fresh


async def _never_returns(awaitable) -> bool:
    try:
        await asyncio.wait_for(awaitable, 0.05)
    except asyncio.TimeoutError:
        return True
    return False


# -- Sending ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_steer_carries_whether_it_interrupts(manager: InMemoryRunSteeringManager):
    plain = steer_run(RUN_ID, "wait for the batch")
    now = await asteer_run(RUN_ID, "stop now", interrupt=True)

    assert [(s.id, s.interrupt) for s in manager.get_pending_steers(RUN_ID)] == [(plain.id, False), (now.id, True)]


# -- In-memory manager --------------------------------------------------------


@pytest.mark.asyncio
async def test_in_memory_wait_returns_a_pending_interrupt_at_once(manager: InMemoryRunSteeringManager):
    manager.add_steer(RUN_ID, RunSteer(content="plain", id="plain"))
    manager.add_steer(RUN_ID, RunSteer(content="stop", id="stop", interrupt=True))

    assert await asyncio.wait_for(manager.await_interrupt(RUN_ID), 1) == ["stop"]


@pytest.mark.asyncio
async def test_in_memory_wait_ignores_plain_steers_seen_ones_and_other_runs(manager: InMemoryRunSteeringManager):
    manager.add_steer(RUN_ID, RunSteer(content="plain"))
    manager.add_steer(RUN_ID, RunSteer(content="stop", id="seen", interrupt=True))
    manager.add_steer("other", RunSteer(content="stop", interrupt=True))

    assert await _never_returns(manager.await_interrupt(RUN_ID, {"seen"}))
    # Nothing is left waiting once the wait is over.
    assert manager._waiters == {}


@pytest.mark.parametrize("from_thread", [False, True])
@pytest.mark.asyncio
async def test_in_memory_wait_is_woken_by_the_steer(manager: InMemoryRunSteeringManager, from_thread: bool):
    waiting = asyncio.create_task(manager.await_interrupt(RUN_ID))
    await asyncio.sleep(0)
    assert not waiting.done()

    steer = RunSteer(content="stop", interrupt=True)
    if from_thread:
        thread = threading.Thread(target=manager.add_steer, args=(RUN_ID, steer))
        thread.start()
        thread.join()
    else:
        manager.add_steer(RUN_ID, steer)

    assert await asyncio.wait_for(waiting, 1) == [steer.id]
    assert manager._waiters == {}


@pytest.mark.asyncio
async def test_in_memory_wait_is_not_woken_for_good_by_a_plain_steer(manager: InMemoryRunSteeringManager):
    waiting = asyncio.create_task(manager.await_interrupt(RUN_ID))
    await asyncio.sleep(0)
    manager.add_steer(RUN_ID, RunSteer(content="plain"))
    await asyncio.sleep(0.02)
    assert not waiting.done()

    manager.add_steer(RUN_ID, RunSteer(content="stop", id="stop", interrupt=True))
    assert await asyncio.wait_for(waiting, 1) == ["stop"]


# -- A manager that cannot be notified ----------------------------------------


class _PollingManager(BaseRunSteeringManager):
    """The base class's wait, over a list."""

    interrupt_poll_seconds = 0.01

    def __init__(self) -> None:
        self.steers: List[RunSteer] = []
        self.reads = 0

    def add_steer(self, run_id: str, steer: RunSteer) -> None:
        self.steers.append(steer)

    async def aadd_steer(self, run_id: str, steer: RunSteer) -> None:
        self.steers.append(steer)

    def get_pending_steers(self, run_id: str) -> List[RunSteer]:
        return list(self.steers)

    async def aget_pending_steers(self, run_id: str) -> List[RunSteer]:
        self.reads += 1
        return list(self.steers)

    def ack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        pass

    async def aack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        pass

    def drop_steers(self, run_id: str) -> int:
        return 0

    async def adrop_steers(self, run_id: str) -> int:
        return 0


@pytest.mark.asyncio
async def test_default_wait_looks_until_an_interrupt_is_pending():
    polling = _PollingManager()
    waiting = asyncio.create_task(polling.await_interrupt(RUN_ID, {"seen"}))
    await asyncio.sleep(0.05)
    assert not waiting.done() and polling.reads > 1

    polling.add_steer(RUN_ID, RunSteer(content="plain"))
    polling.add_steer(RUN_ID, RunSteer(content="stop", id="seen", interrupt=True))
    await asyncio.sleep(0.05)
    assert not waiting.done()

    polling.add_steer(RUN_ID, RunSteer(content="stop", id="new", interrupt=True))
    assert await asyncio.wait_for(waiting, 1) == ["new"]


# -- Redis manager ------------------------------------------------------------


@pytest.fixture
def redis_manager():
    fakeredis = pytest.importorskip("fakeredis")
    from agno.run.steering_management import RedisRunSteeringManager

    server = fakeredis.FakeServer()
    return RedisRunSteeringManager(
        redis_client=fakeredis.FakeRedis(server=server),
        async_redis_client=fakeredis.FakeAsyncRedis(server=server),
        interrupt_poll_seconds=0.01,
    )


@pytest.mark.asyncio
async def test_redis_keeps_whether_a_steer_interrupts(redis_manager):
    plain = RunSteer(content="plain", created_at=1.0)
    now = RunSteer(content="stop", created_at=2.0, interrupt=True)
    redis_manager.add_steer(RUN_ID, plain)
    await redis_manager.aadd_steer(RUN_ID, now)

    assert redis_manager.get_pending_steers(RUN_ID) == [plain, now]
    assert await redis_manager.aget_pending_steers(RUN_ID) == [plain, now]


def test_redis_reads_a_steer_stored_before_the_flag_existed(redis_manager):
    key = redis_manager._get_key(RUN_ID)
    stored = json.dumps({"id": "old", "content": "from an older process", "created_at": 1.0})
    redis_manager.redis_client.rpush(key, stored)

    assert redis_manager.get_pending_steers(RUN_ID) == [
        RunSteer(content="from an older process", id="old", created_at=1.0)
    ]


@pytest.mark.asyncio
async def test_redis_wait_sees_a_steer_added_through_another_client(redis_manager):
    waiting = asyncio.create_task(redis_manager.await_interrupt(RUN_ID))
    await asyncio.sleep(0.03)
    assert not waiting.done()

    # The sync client stands for another process.
    redis_manager.add_steer(RUN_ID, RunSteer(content="stop", id="stop", interrupt=True))

    assert await asyncio.wait_for(waiting, 1) == ["stop"]


# -- RunInterrupt -------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_interrupt_fires_once_for_a_steer(manager: InMemoryRunSteeringManager):
    interrupt = RunInterrupt(RUN_ID)
    assert await interrupt.acheck() is False
    manager.add_steer(RUN_ID, RunSteer(content="stop", interrupt=True))

    await asyncio.wait_for(interrupt.wait(), 1)
    assert interrupt.fired is True

    # The run acted on it: the same steer, still pending, does not stop it again.
    interrupt.reset()
    assert interrupt.fired is False
    assert await interrupt.acheck() is False
    assert await _never_returns(interrupt.wait())

    manager.add_steer(RUN_ID, RunSteer(content="stop again", interrupt=True))
    assert await interrupt.acheck() is True


@pytest.mark.asyncio
async def test_run_interrupt_skips_a_steer_that_is_already_in_the_messages(manager: InMemoryRunSteeringManager):
    manager.add_steer(RUN_ID, RunSteer(content="stop", id="taken", interrupt=True))
    messages = [Message(role="user", content="go")]
    interrupt = RunInterrupt(RUN_ID, messages)
    # The list is read when it waits, not when it is built: it is the list the run appends to.
    messages.append(Message(role="user", content="stop", id="taken"))

    assert await interrupt.acheck() is False
    assert await _never_returns(interrupt.wait())
    assert interrupt.fired is False


@pytest.mark.asyncio
async def test_a_fallback_call_is_stopped_by_a_steer_an_earlier_call_saw_and_did_not_take_in(
    manager: InMemoryRunSteeringManager,
):
    # A call that a steer stopped, and that failed before it took the steer in, leaves it waiting.
    # The fallback call that follows goes by its own messages, not by what was seen before it.
    from agno.models.fallback import _FallbackAttempt

    manager.add_steer(RUN_ID, RunSteer(content="stop", id="seen", interrupt=True))
    messages = [Message(role="user", content="go")]
    interrupt = RunInterrupt(RUN_ID, messages)
    assert await interrupt.acheck() is True
    interrupt.reset()
    assert await interrupt.acheck() is False

    attempt = _FallbackAttempt({"messages": messages, "interrupt": interrupt})
    of_attempt = attempt.kwargs["interrupt"]
    assert of_attempt is not interrupt and of_attempt.messages is attempt.messages
    assert of_attempt.interrupted is True
    assert await of_attempt.acheck() is True

    # Once the steer is in the turns that are kept, the call after it is not stopped by it again.
    messages.append(Message(role="user", content="stop", id="seen"))
    after = _FallbackAttempt({"messages": messages, "interrupt": interrupt}).kwargs["interrupt"]
    assert await after.acheck() is False


@pytest.mark.asyncio
async def test_run_interrupt_never_fires_without_a_run_id_or_on_a_manager_fault(monkeypatch):
    assert await _never_returns(RunInterrupt(None).wait())
    assert await RunInterrupt(None).acheck() is False

    class _Down(_PollingManager):
        async def aget_pending_steers(self, run_id: str) -> List[RunSteer]:
            raise ConnectionError("down")

    monkeypatch.setattr(steer_module, "_steering_manager", _Down())
    interrupt = RunInterrupt(RUN_ID)

    assert await _never_returns(interrupt.wait())
    assert await interrupt.acheck() is False
    assert interrupt.fired is False


# -- The stoppable await ------------------------------------------------------


class _Source:
    """An async generator that records how it ended."""

    def __init__(self, items: List[str], then: str = "end") -> None:
        self.items, self.then, self.ended = items, then, ""

    async def stream(self) -> AsyncIterator[str]:
        try:
            for item in self.items:
                yield item
            if self.then == "wait":
                await asyncio.Event().wait()
            if self.then == "fail":
                raise ValueError("provider failed")
            self.ended = "end"
        except asyncio.CancelledError:
            self.ended = "cancelled"
            raise


@pytest.mark.asyncio
async def test_interruptible_passes_everything_through_when_nothing_interrupts():
    source = _Source(["a", "b"])

    assert [item async for item in ainterruptible(source.stream(), RunInterrupt(RUN_ID))] == ["a", "b"]
    assert source.ended == "end"


@pytest.mark.asyncio
async def test_interruptible_raises_what_the_source_raises():
    received: List[str] = []

    with pytest.raises(ValueError, match="provider failed"):
        async for item in ainterruptible(_Source(["a"], then="fail").stream(), RunInterrupt(RUN_ID)):
            received.append(item)

    assert received == ["a"]


@pytest.mark.asyncio
async def test_interrupt_cancels_the_source_after_what_it_already_produced(manager: InMemoryRunSteeringManager):
    source = _Source(["a", "b"], then="wait")
    interrupt = RunInterrupt(RUN_ID)
    received: List[str] = []

    async def _consume() -> None:
        async for item in ainterruptible(source.stream(), interrupt):
            received.append(item)

    consuming = asyncio.create_task(_consume())
    await asyncio.sleep(0.02)
    assert received == ["a", "b"] and not consuming.done()

    manager.add_steer(RUN_ID, RunSteer(content="stop", interrupt=True))

    with pytest.raises(RunInterrupted):
        await asyncio.wait_for(consuming, 1)
    assert source.ended == "cancelled"
    assert interrupt.fired is True


@pytest.mark.asyncio
async def test_a_cancellation_of_the_caller_stays_a_cancellation(manager: InMemoryRunSteeringManager):
    source = _Source([], then="wait")

    async def _consume() -> None:
        async for _ in ainterruptible(source.stream(), RunInterrupt(RUN_ID)):
            pass

    consuming = asyncio.create_task(_consume())
    await asyncio.sleep(0.02)
    consuming.cancel()

    with pytest.raises(asyncio.CancelledError):
        await consuming
    assert source.ended == "cancelled"
    assert manager._waiters == {}


@pytest.mark.asyncio
async def test_run_interruptible_returns_the_result_or_is_interrupted(manager: InMemoryRunSteeringManager):
    async def _answer() -> str:
        return "answer"

    assert await arun_interruptible(_answer(), RunInterrupt(RUN_ID)) == "answer"

    cancelled: List[bool] = []

    async def _hangs() -> str:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return "never"

    manager.add_steer(RUN_ID, RunSteer(content="stop", interrupt=True))
    with pytest.raises(RunInterrupted):
        await asyncio.wait_for(arun_interruptible(_hangs(), RunInterrupt(RUN_ID)), 1)
    assert cancelled == [True]


# -- One tool batch -----------------------------------------------------------


@pytest.mark.asyncio
async def test_batch_interrupt_cancels_what_is_running_and_what_is_started_later(manager: InMemoryRunSteeringManager):
    batch = ToolBatchInterrupt(RunInterrupt(RUN_ID))
    finished = asyncio.ensure_future(asyncio.sleep(0, "done"))
    running = asyncio.ensure_future(asyncio.Event().wait())
    await asyncio.sleep(0)
    batch.watch([finished, running])

    manager.add_steer(RUN_ID, RunSteer(content="stop", interrupt=True))
    results = await asyncio.wait_for(asyncio.gather(finished, running, return_exceptions=True), 1)

    assert results[0] == "done" and isinstance(results[1], asyncio.CancelledError)
    assert batch.fired is True
    # The run was already interrupted when these were started.
    later = asyncio.ensure_future(asyncio.Event().wait())
    batch.watch([later])
    assert isinstance((await asyncio.gather(later, return_exceptions=True))[0], asyncio.CancelledError)
    await batch.aclose()


@pytest.mark.asyncio
async def test_batch_interrupt_stops_waiting_when_the_batch_is_over(manager: InMemoryRunSteeringManager):
    batch = ToolBatchInterrupt(RunInterrupt(RUN_ID))
    task = asyncio.ensure_future(asyncio.sleep(0, "done"))
    batch.watch([task])
    await task

    await batch.aclose()

    assert manager._waiters == {}


# -- What the stored run holds ------------------------------------------------


@pytest.mark.asyncio
async def test_work_that_holds_the_interrupt_back_is_stopped_once_it_has_ended(manager: InMemoryRunSteeringManager):
    # A member runs inside a call of its leader's batch, and starts tasks of its own in it.
    batch = ToolBatchInterrupt(RunInterrupt(RUN_ID))
    release = asyncio.Event()
    reached: List[str] = []

    async def _protected() -> None:
        with uninterrupted():
            await release.wait()
            reached.append("the end of the protected work")
        await asyncio.Event().wait()

    async def _member() -> None:
        await asyncio.ensure_future(_protected())

    holding = batch.start(_member())
    plain = batch.start(asyncio.Event().wait())
    batch.watch([holding, plain])
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    await asteer_run(RUN_ID, "stop", interrupt=True)
    await asyncio.gather(plain, return_exceptions=True)

    # The call that holds nothing back is stopped at once, the other one when its protected work is over.
    assert plain.cancelled() and not holding.done()
    release.set()
    await asyncio.gather(holding, return_exceptions=True)
    assert holding.cancelled() and reached == ["the end of the protected work"]
    await batch.aclose()


@pytest.mark.asyncio
async def test_holding_the_interrupt_back_does_not_hold_another_cancellation_back(manager: InMemoryRunSteeringManager):
    batch = ToolBatchInterrupt(RunInterrupt(RUN_ID))
    reached: List[str] = []

    async def _protected() -> None:
        with uninterrupted():
            await asyncio.Event().wait()
            reached.append("the end of the protected work")

    call = batch.start(_protected())
    batch.watch([call])
    await asyncio.sleep(0)

    # A cancelled run, a client that left: only a steer waits for the protected work.
    call.cancel()
    await asyncio.gather(call, return_exceptions=True)

    assert call.cancelled() and reached == []
    await batch.aclose()


@pytest.mark.asyncio
async def test_holding_the_interrupt_back_outside_a_tool_batch_does_nothing():
    with uninterrupted():
        await asyncio.sleep(0)


def test_a_stored_run_without_a_tool_result_holds_no_steer():
    # A retry starts such a run over from its input, so the steer must stay pending.
    db = SimpleNamespace(
        get_run=lambda run_id: SimpleNamespace(
            run_id=RUN_ID, messages=[Message(role="user", content="go"), Message(role="user", content="x", id="s1")]
        )
    )

    assert stored_steers(db, RUN_ID, "session", ["s1"]) == []


# -- The content of a streaming run -------------------------------------------


@pytest.mark.parametrize(
    "accumulated, interrupted, expected",
    [
        ("Let me check. Here is the long", "Here is the long", "Let me check. "),  # earlier text is kept
        ("Here is the long", "Here is the long", None),
        ("Here is the long", None, "Here is the long"),
        ("Here is the long", "", "Here is the long"),
        ("something else", "Here is the long", "something else"),  # not what was added up: left alone
        (None, "Here is the long", None),
        ({"word": "x"}, "x", {"word": "x"}),  # structured content is not text
    ],
)
def test_the_text_of_an_interrupted_call_is_taken_out_of_the_content(accumulated, interrupted, expected):
    from agno.run.steer import without_interrupted_text

    assert without_interrupted_text(accumulated, interrupted) == expected


@pytest.mark.asyncio
async def test_a_batch_that_is_left_stops_the_calls_still_running():
    unwound: List[str] = []

    async def _waits() -> str:
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            unwound.append("waits")
        return "never"

    async def _returns() -> str:
        return "done"

    batch = ToolBatchInterrupt(RunInterrupt(RUN_ID))
    waiting, finished = batch.start(_waits()), batch.start(_returns())
    batch.watch([waiting, finished])
    await asyncio.sleep(0.01)

    await batch.aclose()

    # The call was stopped and has unwound by the time the batch is closed. A call that ended keeps its result.
    assert waiting.cancelled() and unwound == ["waits"]
    assert finished.result() == "done"


@pytest.mark.parametrize("stopped_by", ["a steer", "the batch being left"])
@pytest.mark.asyncio
async def test_what_runs_in_a_call_can_tell_a_steer_from_another_cancellation(
    stopped_by: str, manager: InMemoryRunSteeringManager
):
    seen: List[bool] = []

    async def _member() -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            seen.append(steer_module.stopped_by_steer())
            raise

    async def _delegates() -> None:
        # What the call starts runs in it too, as the member of a team does
        await asyncio.create_task(_member())

    batch = ToolBatchInterrupt(RunInterrupt(RUN_ID))
    call = batch.start(_delegates())
    batch.watch([call])
    await asyncio.sleep(0.01)
    assert steer_module.stopped_by_steer() is False

    if stopped_by == "a steer":
        await asteer_run(RUN_ID, "stop", interrupt=True)
        await asyncio.gather(call, return_exceptions=True)
    await batch.aclose()

    assert call.cancelled()
    assert seen == [stopped_by == "a steer"]
