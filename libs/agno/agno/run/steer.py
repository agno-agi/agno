"""Run steering: a message sent to a run while it executes.

A steer waits in the steering manager until the run reaches a point where a user
message can follow: after a tool batch, when every tool call has its result, or once
the model has answered without calling a tool. There the run appends it to its
messages and calls the model again, so the next model call sees it. A steer taken in
after an answer starts the answer over: the run's content is what the model says next.

A run checks one last time when its model is about to stop. A steer that arrives
after that check is not taken in; it is dropped when the run ends for good.

A steer sent with ``interrupt=True`` does not wait for one of those points. The run stops
the model call or the tool batch it is in, gives every tool call that has no result
one that says it was interrupted, and takes the steer in. Only the async run paths
can be stopped that way; elsewhere such a steer waits like any other.
"""

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy
from inspect import isawaitable
from typing import (
    Any,
    AsyncIterator,
    Awaitable,
    Callable,
    Iterable,
    Iterator,
    List,
    Optional,
    Set,
    Tuple,
    TypeVar,
)

from agno.exceptions import RunInterrupted
from agno.models.message import Message
from agno.run.steering_management.base import BaseRunSteeringManager, RunSteer
from agno.run.steering_management.in_memory_steering_manager import InMemoryRunSteeringManager
from agno.utils.log import log_warning, logger
from agno.utils.message import first_unanswered_tool_call_index

# Global steering manager instance
_steering_manager: BaseRunSteeringManager = InMemoryRunSteeringManager()
# True once set_steering_manager() has been called, so queue wiring can tell the
# default nobody chose (replaceable) from an explicitly configured manager.
_steering_manager_explicitly_set: bool = False


def set_steering_manager(manager: BaseRunSteeringManager) -> None:
    """Set a custom steering manager.

    Args:
        manager: A BaseRunSteeringManager instance or subclass. It holds the steers sent to a run
            until the run takes them in. One that other processes read as well sets
            ``reaches_other_processes``, so a steer can be sent to a run another process executes.

    Example:
        ```python
        class MyCustomManager(BaseRunSteeringManager):
            ....

        set_steering_manager(MyCustomManager())
        ```
    """
    global _steering_manager, _steering_manager_explicitly_set
    _steering_manager = manager
    _steering_manager_explicitly_set = True
    logger.info(f"Steering manager set to {type(manager).__name__}")


def get_steering_manager() -> BaseRunSteeringManager:
    """Get the current steering manager instance."""
    return _steering_manager


def steering_manager_explicitly_set() -> bool:
    """Whether a manager was ever installed via ``set_steering_manager()``."""
    return _steering_manager_explicitly_set


def _new_steer(input: str, interrupt: bool = False, steer_id: Optional[str] = None) -> RunSteer:
    if not isinstance(input, str) or not input.strip():
        raise ValueError("A steer needs a non-empty text input")
    if steer_id:
        return RunSteer(content=input, interrupt=bool(interrupt), id=steer_id)
    return RunSteer(content=input, interrupt=bool(interrupt))


def steer_run(run_id: str, input: str, interrupt: bool = False, steer_id: Optional[str] = None) -> RunSteer:
    """Send a message to a run that is executing. It is taken in after the run's current tool batch or answer.

    With ``interrupt=True`` the run stops the model call or the tool batch it is in and takes it
    in at once.

    ``steer_id`` names the steer, and so the message the run stores for it. A steer sent again
    under the id of one that still waits replaces it; the run does not take in an id it already holds.

    Fire-and-forget: the steer is held for ``run_id`` whether or not a run executes under it, and
    the returned :class:`RunSteer` says only that it is held. Ask ``agno.run.cancel.is_run_executing``
    first when that matters; the AgentOS steer endpoint does, and refuses a run that is not executing.
    """
    steer = _new_steer(input, interrupt, steer_id)
    _steering_manager.add_steer(run_id, steer)
    return steer


async def asteer_run(run_id: str, input: str, interrupt: bool = False, steer_id: Optional[str] = None) -> RunSteer:
    """Send a message to a run that is executing (async version). Fire-and-forget, like :func:`steer_run`."""
    steer = _new_steer(input, interrupt, steer_id)
    await _steering_manager.aadd_steer(run_id, steer)
    return steer


class RunInterrupt:
    """What a run's model loop waits on to learn that a steer asks it to stop now.

    ``messages`` is the list the model loop reads: a steer that is already in it under
    its id (a resumed run, an acknowledgement that was lost) does not stop the run again.
    """

    def __init__(self, run_id: Optional[str], messages: Optional[List[Message]] = None):
        self.run_id = run_id
        self.messages = messages
        # True from the moment a steer asked the run to stop until the run has acted on it.
        self.fired = False
        # True once a steer has stopped the run at all. What the run answers from then on answers that
        # steer too, so it is not the answer to the run's input alone.
        self.interrupted = False
        self._seen: Set[str] = set()

    async def wait(self) -> None:
        """Return once a steer the run has not acted on asks it to stop now."""
        if self.run_id:
            try:
                seen = self._seen | {message.id for message in self.messages or [] if message.id}
                self._seen.update(await _steering_manager.await_interrupt(self.run_id, seen))
                self.fired = self.interrupted = True
                return
            except asyncio.CancelledError:
                raise
            except Exception as e:
                # A manager that cannot be asked never stops a run.
                log_warning(f"Could not wait for an interrupting steer of run {self.run_id}: {e}")
        await asyncio.Event().wait()

    async def acheck(self) -> bool:
        """Whether a steer the run has not acted on asks it to stop now. Does not wait."""
        if self.fired:
            return True
        if not self.run_id:
            return False
        try:
            seen = self._seen | {message.id for message in self.messages or [] if message.id}
            pending = await _steering_manager.aget_pending_steers(self.run_id)
            ids = [steer.id for steer in pending if steer.interrupt and steer.id not in seen]
        except Exception as e:
            log_warning(f"Could not look for an interrupting steer of run {self.run_id}: {e}")
            return False
        self._seen.update(ids)
        self.fired = bool(ids)
        self.interrupted = self.interrupted or self.fired
        return self.fired

    def reset(self) -> None:
        """The run acted on the interrupt: it can be stopped again by a steer it has not seen."""
        self.fired = False

    @classmethod
    async def afor_resumed_tools(
        cls, run_id: Optional[str], messages: Optional[List[Message]] = None
    ) -> "RunInterrupt":
        """The interrupt of the tools a continued run resumes before it asks the model again.

        The steers that already wait were sent before a person resolved those tools, so they do
        not stop them: the run takes them in once the tools have run, as it did before. A steer
        sent from here on stops the tool that runs and keeps the ones after it from starting.
        """
        interrupt = cls(run_id, messages)
        if run_id:
            try:
                pending = await _steering_manager.aget_pending_steers(run_id)
                interrupt._seen.update(steer.id for steer in pending if steer.interrupt)
            except Exception as e:
                log_warning(f"Could not look for the steers that wait for run {run_id}: {e}")
        return interrupt

    def for_messages(self, messages: List[Message]) -> "RunInterrupt":
        """The interrupt of a fallback attempt, which runs the model loop on its own copy of the messages.

        Each attempt goes by its own messages, not by what another attempt has seen: it is stopped by
        every steer those messages do not hold. The turns a failed attempt completed are kept for the
        next one, so a steer it took in does not stop the next attempt again.
        """
        attempt = RunInterrupt(self.run_id, messages)
        attempt.interrupted = self.interrupted
        return attempt


T = TypeVar("T")


class _WatchedCall:
    """One call of a tool batch that a steer can stop, and whether what runs in it may be stopped now."""

    def __init__(self, task: Optional["asyncio.Future[Any]"] = None):
        self.task = task
        # True once a steer cancelled the call, which is how what runs in it tells a steer from
        # any other cancellation (see stopped_by_steer)
        self.stopped = False
        self._held = 0
        self._stop_asked = False

    def stop(self) -> None:
        if self._held:
            self._stop_asked = True
        elif self.task is not None and not self.task.done():
            self.stopped = True
            self.task.cancel()

    def hold(self) -> None:
        self._held += 1

    def release(self) -> None:
        self._held -= 1
        if not self._held and self._stop_asked:
            self._stop_asked = False
            self.stop()


# The watched calls that the running code executes in, outermost first. A member of a team runs
# inside its leader's delegation call, so stopping that call stops whatever the member awaits.
_watched_calls: ContextVar[Tuple[_WatchedCall, ...]] = ContextVar("agno_watched_calls", default=())


# What a run records as the reason it ended, when a steer to its team stopped it
STOPPED_BY_STEER = "Stopped by a new message from the user"


def stopped_by_steer() -> bool:
    """Whether a steer stopped a tool call this code executes in.

    A member of a team is cancelled with its leader's delegation call. This tells that apart from a
    cancellation nobody sent a message for: a client that disconnected, a process that shuts down.
    """
    return any(call.stopped for call in _watched_calls.get())


def mark_stopped_tool_calls(run_response: Any) -> None:
    """Say on the run of a member a steer stopped which of its tool calls had started and never returned.

    The member's task was cancelled, so its model loop gave those calls no result. They are marked
    as the calls of a run that a steer stops itself are: interrupted, and without a result.
    """
    for tool in getattr(run_response, "tools", None) or []:
        if tool.result is None and tool.tool_call_error is None and not tool.is_paused:
            tool.interrupted = True
            tool.tool_call_error = True


@contextmanager
def uninterrupted() -> Iterator[None]:
    """Hold back a steer that would stop the tool batches this code executes in, until it has run to its end.

    A batch with a tool that set ``interruptible=False`` runs in it: a steer sent to the team does
    not stop that tool of a member. The calls it holds are stopped as soon as it ends.
    """
    calls = _watched_calls.get()
    for call in calls:
        call.hold()
    try:
        yield
    finally:
        for call in calls:
            call.release()


class ToolBatchInterrupt:
    """Cancels the tasks of one tool batch when the run is interrupted."""

    def __init__(self, interrupt: RunInterrupt):
        self.interrupt = interrupt
        self._calls: List[_WatchedCall] = []
        self._watcher: Optional["asyncio.Future[None]"] = None

    @property
    def fired(self) -> bool:
        return self.interrupt.fired

    def start(self, work: Awaitable[T]) -> "asyncio.Future[T]":
        """Run one call of the batch as a task that ``watch`` stops, unless what runs in it holds the steer back."""
        call = _WatchedCall()

        async def _run() -> T:
            # Set in the task of the call: everything it awaits and every task it starts sees it.
            _watched_calls.set(_watched_calls.get() + (call,))
            return await work

        call.task = asyncio.ensure_future(_run())
        self._calls.append(call)
        return call.task

    def watch(self, tasks: Iterable["asyncio.Future[Any]"]) -> None:
        """Cancel these tasks when the run is interrupted, or at once when it already was."""
        started = {call.task for call in self._calls}
        self._calls.extend(_WatchedCall(task) for task in tasks if task not in started)
        if self.interrupt.fired:
            self._stop()
        elif self._watcher is None:
            self._watcher = asyncio.ensure_future(self._wait())

    async def _wait(self) -> None:
        await self.interrupt.wait()
        self._stop()

    def _stop(self) -> None:
        for call in self._calls:
            call.stop()

    async def aclose(self) -> None:
        """End the batch. A call that still runs is stopped, and waited for until it has unwound.

        A batch whose calls all ended has none. One is left when the batch was left first: the task
        it runs in was cancelled, as a member's is when a steer stops its team. A tool that yields
        its output runs in a task of its own, which nothing else would stop then.
        """
        ending: List["asyncio.Future[Any]"] = []
        for call in self._calls:
            if call.task is not None and not call.task.done():
                call.task.cancel()
                ending.append(call.task)
        if self._watcher is not None:
            self._watcher.cancel()
            ending.append(self._watcher)
        if ending:
            await asyncio.gather(*ending, return_exceptions=True)


_ITEM, _ERROR, _END, _STOPPED = "item", "error", "end", "stopped"


async def ainterruptible(source: AsyncIterator[T], interrupt: RunInterrupt) -> AsyncIterator[T]:
    """Yield what ``source`` yields, and raise RunInterrupted when the run is interrupted first.

    ``source`` is driven by one task of its own, which the interrupt cancels: whatever it
    awaits (a model request, tool calls) receives the cancellation. Items it produced
    before that are still yielded. A cancellation of the caller is passed on as itself.
    """
    queue: "asyncio.Queue[Any]" = asyncio.Queue()

    async def _drive() -> None:
        try:
            async for item in source:
                queue.put_nowait((_ITEM, item))
        except asyncio.CancelledError:
            queue.put_nowait((_STOPPED, None))
            raise
        except BaseException as e:
            queue.put_nowait((_ERROR, e))
        else:
            queue.put_nowait((_END, None))

    driver = asyncio.ensure_future(_drive())

    async def _watch() -> None:
        await interrupt.wait()
        driver.cancel()

    watcher = asyncio.ensure_future(_watch())
    try:
        while True:
            kind, value = await queue.get()
            if kind == _ITEM:
                yield value
            elif kind == _ERROR:
                raise value
            elif kind == _END:
                return
            elif interrupt.fired:
                raise RunInterrupted()
            else:
                raise asyncio.CancelledError()
    finally:
        watcher.cancel()
        driver.cancel()
        # Wait for the driver to unwind, so a cancelled tool has finished its cleanup.
        await asyncio.gather(driver, watcher, return_exceptions=True)
        aclose = getattr(source, "aclose", None)
        if aclose is not None:
            await aclose()


async def arun_interruptible(awaitable: Awaitable[T], interrupt: RunInterrupt) -> T:
    """Await ``awaitable``, and raise RunInterrupted when the run is interrupted first."""

    async def _once() -> AsyncIterator[T]:
        yield await awaitable

    stream = ainterruptible(_once(), interrupt)
    try:
        return await stream.__anext__()
    finally:
        await stream.aclose()  # type: ignore[attr-defined]


def _append_steers(
    pending: List[RunSteer],
    messages: List[Message],
    run_response: Any,
    role: str,
    delivered: Optional[List[RunSteer]],
) -> List[str]:
    # The model loop stops after this batch when a tool waits on a person. A user
    # message after an unanswered tool call is invalid, so the steers wait.
    if first_unanswered_tool_call_index(messages) is not None:
        return []
    if any(not requirement.is_resolved() for requirement in getattr(run_response, "requirements", None) or []):
        return []
    # A steer that was appended but not acknowledged (the run stopped in between, or
    # the acknowledgement failed) is already in the messages under its id.
    stored = {message.id for message in messages}
    for steer in pending:
        if steer.id not in stored:
            messages.append(Message(role=role, content=steer.content, id=steer.id))
            if delivered is not None:
                delivered.append(steer)
    return [steer.id for steer in pending]


def take_steers(
    run_response: Any,
    messages: List[Message],
    role: str = "user",
    delivered: Optional[List[RunSteer]] = None,
) -> List[str]:
    """Append a run's pending steers to ``messages`` as user messages.

    Call it where a user message can follow, on the list the model loop reads: after a
    tool batch, or after an answer. Returns the ids to pass to :func:`ack_steers` once the
    messages are stored. ``delivered`` collects the steers this call appended. Never raises.
    """
    run_id = getattr(run_response, "run_id", None)
    if not run_id:
        return []
    try:
        pending = _steering_manager.get_pending_steers(run_id)
        return _append_steers(pending, messages, run_response, role, delivered) if pending else []
    except Exception as e:
        log_warning(f"Could not take in the steers of run {run_id}: {e}")
        return []


async def atake_steers(
    run_response: Any,
    messages: List[Message],
    role: str = "user",
    delivered: Optional[List[RunSteer]] = None,
) -> List[str]:
    """Async variant of :func:`take_steers`."""
    run_id = getattr(run_response, "run_id", None)
    if not run_id:
        return []
    try:
        pending = await _steering_manager.aget_pending_steers(run_id)
        return _append_steers(pending, messages, run_response, role, delivered) if pending else []
    except Exception as e:
        log_warning(f"Could not take in the steers of run {run_id}: {e}")
        return []


def _stored_run_in(session: Any, run_id: str) -> Any:
    runs = (session.get("runs") if isinstance(session, dict) else getattr(session, "runs", None)) or []
    for run in runs:
        if (run.get("run_id") if isinstance(run, dict) else getattr(run, "run_id", None)) == run_id:
            return run
    return None


def _steers_in(run: Any, steer_ids: List[str]) -> List[str]:
    messages = (run.get("messages") if isinstance(run, dict) else getattr(run, "messages", None)) or []
    roles = {
        message.get("role") if isinstance(message, dict) else getattr(message, "role", None) for message in messages
    }
    # A retry resumes a stored run only once it holds a tool result. Before that it starts
    # over from the run's input, without the steer: such a run does not hold it yet.
    if "tool" not in roles:
        return []
    stored = {message.get("id") if isinstance(message, dict) else getattr(message, "id", None) for message in messages}
    return [steer_id for steer_id in steer_ids if steer_id in stored]


def stored_steers(db: Any, run_id: Optional[str], session_id: Optional[str], steer_ids: Iterable[str]) -> List[str]:
    """The steers among ``steer_ids`` that the stored run holds as messages.

    A checkpoint write that fails is logged and not raised, and one that is refused
    because a newer attempt owns the run reports as handled. So the only proof that a
    steer was stored is to read the run back. Reads the database, never a cached
    session. Never raises: a run that cannot be read holds no steers.
    """
    ids = list(steer_ids)
    if db is None or not run_id or not ids:
        return []
    try:
        run = None
        try:
            run = db.get_run(run_id=run_id)
        except NotImplementedError:
            pass
        if run is None and session_id:
            # An adapter that keeps runs inside the session row.
            run = _stored_run_in(db.get_session(session_id=session_id, deserialize=False), run_id)
        return _steers_in(run, ids) if run is not None else []
    except Exception as e:
        log_warning(f"Could not confirm the stored steers of run {run_id}: {e}")
        return []


async def astored_steers(
    db: Any, run_id: Optional[str], session_id: Optional[str], steer_ids: Iterable[str]
) -> List[str]:
    """Async variant of :func:`stored_steers`. Accepts a sync or an async database."""
    ids = list(steer_ids)
    if db is None or not run_id or not ids:
        return []
    try:
        run = None
        try:
            run = db.get_run(run_id=run_id)
            if isawaitable(run):
                run = await run
        except NotImplementedError:
            pass
        if run is None and session_id:
            session = db.get_session(session_id=session_id, deserialize=False)
            if isawaitable(session):
                session = await session
            run = _stored_run_in(session, run_id)
        return _steers_in(run, ids) if run is not None else []
    except Exception as e:
        log_warning(f"Could not confirm the stored steers of run {run_id}: {e}")
        return []


def _holds_steer(run: Any, steer_id: str) -> bool:
    # Whatever the run's status. A failed run that is continued starts from its whole transcript,
    # so a steer it stores is one it will answer. This is not the rule of _steers_in(), which says
    # what a retry of the queue resumes from, and so what may be acknowledged.
    if run is None:
        return False
    messages = (run.get("messages") if isinstance(run, dict) else getattr(run, "messages", None)) or []
    return any(
        (message.get("id") if isinstance(message, dict) else getattr(message, "id", None)) == steer_id
        for message in messages
    )


def _run_ids(runs: Any) -> Set[str]:
    """The ids of the runs in a session row, or in a listing of runs."""
    if isinstance(runs, tuple):
        # A listing that is not deserialized: (rows, how many there are).
        runs = runs[0] if runs else []
    elif isinstance(runs, dict) or hasattr(runs, "runs"):
        runs = runs.get("runs") if isinstance(runs, dict) else getattr(runs, "runs", None)
    ids = {run.get("run_id") if isinstance(run, dict) else getattr(run, "run_id", None) for run in runs or []}
    return {run_id for run_id in ids if isinstance(run_id, str)}


def _refuse_silence(run_id: str, stored_run_id: str, seen: Set[str]) -> None:
    """Raise unless the reads that did not find ``run_id`` show that they read its session.

    Some adapters answer a read they could not make with nothing. A read that shows the run the
    session is known to store did read it; one that shows neither run, or shows the run that
    was just not found, is no answer.
    """
    if run_id in seen or stored_run_id not in seen:
        raise RuntimeError(f"Could not read run {run_id}: the database did not show run {stored_run_id} either")


def holds_steer(
    db: Any, run_id: str, session_id: Optional[str], steer_id: str, stored_run_id: Optional[str] = None
) -> bool:
    """Whether the stored run holds the steer, for a run that has stopped executing.

    A run holds a steer it stores as a message, whatever its status: a failed run that is
    continued starts from everything it stores, with or without a tool result. That is not the
    rule of :func:`stored_steers`, which says what a retry of the queue resumes from.
    Unlike :func:`stored_steers` this does not catch what the database raises: the caller decides
    from the answer whether the steer's message still has to run, and must not take a failed read for a no.

    ``stored_run_id`` names a run the caller knows this session stores. With it, a run that is
    not found counts as not stored only when the database shows that other run: an adapter that
    answers a failed read with nothing would otherwise be taken to say the steer was not held.
    """
    run = None
    seen: Set[str] = set()
    try:
        run = db.get_run(run_id=run_id)
    except NotImplementedError:
        pass
    if run is None and session_id:
        # An adapter that keeps runs inside the session row.
        session = db.get_session(session_id=session_id, deserialize=False)
        run, seen = _stored_run_in(session, run_id), _run_ids(session)
    if run is None and stored_run_id is not None:
        list_runs = getattr(db, "get_runs", None)
        if stored_run_id not in seen and session_id and list_runs is not None:
            seen = seen | _run_ids(list_runs(session_id=session_id, deserialize=False))
        _refuse_silence(run_id, stored_run_id, seen)
    return _holds_steer(run, steer_id)


async def aholds_steer(
    db: Any, run_id: str, session_id: Optional[str], steer_id: str, stored_run_id: Optional[str] = None
) -> bool:
    """Async variant of :func:`holds_steer`. Accepts a sync or an async database."""
    run = None
    seen: Set[str] = set()
    try:
        run = db.get_run(run_id=run_id)
        if isawaitable(run):
            run = await run
    except NotImplementedError:
        pass
    if run is None and session_id:
        session = db.get_session(session_id=session_id, deserialize=False)
        if isawaitable(session):
            session = await session
        run, seen = _stored_run_in(session, run_id), _run_ids(session)
    if run is None and stored_run_id is not None:
        list_runs = getattr(db, "get_runs", None)
        if stored_run_id not in seen and session_id and list_runs is not None:
            listed = list_runs(session_id=session_id, deserialize=False)
            if isawaitable(listed):
                listed = await listed
            seen = seen | _run_ids(listed)
        _refuse_silence(run_id, stored_run_id, seen)
    return _holds_steer(run, steer_id)


def withdraw_steers(run_id: Optional[str], steer_ids: Iterable[str]) -> None:
    """Drop steers a run must not take in any more.

    Unlike :func:`ack_steers` this raises when the steers could not be dropped: the caller runs
    their messages elsewhere, and must know they cannot also be taken in by the run.
    """
    ids = list(steer_ids)
    if run_id and ids:
        _steering_manager.withdraw_steers(run_id, ids)


async def awithdraw_steers(run_id: Optional[str], steer_ids: Iterable[str]) -> None:
    """Async variant of :func:`withdraw_steers`."""
    ids = list(steer_ids)
    if run_id and ids:
        await _steering_manager.awithdraw_steers(run_id, ids)


def ack_steers(run_id: Optional[str], steer_ids: Iterable[str]) -> None:
    """Drop the steers a run has stored. Never raises."""
    ids = list(steer_ids)
    if not run_id or not ids:
        return
    try:
        _steering_manager.ack_steers(run_id, ids)
    except Exception as e:
        log_warning(f"Could not acknowledge the steers of run {run_id}: {e}")


async def aack_steers(run_id: Optional[str], steer_ids: Iterable[str]) -> None:
    """Async variant of :func:`ack_steers`."""
    ids = list(steer_ids)
    if not run_id or not ids:
        return
    try:
        await _steering_manager.aack_steers(run_id, ids)
    except Exception as e:
        log_warning(f"Could not acknowledge the steers of run {run_id}: {e}")


def without_interrupted_text(accumulated: Any, interrupted: Optional[str]) -> Any:
    """The content a streaming run has added up, without the text of a model call a steer stopped.

    That text stays in the run's messages, as the assistant message the steer follows. It is not
    part of the run's content: the model answers again, and a plain run would never have held it.
    """
    if not interrupted or not isinstance(accumulated, str) or not accumulated.endswith(interrupted):
        return accumulated
    return accumulated[: -len(interrupted)] or None


def _report_dropped(run_id: str, pending: List[RunSteer], dropped: int, run_output: Any) -> None:
    # A steer the run's messages hold was taken in: only its acknowledgement was missing (a steer
    # that stopped the run before its first tool result is not acknowledged until the run ends).
    held = {getattr(message, "id", None) for message in getattr(run_output, "messages", None) or []}
    missed = dropped - sum(1 for steer in pending if steer.id in held)
    if missed > 0:
        log_warning(f"Run {run_id} ended without taking in {missed} steer(s): dropped")


def drop_steers(run_id: Optional[str], run_output: Any = None) -> None:
    """Drop the steers still held for a run. Call it when the run has ended for good. Never raises.

    ``run_output`` is the run that ended. The steers its messages do not hold were never taken in,
    which is logged.
    """
    if not run_id:
        return
    try:
        pending = _steering_manager.get_pending_steers(run_id)
        dropped = _steering_manager.drop_steers(run_id)
    except Exception as e:
        log_warning(f"Could not drop the steers of run {run_id}: {e}")
        return
    _report_dropped(run_id, pending, dropped, run_output)


async def adrop_steers(run_id: Optional[str], run_output: Any = None) -> None:
    """Async variant of :func:`drop_steers`."""
    if not run_id:
        return
    try:
        pending = await _steering_manager.aget_pending_steers(run_id)
        dropped = await _steering_manager.adrop_steers(run_id)
    except Exception as e:
        log_warning(f"Could not drop the steers of run {run_id}: {e}")
        return
    _report_dropped(run_id, pending, dropped, run_output)


def drain_steers(steered: List[RunSteer], reported: Optional[Set[str]] = None) -> Iterator[RunSteer]:
    """Empty ``steered``, the steers a run took in, yielding each one to report.

    ``reported`` holds the ids already yielded. A steer a failed fallback model had taken in is
    taken in again by the next one; with ``reported`` it is yielded once.
    """
    while steered:
        steer = steered.pop(0)
        if reported is not None:
            if steer.id in reported:
                continue
            reported.add(steer.id)
        yield steer


class BaseToolBatchCallback:
    """What a run does at each point where it can take a steer in. Passed to the model as ``after_tool_results``.

    The model calls it after each tool batch, and calls ``before_stop`` when it has an answer and is
    about to stop. Both take in the steers sent to the run, as user messages on ``messages``, the
    list the model reads. ``steered`` collects them, for the caller to report.

    ``checkpoint`` stores the run, steers included: it is called with the model response and
    ``messages`` after each tool batch, and before a stop that took a steer in. A steer is
    acknowledged only once the stored run is read back from ``db`` and holds it, so a run that
    stops before that, or whose write failed, finds the steer again when it is resumed.

    A fallback model runs on its own copy of the messages: ``for_messages`` gives the callback of
    that copy. The steers taken into it are acknowledged by ``messages_kept`` once its attempt
    succeeded, and an attempt that failed leaves them for the next one.

    The model loop asks this object more than to be called (``before_stop``, ``steers_wait``,
    ``taken_in``), so code that needs to see each model response does not wrap it in a function:
    ``observing`` gives a callback that shows it each response first.
    """

    def __init__(
        self,
        run_response: Any,
        messages: List[Message],
        *,
        role: str = "user",
        steered: Optional[List[RunSteer]] = None,
        checkpoint: Optional[Callable[[Any, List[Message]], Any]] = None,
        db: Any = None,
        session_id: Optional[str] = None,
    ):
        self.run_response = run_response
        self.messages = messages
        self.role = role
        self.steered = steered
        self.checkpoint = checkpoint
        self.db = db
        self.session_id = session_id
        # How many steers this callback appended to ``messages``
        self.taken_in = 0
        # True on the callback of a fallback attempt, which holds the steers it took in until its messages are kept.
        self._of_attempt = False
        self._held: List[str] = []
        # Shown each model response before it is stored, the one added last first (see ``observing``).
        self._observers: List[Callable[[Any], Any]] = []

    @property
    def run_id(self) -> Optional[str]:
        return getattr(self.run_response, "run_id", None)

    def for_messages(self, messages: List[Message]) -> Any:
        """The callback of a fallback attempt, which runs the model loop on ``messages``, its own copy."""
        attempt = type(self)(
            self.run_response,
            messages,
            role=self.role,
            steered=self.steered,
            checkpoint=self.checkpoint,
            db=self.db,
            session_id=self.session_id,
        )
        attempt._of_attempt = True
        attempt._observers = list(self._observers)
        return attempt

    def observing(self, observe: Callable[[Any], Any]) -> Any:
        """This callback, with ``observe`` shown each model response before the run is stored.

        The callback stores what ``observe`` returns, so it may return the response it was given
        or another view of it. The observer added last is shown the response first. Returns a
        copy: this callback is left as it is.
        """
        observed = copy(self)
        observed._observers = [*self._observers, observe]
        observed._held = list(self._held)
        return observed

    def _observed(self, model_response: Any) -> Any:
        for observe in reversed(self._observers):
            model_response = observe(model_response)
        return model_response


class ToolBatchCallback(BaseToolBatchCallback):
    """The callback of a sync run. ``checkpoint`` is a plain function."""

    def __call__(self, model_response: Any) -> None:
        before = len(self.messages)
        taken = take_steers(self.run_response, self.messages, self.role, self.steered)
        self.taken_in += len(self.messages) - before
        self._store(model_response, taken)

    def steers_wait(self) -> bool:
        """Whether steers wait for the run. Takes none in. False when the manager cannot be asked."""
        if not self.run_id:
            return False
        try:
            return bool(_steering_manager.get_pending_steers(self.run_id))
        except Exception as e:
            log_warning(f"Could not look for the steers of run {self.run_id}: {e}")
            return False

    def before_stop(self, model_response: Any) -> bool:
        """Take in the steers sent while the model answered. True when there are some: the model is called once more."""
        before = len(self.messages)
        taken = take_steers(self.run_response, self.messages, self.role, self.steered)
        if len(self.messages) == before:
            return False
        self.taken_in += len(self.messages) - before
        try:
            self._store(model_response, taken)
        except Exception as e:
            # The steer is in the messages: the model answers it whether or not it could be stored.
            log_warning(f"Could not store the steers run {self.run_id} took in before it stopped: {e}")
        return True

    def messages_kept(self) -> None:
        """Acknowledge the steers a fallback attempt took in: its messages are the run's now."""
        held, self._held = self._held, []
        ack_steers(self.run_id, held)

    def _store(self, model_response: Any, taken: List[str]) -> None:
        model_response = self._observed(model_response)
        if self.checkpoint is not None:
            self.checkpoint(model_response, self.messages)
            if self.db is not None:
                # A failed or fenced-out checkpoint write is not raised: keep the steers the store does not hold.
                taken = stored_steers(self.db, self.run_id, self.session_id, taken)
        if self._of_attempt:
            self._held.extend(taken)
        else:
            ack_steers(self.run_id, taken)


class AsyncToolBatchCallback(BaseToolBatchCallback):
    """The callback of an async run. ``checkpoint`` is a coroutine function."""

    checkpoint: Optional[Callable[[Any, List[Message]], Awaitable[None]]]

    async def __call__(self, model_response: Any) -> None:
        before = len(self.messages)
        taken = await atake_steers(self.run_response, self.messages, self.role, self.steered)
        self.taken_in += len(self.messages) - before
        await self._store(model_response, taken)

    async def steers_wait(self) -> bool:
        """Async variant of :meth:`ToolBatchCallback.steers_wait`."""
        if not self.run_id:
            return False
        try:
            return bool(await _steering_manager.aget_pending_steers(self.run_id))
        except Exception as e:
            log_warning(f"Could not look for the steers of run {self.run_id}: {e}")
            return False

    async def before_stop(self, model_response: Any) -> bool:
        """Async variant of :meth:`ToolBatchCallback.before_stop`."""
        before = len(self.messages)
        taken = await atake_steers(self.run_response, self.messages, self.role, self.steered)
        if len(self.messages) == before:
            return False
        self.taken_in += len(self.messages) - before
        try:
            await self._store(model_response, taken)
        except Exception as e:
            # The steer is in the messages: the model answers it whether or not it could be stored.
            log_warning(f"Could not store the steers run {self.run_id} took in before it stopped: {e}")
        return True

    async def messages_kept(self) -> None:
        """Async variant of :meth:`ToolBatchCallback.messages_kept`."""
        held, self._held = self._held, []
        await aack_steers(self.run_id, held)

    async def _store(self, model_response: Any, taken: List[str]) -> None:
        model_response = self._observed(model_response)
        if self.checkpoint is not None:
            await self.checkpoint(model_response, self.messages)
            if self.db is not None:
                # A failed or fenced-out checkpoint write is not raised: keep the steers the store does not hold.
                taken = await astored_steers(self.db, self.run_id, self.session_id, taken)
        if self._of_attempt:
            self._held.extend(taken)
        else:
            await aack_steers(self.run_id, taken)
