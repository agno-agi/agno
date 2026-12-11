"""The steering managers, and the rule for when a run takes a steer in."""

from types import SimpleNamespace
from typing import Any, List

import pytest

from agno.models.message import Message
from agno.run import steer as steer_module
from agno.run.steer import ack_steers, asteer_run, astored_steers, atake_steers, steer_run, stored_steers, take_steers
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


@pytest.mark.asyncio
async def test_a_manager_fault_never_raises_into_a_run(monkeypatch):
    monkeypatch.setattr(steer_module, "_steering_manager", _BrokenManager())
    messages = _tool_batch()

    assert take_steers(_run(), messages) == []
    assert await atake_steers(_run(), messages) == []
    ack_steers(RUN_ID, ["s1"])
    await steer_module.aack_steers(RUN_ID, ["s1"])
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
    first = RunSteer(content="first", created_at=1.0)
    second = RunSteer(content="second", created_at=2.0)
    redis_manager.add_steer(RUN_ID, second)
    redis_manager.add_steer(RUN_ID, first)

    assert redis_manager.get_pending_steers(RUN_ID) == [first, second]
    assert redis_manager.get_pending_steers("other") == []
    assert 0 < redis_manager.redis_client.ttl(redis_manager._get_key(RUN_ID)) <= 3600

    redis_manager.ack_steers(RUN_ID, [first.id])
    assert redis_manager.get_pending_steers(RUN_ID) == [second]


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

    redis_manager.redis_client.hgetall = down
    redis_manager.redis_client.hdel = down
    redis_manager.redis_client.pipeline = down

    assert redis_manager.get_pending_steers(RUN_ID) == []
    redis_manager.ack_steers(RUN_ID, ["s1"])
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
    monkeypatch.setattr(cancel, "_local_runs", {})
    monkeypatch.setattr(cancel, "_duplicate_executions", {})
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
    assert cancel._duplicate_executions == {}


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
