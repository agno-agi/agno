"""The steering managers, and the rule for when a run takes a steer in."""

from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest

from agno.models.message import Message
from agno.run import RunStatus
from agno.run import steer as steer_module
from agno.run.steer import (
    AsyncToolBatchCallback,
    ToolBatchCallback,
    ack_steers,
    asteer_run,
    astored_steers,
    atake_steers,
    drain_steers,
    steer_run,
    stored_steers,
    take_steers,
)
from agno.run.steering_management import BaseRunSteeringManager, InMemoryRunSteeringManager, RunSteer

RUN_ID = "r1"


@pytest.fixture(autouse=True)
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    """A fresh process manager per test."""
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    return fresh


def _run(requirements: List[object] = ()) -> SimpleNamespace:  # type: ignore[assignment]
    return SimpleNamespace(run_id=RUN_ID, requirements=list(requirements))


def _tool_batch(answered: bool = True) -> List[Message]:
    messages = [
        Message(role="user", content="go"),
        Message(role="assistant", tool_calls=[{"id": "call_1", "type": "function", "function": {"name": "t"}}]),
    ]
    if answered:
        messages.append(Message(role="tool", tool_call_id="call_1", content="done"))
    return messages


# -- In-memory manager --------------------------------------------------------


def test_steers_are_pending_oldest_first_until_acknowledged(manager):
    first, second = steer_run(RUN_ID, "first"), steer_run(RUN_ID, "second")

    assert [s.content for s in manager.get_pending_steers(RUN_ID)] == ["first", "second"]

    manager.ack_steers(RUN_ID, [first.id])
    assert [s.id for s in manager.get_pending_steers(RUN_ID)] == [second.id]

    manager.ack_steers(RUN_ID, [second.id, "unknown"])
    assert manager.get_pending_steers(RUN_ID) == []
    assert manager._steers == {}


@pytest.mark.asyncio
async def test_the_steers_of_a_run_are_dropped_together(manager):
    for content in ("one", "two"):
        manager.add_steer(RUN_ID, RunSteer(content=content))
    kept = RunSteer(content="of another run")
    manager.add_steer("other", kept)

    assert manager.drop_steers(RUN_ID) == 2
    assert manager.get_pending_steers(RUN_ID) == []
    assert await manager.adrop_steers(RUN_ID) == 0
    assert manager.get_pending_steers("other") == [kept]


def test_steers_belong_to_their_run(manager):
    steer_run("other", "for another run")

    assert manager.get_pending_steers(RUN_ID) == []


def test_a_steer_expires(manager):
    now = [1000.0]
    manager._clock = lambda: now[0]
    manager.add_steer(RUN_ID, RunSteer(content="old", created_at=now[0]))

    now[0] += InMemoryRunSteeringManager.DEFAULT_TTL_SECONDS - 1
    assert len(manager.get_pending_steers(RUN_ID)) == 1

    now[0] += 2
    assert manager.get_pending_steers(RUN_ID) == []
    assert manager._steers == {}


@pytest.mark.parametrize("bad", ["", "   ", None, 3])
def test_a_steer_needs_text(bad):
    with pytest.raises(ValueError):
        steer_run(RUN_ID, bad)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_async_steer_is_held(manager):
    steer = await asteer_run(RUN_ID, "async")

    assert [s.id for s in await manager.aget_pending_steers(RUN_ID)] == [steer.id]


# -- Taking steers in ---------------------------------------------------------


def test_a_steer_becomes_a_user_message_with_its_id():
    steer = steer_run(RUN_ID, "change course")
    messages = _tool_batch()
    delivered: List[RunSteer] = []

    taken = take_steers(_run(), messages, delivered=delivered)

    assert taken == [steer.id]
    assert (messages[-1].role, messages[-1].content, messages[-1].id) == ("user", "change course", steer.id)
    assert delivered == [steer]


def test_a_steer_waits_while_a_tool_call_has_no_result(manager):
    # The batch paused for a person: a user message here would follow an unanswered tool call.
    steer_run(RUN_ID, "change course")
    messages = _tool_batch(answered=False)

    assert take_steers(_run(), messages) == []
    assert len(messages) == 2
    assert len(manager.get_pending_steers(RUN_ID)) == 1


def test_a_steer_waits_while_a_requirement_is_unresolved(manager):
    steer_run(RUN_ID, "change course")
    messages = _tool_batch()
    waiting = SimpleNamespace(is_resolved=lambda: False)

    assert take_steers(_run([waiting]), messages) == []
    assert len(messages) == 3

    resolved = SimpleNamespace(is_resolved=lambda: True)
    assert len(take_steers(_run([resolved]), messages)) == 1
    assert len(messages) == 4


def test_a_steer_that_was_not_acknowledged_is_not_appended_twice():
    steer = steer_run(RUN_ID, "change course")
    messages = _tool_batch()
    delivered: List[RunSteer] = []

    take_steers(_run(), messages, delivered=delivered)
    # No acknowledgement: the checkpoint write failed, or the run was resumed from it.
    taken_again = take_steers(_run(), messages, delivered=delivered)

    assert taken_again == [steer.id]
    assert [m.id for m in messages].count(steer.id) == 1
    assert delivered == [steer]

    ack_steers(RUN_ID, taken_again)
    assert take_steers(_run(), messages) == []


def test_a_run_nobody_steered_is_untouched():
    messages = _tool_batch()

    assert take_steers(_run(), messages) == []
    assert len(messages) == 3


# The callback a run hands its model: what it does after a tool batch, and before the model stops.


def _answered() -> List[Message]:
    return [Message(role="user", content="go"), Message(role="assistant", content="the report")]


async def _call(callback: Any, method: str, *args: Any) -> Any:
    result = getattr(callback, method)(*args) if method else callback(*args)
    return await result if isinstance(callback, AsyncToolBatchCallback) else result


@pytest.mark.parametrize("callback_type", [ToolBatchCallback, AsyncToolBatchCallback])
@pytest.mark.asyncio
async def test_before_the_model_stops_a_pending_steer_is_taken_in(manager, callback_type: Any):
    messages, steered = _answered(), []  # type: ignore[var-annotated]
    callback = callback_type(_run(), messages, steered=steered)

    # Nobody steered: the model stops.
    assert await _call(callback, "before_stop", object()) is False
    assert len(messages) == 2

    steer = steer_run(RUN_ID, "just the summary")
    assert await _call(callback, "before_stop", object()) is True
    assert [(m.role, m.content, m.id) for m in messages[2:]] == [("user", "just the summary", steer.id)]
    assert steered == [steer]
    # Without a checkpoint to wait for, the steer is acknowledged when it is taken in.
    assert manager.get_pending_steers(RUN_ID) == []
    assert await _call(callback, "before_stop", object()) is False


@pytest.mark.parametrize("callback_type", [ToolBatchCallback, AsyncToolBatchCallback])
@pytest.mark.asyncio
async def test_a_steer_taken_in_before_the_stop_is_checkpointed_like_one_after_a_batch(manager, callback_type: Any):
    checkpoints: List[Any] = []
    db = _Db(_stored_run())

    def _checkpoint(model_response: Any, live: List[Message]) -> None:
        checkpoints.append((model_response, [m.id for m in live]))
        db.run = _stored_run(*[m.id for m in live])

    async def _acheckpoint(model_response: Any, live: List[Message]) -> None:
        _checkpoint(model_response, live)

    messages = _answered()
    is_async = callback_type is AsyncToolBatchCallback
    callback = callback_type(
        _run(), messages, checkpoint=_acheckpoint if is_async else _checkpoint, db=db, session_id="s1"
    )

    # A stop nobody steered writes no checkpoint: the run is about to be stored anyway.
    assert await _call(callback, "before_stop", "response") is False
    assert checkpoints == []

    steer = steer_run(RUN_ID, "just the summary")
    assert await _call(callback, "before_stop", "response") is True
    assert checkpoints == [("response", [m.id for m in messages])]
    assert messages[-1].id == steer.id and manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("callback_type", [ToolBatchCallback, AsyncToolBatchCallback])
@pytest.mark.asyncio
async def test_a_steer_taken_in_before_the_stop_is_answered_even_when_its_checkpoint_fails(manager, callback_type: Any):
    def _checkpoint(model_response: Any, live: List[Message]) -> None:
        raise ConnectionError("down")

    async def _acheckpoint(model_response: Any, live: List[Message]) -> None:
        raise ConnectionError("down")

    messages = _answered()
    is_async = callback_type is AsyncToolBatchCallback
    callback = callback_type(_run(), messages, checkpoint=_acheckpoint if is_async else _checkpoint)
    steer = steer_run(RUN_ID, "just the summary")

    # The steer is in the messages, so the model is called again. It was not stored: it stays pending.
    assert await _call(callback, "before_stop", object()) is True
    assert messages[-1].id == steer.id
    assert manager.get_pending_steers(RUN_ID) == [steer]


@pytest.mark.parametrize("callback_type", [ToolBatchCallback, AsyncToolBatchCallback])
@pytest.mark.asyncio
async def test_a_fallback_attempt_holds_its_steers_until_its_messages_are_kept(manager, callback_type: Any):
    messages = _tool_batch()
    callback = callback_type(_run(), messages, role="developer")
    attempt = callback.for_messages(list(messages))
    assert type(attempt) is callback_type and attempt.messages is not messages and attempt.role == "developer"

    steer = steer_run(RUN_ID, "change course")
    await _call(attempt, "", object())

    # The attempt's copy holds the steer. The run's own messages do not, and the steer is still pending.
    assert attempt.messages[-1].id == steer.id and len(messages) == 3
    assert manager.get_pending_steers(RUN_ID) == [steer]

    await _call(attempt, "messages_kept")
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("callback_type", [ToolBatchCallback, AsyncToolBatchCallback])
@pytest.mark.asyncio
async def test_a_fallback_call_mirrors_the_steer_before_it_is_stored(manager, callback_type: Any):
    # A fallback model runs on a copy of the messages, mirrored back to the run's own list as it goes.
    # The steer it takes in is in the run's list by the time the checkpoint is written.
    from agno.models.fallback import _FallbackAttempt

    messages = _tool_batch()
    last_at_checkpoint: List[Any] = []

    def _checkpoint(model_response: Any, live: List[Message]) -> None:
        last_at_checkpoint.append((messages[-1].id, live is messages))

    async def _acheckpoint(model_response: Any, live: List[Message]) -> None:
        _checkpoint(model_response, live)

    is_async = callback_type is AsyncToolBatchCallback
    callback = callback_type(_run(), messages, checkpoint=_acheckpoint if is_async else _checkpoint)
    attempt = _FallbackAttempt({"messages": messages, "after_tool_results": callback})
    # The model loop is handed a callback of the same kind, which it can ask before it stops.
    assert type(attempt.kwargs["after_tool_results"]) is callback_type

    steer = steer_run(RUN_ID, "change course")
    await _call(attempt.kwargs["after_tool_results"], "", object())

    assert last_at_checkpoint == [(steer.id, False)]
    assert manager.get_pending_steers(RUN_ID) == [steer]

    if is_async:
        await attempt.amessages_kept()
    else:
        attempt.messages_kept()
    assert manager.get_pending_steers(RUN_ID) == []


def test_steers_are_drained_once_each():
    first, second = RunSteer(content="first"), RunSteer(content="second")
    reported: set = set()

    steered = [first, second]
    assert list(drain_steers(steered, reported)) == [first, second] and steered == []
    # A second fallback model took the first steer in again.
    steered = [first]
    assert list(drain_steers(steered, reported)) == [] and steered == []
    # Without the ids already reported, every steer is yielded.
    assert list(drain_steers([first])) == [first]


class _BrokenManager(BaseRunSteeringManager):
    def add_steer(self, run_id, steer):
        raise ConnectionError("down")

    async def aadd_steer(self, run_id, steer):
        raise ConnectionError("down")

    def get_pending_steers(self, run_id):
        raise ConnectionError("down")

    async def aget_pending_steers(self, run_id):
        raise ConnectionError("down")

    def ack_steers(self, run_id, steer_ids):
        raise ConnectionError("down")

    async def aack_steers(self, run_id, steer_ids):
        raise ConnectionError("down")

    def drop_steers(self, run_id):
        raise ConnectionError("down")

    async def adrop_steers(self, run_id):
        raise ConnectionError("down")


@pytest.mark.asyncio
@pytest.mark.parametrize("is_async", [False, True], ids=["sync", "async"])
async def test_a_run_that_ends_reports_only_the_steers_it_never_took_in(manager, monkeypatch, is_async):
    warnings: List[str] = []
    monkeypatch.setattr(steer_module, "log_warning", warnings.append)
    taken = steer_run(RUN_ID, "taken in, never acknowledged")
    steer_run(RUN_ID, "arrived after the last check")
    run = SimpleNamespace(run_id=RUN_ID, messages=[Message(role="user", content=taken.content, id=taken.id)])

    if is_async:
        await steer_module.adrop_steers(RUN_ID, run)
    else:
        steer_module.drop_steers(RUN_ID, run)

    assert manager.get_pending_steers(RUN_ID) == []
    assert warnings == [f"Run {RUN_ID} ended without taking in 1 steer(s): dropped"]


def test_a_run_that_took_every_steer_in_drops_them_quietly(manager, monkeypatch):
    warnings: List[str] = []
    monkeypatch.setattr(steer_module, "log_warning", warnings.append)
    taken = steer_run(RUN_ID, "taken in, never acknowledged")
    run = SimpleNamespace(run_id=RUN_ID, messages=[Message(role="user", content=taken.content, id=taken.id)])

    steer_module.drop_steers(RUN_ID, run)

    assert manager.get_pending_steers(RUN_ID) == []
    assert warnings == []


@pytest.mark.asyncio
async def test_a_callback_says_whether_steers_wait_without_taking_them_in(manager, monkeypatch):
    messages: List[Message] = []
    callback, async_callback = ToolBatchCallback(_run(), messages), AsyncToolBatchCallback(_run(), messages)
    assert callback.steers_wait() is False and await async_callback.steers_wait() is False

    steer_run(RUN_ID, "change course")

    assert callback.steers_wait() is True and await async_callback.steers_wait() is True
    assert messages == [] and len(manager.get_pending_steers(RUN_ID)) == 1
    # A manager that cannot be asked holds no steer, as far as a run can tell.
    monkeypatch.setattr(steer_module, "_steering_manager", _BrokenManager())
    assert callback.steers_wait() is False and await async_callback.steers_wait() is False


@pytest.mark.asyncio
async def test_a_manager_fault_never_raises_into_a_run(monkeypatch):
    monkeypatch.setattr(steer_module, "_steering_manager", _BrokenManager())
    messages = _tool_batch()

    assert take_steers(_run(), messages) == []
    assert await atake_steers(_run(), messages) == []
    ack_steers(RUN_ID, ["s1"])
    await steer_module.aack_steers(RUN_ID, ["s1"])
    steer_module.drop_steers(RUN_ID)
    await steer_module.adrop_steers(RUN_ID)
    assert len(messages) == 3


def test_a_manager_fault_reaches_the_caller_who_steers(monkeypatch):
    monkeypatch.setattr(steer_module, "_steering_manager", _BrokenManager())

    with pytest.raises(ConnectionError):
        steer_run(RUN_ID, "change course")


# -- Confirming what the store holds -------------------------------------------


class _Db:
    """A database that returns what it is given, and counts its reads."""

    def __init__(self, run=None, session=None, run_error=None, session_error=None):
        self.run, self.session, self.run_error, self.session_error = run, session, run_error, session_error
        self.reads = 0

    def get_run(self, run_id, deserialize=True):
        self.reads += 1
        if self.run_error is not None:
            raise self.run_error
        return self.run

    def get_session(self, session_id, deserialize=True):
        self.reads += 1
        if self.session_error is not None:
            raise self.session_error
        return self.session


class _AsyncDb(_Db):
    async def get_run(self, run_id, deserialize=True):  # type: ignore[override]
        return super().get_run(run_id, deserialize)

    async def get_session(self, session_id, deserialize=True):  # type: ignore[override]
        return super().get_session(session_id, deserialize)


def _stored_run(*message_ids: str) -> SimpleNamespace:
    """A stored run that finished a tool batch and then holds these messages."""
    messages = [Message(role="tool", content="done", id="t")]
    return SimpleNamespace(
        run_id=RUN_ID, messages=messages + [Message(role="user", content="x", id=i) for i in message_ids]
    )


def test_only_the_steers_the_stored_run_holds_are_confirmed():
    db = _Db(run=_stored_run("s1", "other"))

    assert stored_steers(db, RUN_ID, "session", ["s1", "s2"]) == ["s1"]


def test_a_run_stored_as_a_dict_is_read_too():
    db = _Db(run={"run_id": RUN_ID, "messages": [{"id": "t", "role": "tool"}, {"id": "s1", "role": "user"}]})

    assert stored_steers(db, RUN_ID, "session", ["s1", "s2"]) == ["s1"]


@pytest.mark.parametrize("run_error", [None, NotImplementedError()])
def test_a_run_kept_inside_its_session_row_is_found(run_error):
    session = {
        "runs": [
            {"run_id": "another", "messages": [{"id": "s2"}]},
            {"run_id": RUN_ID, "messages": [{"role": "tool"}, {"id": "s1"}]},
        ]
    }
    db = _Db(run=None, session=session, run_error=run_error)

    assert stored_steers(db, RUN_ID, "session", ["s1", "s2"]) == ["s1"]


@pytest.mark.parametrize(
    "db",
    [
        _Db(run=None, session=None),
        _Db(run=None, session={"runs": []}),
        _Db(run_error=ConnectionError("down")),
        _Db(run=None, session_error=ConnectionError("down")),
        None,
    ],
)
def test_a_run_that_cannot_be_read_confirms_nothing(db):
    assert stored_steers(db, RUN_ID, "session", ["s1"]) == []


def test_nothing_to_confirm_reads_nothing():
    db = _Db(run=_stored_run("s1"))

    assert stored_steers(db, RUN_ID, "session", []) == []
    assert db.reads == 0


@pytest.mark.parametrize("db_type", [_Db, _AsyncDb])
@pytest.mark.asyncio
async def test_async_confirmation_reads_a_sync_or_an_async_database(db_type):
    assert await astored_steers(db_type(run=_stored_run("s1")), RUN_ID, "session", ["s1", "s2"]) == ["s1"]
    in_session = db_type(run=None, session={"runs": [{"run_id": RUN_ID, "messages": [{"role": "tool"}, {"id": "s2"}]}]})
    assert await astored_steers(in_session, RUN_ID, "session", ["s1", "s2"]) == ["s2"]
    assert await astored_steers(db_type(run_error=ConnectionError("down")), RUN_ID, "session", ["s1"]) == []


# -- Redis manager ------------------------------------------------------------


@pytest.fixture
def redis_manager():
    fakeredis = pytest.importorskip("fakeredis")
    from agno.run.steering_management import RedisRunSteeringManager

    server = fakeredis.FakeServer()
    return RedisRunSteeringManager(
        redis_client=fakeredis.FakeRedis(server=server),
        async_redis_client=fakeredis.FakeAsyncRedis(server=server),
    )


def test_redis_holds_steers_until_acknowledged(redis_manager):
    first, second, third = RunSteer(content="first"), RunSteer(content="second"), RunSteer(content="third")
    for steer in (first, second, third):
        redis_manager.add_steer(RUN_ID, steer)

    assert redis_manager.get_pending_steers(RUN_ID) == [first, second, third]
    assert redis_manager.get_pending_steers("other") == []
    assert 0 < redis_manager.redis_client.ttl(redis_manager._get_key(RUN_ID)) <= 3600

    redis_manager.ack_steers(RUN_ID, [second.id])
    assert redis_manager.get_pending_steers(RUN_ID) == [first, third]


@pytest.mark.asyncio
async def test_redis_replaces_a_steer_sent_again_under_its_id(redis_manager):
    first, between = RunSteer(content="focus on Apple", id="steer-1"), RunSteer(content="between")
    redis_manager.add_steer(RUN_ID, first)
    redis_manager.add_steer(RUN_ID, between)

    # The person asks for the message they sent to be taken in at once: it is held once, where it stood.
    again = RunSteer(content="focus on Apple", id="steer-1", interrupt=True)
    await redis_manager.aadd_steer(RUN_ID, again)

    assert redis_manager.get_pending_steers(RUN_ID) == [again, between]
    assert await redis_manager.aget_pending_steers(RUN_ID) == [again, between]
    assert await redis_manager.await_interrupt(RUN_ID) == ["steer-1"]

    redis_manager.ack_steers(RUN_ID, ["steer-1"])
    assert redis_manager.get_pending_steers(RUN_ID) == [between]


def test_redis_keeps_the_order_steers_arrived_in_whatever_their_clocks_say(redis_manager):
    # Two API processes accept one steer each, and the clock of the second runs behind.
    arrived_first = RunSteer(content="arrived first", created_at=2000.0)
    arrived_second = RunSteer(content="arrived second", created_at=1000.0)
    redis_manager.add_steer(RUN_ID, arrived_first)
    redis_manager.add_steer(RUN_ID, arrived_second)

    assert redis_manager.get_pending_steers(RUN_ID) == [arrived_first, arrived_second]


@pytest.mark.asyncio
async def test_redis_drops_the_steers_of_a_run(redis_manager):
    for content in ("one", "two"):
        redis_manager.add_steer(RUN_ID, RunSteer(content=content))
    kept = RunSteer(content="of another run")
    redis_manager.add_steer("other", kept)

    assert redis_manager.drop_steers(RUN_ID) == 2
    assert redis_manager.get_pending_steers(RUN_ID) == []
    assert redis_manager.drop_steers(RUN_ID) == 0
    assert await redis_manager.adrop_steers("other") == 1
    assert redis_manager.get_pending_steers("other") == []


@pytest.mark.asyncio
async def test_redis_async_and_sync_share_the_steers(redis_manager):
    steer = RunSteer(content="from another process")
    await redis_manager.aadd_steer(RUN_ID, steer)

    assert redis_manager.get_pending_steers(RUN_ID) == [steer]
    assert await redis_manager.aget_pending_steers(RUN_ID) == [steer]

    await redis_manager.aack_steers(RUN_ID, [steer.id])
    assert await redis_manager.aget_pending_steers(RUN_ID) == []


def test_redis_reads_fail_open_and_adds_raise(redis_manager):
    def down(*args, **kwargs):
        raise ConnectionError("down")

    redis_manager.redis_client.lrange = down
    redis_manager.redis_client.pipeline = down

    assert redis_manager.get_pending_steers(RUN_ID) == []
    redis_manager.ack_steers(RUN_ID, ["s1"])
    assert redis_manager.drop_steers(RUN_ID) == 0
    with pytest.raises(ConnectionError):
        redis_manager.add_steer(RUN_ID, RunSteer(content="x"))


def test_queue_coordination_wires_the_redis_steering_manager(monkeypatch):
    fakeredis = pytest.importorskip("fakeredis")
    from agno.job_queue.config import RedisCoordination
    from agno.os import event_streams, job_queue
    from agno.run import cancel as cancel_module
    from agno.run.steering_management import RedisRunSteeringManager

    monkeypatch.setattr(steer_module, "_steering_manager_explicitly_set", False)
    # Leave the process's other transports as they are.
    monkeypatch.setattr(cancel_module, "_cancellation_manager_explicitly_set", True)
    monkeypatch.setattr(event_streams, "event_stream_explicitly_set", lambda: True)
    server = fakeredis.FakeServer()

    job_queue._apply_coordination(
        RedisCoordination(
            sync_client=fakeredis.FakeRedis(server=server),
            async_client=fakeredis.FakeAsyncRedis(server=server),
            key_prefix="app",
        )
    )

    wired = steer_module.get_steering_manager()
    assert isinstance(wired, RedisRunSteeringManager)
    assert wired.key_prefix == "app:run:steering:"


def test_queue_coordination_keeps_an_explicit_steering_manager(monkeypatch, manager):
    fakeredis = pytest.importorskip("fakeredis")
    from agno.job_queue.config import RedisCoordination
    from agno.os import event_streams, job_queue
    from agno.run import cancel as cancel_module

    monkeypatch.setattr(steer_module, "_steering_manager_explicitly_set", True)
    monkeypatch.setattr(cancel_module, "_cancellation_manager_explicitly_set", True)
    monkeypatch.setattr(event_streams, "event_stream_explicitly_set", lambda: True)
    server = fakeredis.FakeServer()

    job_queue._apply_coordination(
        RedisCoordination(
            sync_client=fakeredis.FakeRedis(server=server), async_client=fakeredis.FakeAsyncRedis(server=server)
        )
    )

    assert steer_module.get_steering_manager() is manager


# -- Whether a run is executing -----------------------------------------------


def _cancellation_managers() -> List[Any]:
    from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager

    managers: List[Any] = [InMemoryRunCancellationManager()]
    try:
        import fakeredis

        from agno.run.cancellation_management.redis_cancellation_manager import RedisRunCancellationManager
    except ImportError:
        return managers
    server = fakeredis.FakeServer()
    managers.append(
        RedisRunCancellationManager(
            redis_client=fakeredis.FakeRedis(server=server),
            async_redis_client=fakeredis.FakeAsyncRedis(server=server),
        )
    )
    return managers


@pytest.mark.parametrize("cancellation", _cancellation_managers(), ids=lambda m: type(m).__name__)
@pytest.mark.asyncio
async def test_a_run_is_executing_from_its_registration_to_its_cleanup(cancellation: Any):
    async def _executing(run_id: str) -> bool:
        # The sync and the async query agree.
        assert cancellation.is_executing(run_id) == await cancellation.ais_executing(run_id)
        return cancellation.is_executing(run_id)

    assert await _executing("r1") is False

    await cancellation.aregister_run("r1")
    assert await _executing("r1") is True
    assert await _executing("r2") is False

    await cancellation.acancel_run("r1")
    assert await _executing("r1") is False

    cancellation.register_run("r3")
    assert await _executing("r3") is True
    cancellation.cleanup_run("r3")
    assert await _executing("r3") is False


@pytest.mark.asyncio
async def test_the_in_memory_manager_answers_for_one_run_without_listing_them_all(monkeypatch):
    from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager

    cancellation = InMemoryRunCancellationManager()
    cancellation.register_run("r1")

    def _listed(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("every active run was copied to answer for one")

    monkeypatch.setattr(cancellation, "get_active_runs", _listed)
    monkeypatch.setattr(cancellation, "aget_active_runs", _listed)

    assert cancellation.is_executing("r1") is True and await cancellation.ais_executing("r1") is True
    assert cancellation.is_executing("unknown") is False and await cancellation.ais_executing("unknown") is False
    cancellation.cancel_run("r1")
    assert cancellation.is_executing("r1") is False and await cancellation.ais_executing("r1") is False


def test_the_module_asks_the_installed_manager_whether_a_run_is_executing():
    from agno.run.cancel import cleanup_run, is_run_executing, register_run

    register_run("r-module")
    try:
        assert is_run_executing("r-module") is True
    finally:
        cleanup_run("r-module")
    assert is_run_executing("r-module") is False


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_a_run_is_registered_here_from_its_registration_to_its_cleanup(mode: str):
    from agno.run import cancel

    async def _here() -> bool:
        here = cancel.is_run_registered_here("r-here")
        assert await cancel.ais_run_registered_here("r-here") is here
        return here

    assert await _here() is False
    if mode == "sync":
        cancel.register_run("r-here")
    else:
        await cancel.aregister_run("r-here")
    try:
        assert await _here() is True
    finally:
        if mode == "sync":
            cancel.cleanup_run("r-here")
        else:
            await cancel.acleanup_run("r-here")
    assert await _here() is False


# -- Two executions under one run id ------------------------------------------
# A second execution that registers under a run id cannot take the first one's registration down.


@pytest.fixture(params=_cancellation_managers(), ids=lambda m: type(m).__name__)
def installed(request, monkeypatch) -> Any:
    """A cancellation manager installed for the module's functions, with no run registered."""
    from agno.run import cancel

    monkeypatch.setattr(cancel, "_cancellation_manager", request.param)
    monkeypatch.setattr(cancel, "_local_runs", cancel._LocalRuns())
    return request.param


async def _register(mode: str, run_id: str, owner: Any) -> None:
    from agno.run import cancel

    if mode == "sync":
        cancel.register_run(run_id, owner)
    else:
        await cancel.aregister_run(run_id, owner)


async def _cleanup(mode: str, run_id: str) -> None:
    from agno.run import cancel

    if mode == "sync":
        cancel.cleanup_run(run_id)
    else:
        await cancel.acleanup_run(run_id)


@pytest.mark.parametrize("duplicate", ["of another owner", "of the same owner"])
@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_a_run_id_stays_in_use_until_the_last_execution_under_it_has_ended(installed, mode: str, duplicate: str):
    from dataclasses import replace

    from agno.run import cancel
    from agno.run.cancellation_management.base import RunOwner

    first = RunOwner("agent", "agent-1", "session-1", "user-1", "execution-1")
    second = (
        RunOwner("agent", "agent-2", "session-2", "user-2", "execution-2")
        if duplicate == "of another owner"
        else replace(first, execution_id="execution-2")
    )
    await _register(mode, "r1", first)
    await _register(mode, "r1", second)
    assert cancel.get_run_owner("r1") == first

    # Whichever execution ends first, the other still executes under the id, and the first owner stays.
    await _cleanup(mode, "r1")
    assert cancel.is_run_executing("r1") is True and cancel.is_run_registered_here("r1") is True
    assert cancel.get_run_owner("r1") == first

    await _cleanup(mode, "r1")
    assert cancel.is_run_executing("r1") is False and cancel.is_run_registered_here("r1") is False
    assert cancel.get_run_owner("r1") is None


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_an_execution_that_registers_twice_is_cleaned_up_once(installed, mode: str):
    # A background run registers before it spawns its task, and again when the task starts.
    from agno.run import cancel
    from agno.run.cancellation_management.base import RunOwner

    owner = RunOwner("agent", "agent-1", "session-1", "user-1", "execution-1")
    await _register(mode, "r1", owner)
    await _register(mode, "r1", owner)

    await _cleanup(mode, "r1")

    assert cancel.is_run_executing("r1") is False and cancel.get_run_owner("r1") is None


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_a_retry_cleans_up_after_an_execution_that_died_in_another_process(installed, mode: str):
    # The manager still holds the owner the dead execution registered with. Nothing executes here.
    from agno.run import cancel
    from agno.run.cancellation_management.base import RunOwner

    installed.register_run("r1")
    installed.set_run_owner("r1", RunOwner("agent", "agent-1", "session-1", "user-1", "the-dead-execution"))

    await _register(mode, "r1", RunOwner("agent", "agent-1", "session-1", "user-1", "the-retry"))
    await _cleanup(mode, "r1")

    assert cancel.is_run_executing("r1") is False and cancel.get_run_owner("r1") is None


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_an_execution_that_is_cleaned_up_twice_ends_once(installed, mode: str):
    # The cleanup names its execution, so a second cleanup of it does not end the other one.
    from agno.run import cancel
    from agno.run.agent import RunOutput
    from agno.run.cancellation_management.base import RunOwner

    first, second = RunOutput(run_id="r1"), RunOutput(run_id="r1")
    register = cancel.register_run if mode == "sync" else cancel.aregister_run
    cleanup = cancel.cleanup_run if mode == "sync" else cancel.acleanup_run

    async def _call(fn: Any, *args: Any) -> None:
        result = fn(*args)
        if mode == "async":
            await result

    await _call(register, "r1", RunOwner("agent", "agent-1", "session-1", "user-1"), first)
    await _call(register, "r1", RunOwner("agent", "agent-2", "session-2", "user-2"), second)
    assert cancel.get_run_owner("r1").component_id == "agent-1"

    await _call(cleanup, "r1", second)
    await _call(cleanup, "r1", second)
    assert cancel.is_run_executing("r1") is True and cancel.is_run_registered_here("r1") is True

    await _call(cleanup, "r1", first)
    assert cancel.is_run_executing("r1") is False and cancel.is_run_registered_here("r1") is False


@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_an_execution_leaves_a_registration_another_process_holds(installed, mode: str):
    # The manager holds the owner of a run of another component, executing in another process.
    from agno.run import cancel
    from agno.run.cancellation_management.base import RunOwner

    elsewhere = RunOwner("agent", "agent-1", "session-1", "user-1", "executing-elsewhere")
    installed.register_run("r1")
    installed.set_run_owner("r1", elsewhere)

    await _register(mode, "r1", RunOwner("agent", "agent-2", "session-2", "user-2", "executing-here"))
    assert cancel.is_run_registered_here("r1") is True
    await _cleanup(mode, "r1")

    assert cancel.is_run_executing("r1") is True and cancel.get_run_owner("r1") == elsewhere
    assert cancel.is_run_registered_here("r1") is False
    installed.cleanup_run("r1")


def test_executions_register_from_many_threads():
    from concurrent.futures import ThreadPoolExecutor

    from agno.run.cancel import _LocalRuns

    runs = _LocalRuns()

    def _execute(n: int) -> bool:
        run_id = f"run-{n % 50}"
        runs.add(run_id, f"execution-{n}")
        return runs.end(run_id, f"execution-{n}")

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(_execute, range(2000)))

    assert not any(runs.has(f"run-{n}") for n in range(50))
    assert runs._executions == {} and runs._registered_at == {}


def test_the_register_derives_the_execution_from_the_run_output(installed):
    from agno.run import cancel
    from agno.run.agent import RunOutput
    from agno.run.cancellation_management.base import RunOwner

    run = RunOutput(run_id="r1")
    cancel.register_run("r1", RunOwner("agent", "agent-1", "session-1", "user-1"), run)

    assert cancel.get_run_owner("r1").execution_id == cancel._execution_id_of(run)
    cancel.cleanup_run("r1", run)
    assert cancel.is_run_executing("r1") is False


@pytest.mark.parametrize(
    "status, dropped",
    [
        (RunStatus.completed, True),
        (RunStatus.cancelled, True),
        (RunStatus.paused, False),
        (RunStatus.error, False),
        (RunStatus.running, False),
        (None, False),
    ],
)
@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_a_run_that_ended_for_good_drops_the_steers_it_never_took_in(
    installed, manager, mode: str, status: Any, dropped: bool
):
    # A paused or failed run can be continued under its run id, and takes its steers in then.
    from agno.run import cancel
    from agno.run.agent import RunOutput

    run = RunOutput(run_id="r1")
    await _register(mode, "r1", None)
    steer = steer_run("r1", "sent after the run's last check")
    run.status = status  # type: ignore[assignment]

    if mode == "sync":
        cancel.cleanup_run("r1", run)
    else:
        await cancel.acleanup_run("r1", run)

    assert manager.get_pending_steers("r1") == ([] if dropped else [steer])


@pytest.mark.asyncio
async def test_a_background_run_cancelled_before_it_starts_drops_its_steers(installed, manager):
    # It never executes, so only the background runner can say that it ended for good.
    from agno.run import cancel
    from agno.run.agent import RunOutput
    from agno.run.background import _execute_background

    run = RunOutput(run_id="r1")
    await cancel.aregister_run("r1", None, run)
    steer_run("r1", "sent while the run waited for a slot")
    await cancel.acancel_run("r1")

    async def _never_executes() -> None:
        raise AssertionError("a cancelled run does not execute")

    async def _transition(final: bool) -> None:
        pass

    await _execute_background(run, _never_executes, _transition)

    assert run.status == RunStatus.cancelled
    assert manager.get_pending_steers("r1") == []


@pytest.mark.asyncio
async def test_a_background_run_that_fails_keeps_its_steers(installed, manager):
    from agno.run import cancel
    from agno.run.agent import RunOutput
    from agno.run.background import _execute_background

    run = RunOutput(run_id="r1")
    await cancel.aregister_run("r1", None, run)
    steer = steer_run("r1", "sent before the run failed")

    async def _fails() -> None:
        raise RuntimeError("the provider is down")

    async def _transition(final: bool) -> None:
        pass

    await _execute_background(run, _fails, _transition)

    assert run.status == RunStatus.error
    assert manager.get_pending_steers("r1") == [steer]
    assert cancel.is_run_registered_here("r1") is False


@pytest.mark.asyncio
async def test_a_duplicate_run_that_completes_leaves_the_first_runs_steers(installed, manager):
    from agno.run import cancel
    from agno.run.agent import RunOutput
    from agno.run.cancellation_management.base import RunOwner

    first, duplicate = RunOutput(run_id="r1"), RunOutput(run_id="r1", status=RunStatus.completed)
    cancel.register_run("r1", RunOwner("agent", "agent-1", "session-1", "user-1"), first)
    cancel.register_run("r1", RunOwner("agent", "agent-2", "session-2", "user-2"), duplicate)
    steer = steer_run("r1", "for the first run")

    cancel.cleanup_run("r1", duplicate)

    assert manager.get_pending_steers("r1") == [steer]


def test_an_execution_keeps_its_id():
    from agno.run.agent import RunOutput
    from agno.run.cancel import _execution_id_of

    run, another = RunOutput(run_id="r1"), RunOutput(run_id="r1")

    assert _execution_id_of(run) == _execution_id_of(run)
    assert _execution_id_of(run) != _execution_id_of(another)
    assert "_execution_id" not in run.to_dict()


# -- Who an executing run belongs to ------------------------------------------


@pytest.mark.parametrize("cancellation", _cancellation_managers(), ids=lambda m: type(m).__name__)
@pytest.mark.asyncio
async def test_a_run_keeps_its_owner_from_its_registration_to_its_cleanup(cancellation: Any):
    from agno.run.cancellation_management.base import RunOwner

    owner = RunOwner("agent", "agent-1", "session-1", "user-1")

    async def _owner(run_id: str) -> Any:
        # The sync and the async query agree.
        assert cancellation.get_run_owner(run_id) == await cancellation.aget_run_owner(run_id)
        return cancellation.get_run_owner(run_id)

    assert await _owner("r1") is None

    cancellation.register_run("r1")
    cancellation.set_run_owner("r1", owner)
    await cancellation.aregister_run("r2")
    await cancellation.aset_run_owner("r2", RunOwner("team", "team-1"))
    assert await _owner("r1") == owner
    assert await _owner("r2") == RunOwner("team", "team-1", None, None)

    # A second run registering under the same id does not take the run over.
    cancellation.register_run("r1")
    cancellation.set_run_owner("r1", RunOwner("agent", "agent-2", "session-2", "user-2"))
    await cancellation.aset_run_owner("r2", RunOwner("agent", "agent-2"))
    assert await _owner("r1") == owner
    assert await _owner("r2") == RunOwner("team", "team-1", None, None)

    # The owner is not a run of its own.
    assert set(cancellation.get_active_runs()) == {"r1", "r2"}
    assert set(await cancellation.aget_active_runs()) == {"r1", "r2"}

    cancellation.cleanup_run("r1")
    await cancellation.acleanup_run("r2")
    assert await _owner("r1") is None
    assert await _owner("r2") is None


def test_a_manager_that_keeps_no_owner_knows_none():
    from agno.run.cancellation_management.base import BaseRunCancellationManager, RunOwner

    assert BaseRunCancellationManager.get_run_owner(object(), "r1") is None  # type: ignore[arg-type]
    BaseRunCancellationManager.set_run_owner(object(), "r1", RunOwner("agent", "agent-1"))  # type: ignore[arg-type]


def test_the_module_keeps_the_owner_a_run_registers_with():
    from agno.run.cancel import cleanup_run, get_run_owner, register_run
    from agno.run.cancellation_management.base import RunOwner

    owner = RunOwner("agent", "agent-1", "session-1", "user-1")
    register_run("r-owned", owner)
    register_run("r-plain")
    try:
        assert get_run_owner("r-owned") == owner
        assert get_run_owner("r-plain") is None
    finally:
        cleanup_run("r-owned")
        cleanup_run("r-plain")
    assert get_run_owner("r-owned") is None


# -- A steer under a chosen id, and whether a stopped run holds it -----------------


@pytest.mark.asyncio
async def test_a_steer_can_carry_the_id_it_is_stored_under(manager):
    first = steer_run("r1", "after this step", steer_id="queued-run")
    assert (first.id, first.interrupt) == ("queued-run", False)

    # Sent again under the same id, it replaces the one that still waits.
    again = await asteer_run("r1", "after this step", interrupt=True, steer_id="queued-run")

    assert [(s.id, s.interrupt) for s in manager.get_pending_steers("r1")] == [(again.id, True)]
    assert steer_run("r1", "another").id != "queued-run"


@pytest.mark.parametrize("component_class", ["agent", "team"])
@pytest.mark.asyncio
async def test_an_agent_and_a_team_send_a_steer_again_under_its_id(manager, component_class: str):
    # What a client needs to have a message it sent for later taken in at once, without sending it twice.
    from agno.agent import Agent
    from agno.team import Team

    component: Any = Agent if component_class == "agent" else Team
    held = component.steer_run("r1", "focus on Apple")
    assert [(s.id, s.interrupt) for s in manager.get_pending_steers("r1")] == [(held.id, False)]

    await component.asteer_run("r1", "focus on Apple", interrupt=True, steer_id=held.id)

    assert [(s.id, s.content, s.interrupt) for s in manager.get_pending_steers("r1")] == [
        (held.id, "focus on Apple", True)
    ]


def _stored(status: str, *roles_and_ids: tuple) -> Dict[str, Any]:
    return {"run_id": "r1", "status": status, "messages": [{"role": role, "id": id} for role, id in roles_and_ids]}


@pytest.mark.parametrize(
    "run, held",
    [
        # A run that is not executed again holds what it stores.
        (_stored("COMPLETED", ("user", "in"), ("user", "steer-1"), ("assistant", "out")), True),
        (_stored("CANCELLED", ("user", "in"), ("user", "steer-1")), True),
        (_stored("REGENERATED", ("user", "in"), ("user", "steer-1")), True),
        (_stored("COMPLETED", ("user", "in"), ("assistant", "out")), False),
        # A failed run that is continued starts from all it stores, with or without a tool result.
        (_stored("ERROR", ("user", "in"), ("tool", "t1"), ("user", "steer-1")), True),
        (_stored("ERROR", ("user", "in"), ("assistant", "out"), ("user", "steer-1")), True),
        (_stored("ERROR", ("user", "in"), ("user", "steer-1")), True),
        (_stored("ERROR", ("user", "in"), ("tool", "t1")), False),
        (None, False),
    ],
)
@pytest.mark.asyncio
async def test_a_stopped_run_holds_a_steer_it_stores(run: Optional[Dict[str, Any]], held: bool):
    from agno.run.steer import aholds_steer, holds_steer

    class _Db:
        def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
            return run

        def get_session(self, session_id: str, deserialize: bool = True) -> None:
            return None

    class _AsyncDb:
        async def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
            return run

        async def get_session(self, session_id: str, deserialize: bool = True) -> None:
            return None

    assert holds_steer(_Db(), "r1", "s1", "steer-1") is held
    assert await aholds_steer(_Db(), "r1", "s1", "steer-1") is held
    assert await aholds_steer(_AsyncDb(), "r1", "s1", "steer-1") is held


@pytest.mark.asyncio
async def test_a_run_kept_inside_its_session_row_is_read_from_there():
    from agno.run.steer import aholds_steer, holds_steer

    class _Db:
        def get_run(self, run_id: str) -> None:
            raise NotImplementedError

        def get_session(self, session_id: str, deserialize: bool = True) -> Dict[str, Any]:
            return {"runs": [_stored("COMPLETED", ("user", "steer-1"))]}

    assert holds_steer(_Db(), "r1", "s1", "steer-1") is True
    assert await aholds_steer(_Db(), "r1", "s1", "steer-1") is True
    assert holds_steer(_Db(), "another-run", "s1", "steer-1") is False


@pytest.mark.asyncio
async def test_a_run_that_cannot_be_read_is_not_taken_for_one_without_the_steer():
    from agno.run.steer import aholds_steer, holds_steer

    class _Db:
        def get_run(self, run_id: str) -> None:
            raise RuntimeError("database unavailable")

    with pytest.raises(RuntimeError):
        holds_steer(_Db(), "r1", "s1", "steer-1")
    with pytest.raises(RuntimeError):
        await aholds_steer(_Db(), "r1", "s1", "steer-1")


class _SilentDb:
    """Answers every read with what it was given: an adapter that does not raise on a read it could not make."""

    def __init__(self, session: Any = None, listed: Any = None):
        self.session, self.listed = session, listed

    def get_run(self, run_id: str) -> None:
        return None

    def get_session(self, session_id: str, deserialize: bool = True) -> Any:
        return self.session

    def get_runs(self, session_id: Optional[str] = None, deserialize: bool = True) -> Any:
        return self.listed if self.listed is not None else ([], 0)


class _SilentAsyncDb(_SilentDb):
    async def get_run(self, run_id: str) -> None:  # type: ignore[override]
        return None

    async def get_session(self, session_id: str, deserialize: bool = True) -> Any:  # type: ignore[override]
        return self.session

    async def get_runs(self, session_id: Optional[str] = None, deserialize: bool = True) -> Any:  # type: ignore[override]
        return self.listed if self.listed is not None else ([], 0)


@pytest.mark.parametrize(
    "session, listed",
    [
        # Nothing at all, which is what an adapter that swallows a failed read answers.
        (None, None),
        ({"session_id": "s1"}, ([], 0)),
        # The run that was just not found is listed: the reads do not agree.
        (None, ([{"run_id": "r1"}, {"run_id": "r2"}], 2)),
    ],
)
@pytest.mark.asyncio
async def test_a_read_that_shows_nothing_is_not_taken_for_a_run_without_the_steer(session: Any, listed: Any):
    from agno.run.steer import aholds_steer, holds_steer

    with pytest.raises(RuntimeError, match="Could not read run r1"):
        holds_steer(_SilentDb(session, listed), "r1", "s1", "steer-1", stored_run_id="r2")
    with pytest.raises(RuntimeError, match="Could not read run r1"):
        await aholds_steer(_SilentDb(session, listed), "r1", "s1", "steer-1", stored_run_id="r2")
    with pytest.raises(RuntimeError, match="Could not read run r1"):
        await aholds_steer(_SilentAsyncDb(session, listed), "r1", "s1", "steer-1", stored_run_id="r2")
    # A caller that names no run the session stores is answered as before.
    assert await aholds_steer(_SilentAsyncDb(session, listed), "r1", "s1", "steer-1") is False


@pytest.mark.parametrize(
    "session, listed",
    [
        # The runs table shows the session's other run, and not this one.
        (None, ([{"run_id": "r2"}], 1)),
        (None, [SimpleNamespace(run_id="r2")]),
        # An adapter that keeps runs inside the session row.
        ({"runs": [{"run_id": "r2"}]}, None),
    ],
)
@pytest.mark.asyncio
async def test_a_run_the_database_shows_it_does_not_store_does_not_hold_the_steer(session: Any, listed: Any):
    from agno.run.steer import aholds_steer, holds_steer

    assert holds_steer(_SilentDb(session, listed), "r1", "s1", "steer-1", stored_run_id="r2") is False
    assert await aholds_steer(_SilentDb(session, listed), "r1", "s1", "steer-1", stored_run_id="r2") is False
    assert await aholds_steer(_SilentAsyncDb(session, listed), "r1", "s1", "steer-1", stored_run_id="r2") is False


@pytest.mark.asyncio
async def test_async_postgres_answering_nothing_while_it_cannot_read_is_not_taken_for_a_no():
    pytest.importorskip("sqlalchemy")
    try:
        from agno.db.postgres import AsyncPostgresDb

        db = AsyncPostgresDb(db_url="postgresql+psycopg_async://ai:ai@localhost:1/ai")
    except Exception as e:
        pytest.skip(f"AsyncPostgresDb is not available here: {e}")
    from agno.run.steer import aholds_steer

    async def _unreadable(*args: Any, **kwargs: Any) -> None:
        raise ConnectionError("database unavailable")

    db._get_table = _unreadable  # type: ignore[method-assign]

    # The adapter logs the failure and answers that there is no such run and no such session.
    assert await db.get_run(run_id="r1") is None
    with pytest.raises(RuntimeError, match="Could not read run r1"):
        await aholds_steer(db, "r1", "s1", "steer-1", stored_run_id="r2")


@pytest.mark.asyncio
async def test_redis_withdrawing_a_steer_raises_where_acknowledging_it_fails_open(redis_manager, monkeypatch):
    held = RunSteer(content="focus on Apple", id="steer-1")
    redis_manager.add_steer(RUN_ID, held)

    def _unreachable() -> Any:
        raise ConnectionError("redis unavailable")

    with monkeypatch.context() as outage:
        outage.setattr(redis_manager, "_ensure_sync_client", _unreachable)
        outage.setattr(redis_manager, "_ensure_async_client", _unreachable)
        # A run acknowledging what it stored must not fail on Redis...
        redis_manager.ack_steers(RUN_ID, ["steer-1"])
        await redis_manager.aack_steers(RUN_ID, ["steer-1"])
        # ...but whoever runs the steer's message elsewhere must learn that it is still held.
        with pytest.raises(ConnectionError):
            redis_manager.withdraw_steers(RUN_ID, ["steer-1"])
        with pytest.raises(ConnectionError):
            await redis_manager.awithdraw_steers(RUN_ID, ["steer-1"])
    assert redis_manager.get_pending_steers(RUN_ID) == [held]

    await redis_manager.awithdraw_steers(RUN_ID, ["steer-1"])
    assert redis_manager.get_pending_steers(RUN_ID) == []
    redis_manager.add_steer(RUN_ID, held)
    redis_manager.ack_steers(RUN_ID, ["steer-1"])
    assert redis_manager.get_pending_steers(RUN_ID) == []


@pytest.mark.asyncio
async def test_withdrawing_steers_drops_them_and_raises_when_the_manager_cannot(manager, monkeypatch):
    from agno.run.steer import awithdraw_steers, withdraw_steers

    manager.add_steer(RUN_ID, RunSteer(content="one", id="steer-1"))
    manager.add_steer(RUN_ID, RunSteer(content="two", id="steer-2"))

    withdraw_steers(RUN_ID, ["steer-1"])
    assert [s.id for s in manager.get_pending_steers(RUN_ID)] == ["steer-2"]
    await awithdraw_steers(RUN_ID, ["steer-2"])
    assert manager.get_pending_steers(RUN_ID) == []

    def _fails(run_id: str, steer_ids: Any) -> None:
        raise ConnectionError("manager unavailable")

    monkeypatch.setattr(manager, "ack_steers", _fails)
    with pytest.raises(ConnectionError):
        withdraw_steers(RUN_ID, ["steer-1"])
    with pytest.raises(ConnectionError):
        await awithdraw_steers(RUN_ID, ["steer-1"])
