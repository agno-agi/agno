"""Run steering: a message sent to a run while it executes.

A steer waits in the steering manager until the run's next tool-batch boundary,
the one point where every tool call has its result and a user message can follow.
There the run appends it to its messages, so the next model call sees it. A run
that makes no further tool call never takes it in.
"""

from inspect import isawaitable
from typing import Any, Iterable, List, Optional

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


def _new_steer(input: str) -> RunSteer:
    if not isinstance(input, str) or not input.strip():
        raise ValueError("A steer needs a non-empty text input")
    return RunSteer(content=input)


def steer_run(run_id: str, input: str) -> RunSteer:
    """Send a message to a run that is executing. It is taken in at the run's next tool-batch boundary."""
    steer = _new_steer(input)
    _steering_manager.add_steer(run_id, steer)
    return steer


async def asteer_run(run_id: str, input: str) -> RunSteer:
    """Send a message to a run that is executing (async version)."""
    steer = _new_steer(input)
    await _steering_manager.aadd_steer(run_id, steer)
    return steer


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
