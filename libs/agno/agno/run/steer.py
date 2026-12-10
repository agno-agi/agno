"""Run steering: a message sent to a run while it executes.

A steer waits in the steering manager until the run's next tool-batch boundary,
the one point where every tool call has its result and a user message can follow.
There the run appends it to its messages, so the next model call sees it. A run
that makes no further tool call never takes it in.

A steer sent with ``interrupt=True`` does not wait for that boundary. The run stops
the model call or the tool batch it is in, gives every tool call that has no result
one that says it was interrupted, and takes the steer in. Only the async run paths
can be stopped that way; elsewhere such a steer waits for the boundary like any other.
"""

import asyncio
from inspect import isawaitable
from typing import Any, AsyncIterator, Awaitable, Iterable, List, Optional, Set, TypeVar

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
    """Set a custom steering manager."""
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
    """Send a message to a run that is executing.

    It is taken in at the run's next tool-batch boundary. With ``interrupt=True`` the run
    stops the model call or the tool batch it is in and takes it in at once.

    ``steer_id`` names the steer, and so the message the run stores for it. A steer sent again
    under the id of one that still waits replaces it; the run does not take in an id it already holds.
    """
    steer = _new_steer(input, interrupt, steer_id)
    _steering_manager.add_steer(run_id, steer)
    return steer


async def asteer_run(run_id: str, input: str, interrupt: bool = False, steer_id: Optional[str] = None) -> RunSteer:
    """Send a message to a run that is executing (async version)."""
    steer = _new_steer(input, interrupt, steer_id)
    await _steering_manager.aadd_steer(run_id, steer)
    return steer


class RunInterrupted(Exception):
    """Raised inside the model loop when a steer stopped the model call or the tool batch it was in."""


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


class ToolBatchInterrupt:
    """Cancels the tasks of one tool batch when the run is interrupted."""

    def __init__(self, interrupt: RunInterrupt):
        self.interrupt = interrupt
        self._tasks: List["asyncio.Future[Any]"] = []
        self._watcher: Optional["asyncio.Future[None]"] = None

    @property
    def fired(self) -> bool:
        return self.interrupt.fired

    def watch(self, tasks: Iterable["asyncio.Future[Any]"]) -> None:
        """Cancel these tasks when the run is interrupted, or at once when it already was."""
        self._tasks.extend(tasks)
        if self.interrupt.fired:
            self._stop()
        elif self._watcher is None:
            self._watcher = asyncio.ensure_future(self._wait())

    async def _wait(self) -> None:
        await self.interrupt.wait()
        self._stop()

    def _stop(self) -> None:
        for task in self._tasks:
            if not task.done():
                task.cancel()

    async def aclose(self) -> None:
        if self._watcher is not None:
            self._watcher.cancel()
            await asyncio.gather(self._watcher, return_exceptions=True)


T = TypeVar("T")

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

    Call it at a tool-batch boundary, on the list the model loop reads. Returns the
    ids to pass to :func:`ack_steers` once the messages are stored. ``delivered``
    collects the steers this call appended. Never raises.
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


# A run with one of these statuses is not executed again: what it stores is all it will ever hold.
_FINAL_STATUSES = ("COMPLETED", "CANCELLED", "REGENERATED")


def _holds_steer(run: Any, steer_id: str) -> bool:
    if run is None:
        return False
    status = run.get("status") if isinstance(run, dict) else getattr(run, "status", None)
    if str(getattr(status, "value", status)).upper() not in _FINAL_STATUSES:
        # A run that can be executed again holds the steer only if that execution starts from it.
        return bool(_steers_in(run, [steer_id]))
    messages = (run.get("messages") if isinstance(run, dict) else getattr(run, "messages", None)) or []
    return any(
        (message.get("id") if isinstance(message, dict) else getattr(message, "id", None)) == steer_id
        for message in messages
    )


def holds_steer(db: Any, run_id: str, session_id: Optional[str], steer_id: str) -> bool:
    """Whether the stored run holds the steer, for a run that has stopped executing.

    A completed or cancelled run holds a steer it stores as a message. A run that can be
    executed again (a failed one) holds it only when that execution would start from it.
    Unlike :func:`stored_steers` this does not catch what the database raises: the caller decides
    from the answer whether the steer's message still has to run, and must not take a failed read for a no.
    """
    run = None
    try:
        run = db.get_run(run_id=run_id)
    except NotImplementedError:
        pass
    if run is None and session_id:
        # An adapter that keeps runs inside the session row.
        run = _stored_run_in(db.get_session(session_id=session_id, deserialize=False), run_id)
    return _holds_steer(run, steer_id)


async def aholds_steer(db: Any, run_id: str, session_id: Optional[str], steer_id: str) -> bool:
    """Async variant of :func:`holds_steer`. Accepts a sync or an async database."""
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
    return _holds_steer(run, steer_id)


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
