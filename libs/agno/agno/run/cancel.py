"""Run cancellation management."""

import asyncio
import functools
import inspect
from contextvars import ContextVar
from typing import Any, Callable, Dict, Optional, Set

from agno.run.cancellation_management.base import BaseRunCancellationManager
from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager
from agno.utils.log import log_debug, logger

# The session a REST cancel named, read by the paused-run write even through an override's super() call
_cancel_session_id: ContextVar[Optional[str]] = ContextVar("_cancel_session_id", default=None)

# Global cancellation manager instance
_cancellation_manager: BaseRunCancellationManager = InMemoryRunCancellationManager()
# True once set_cancellation_manager() has been called. The import-time
# in-memory default does NOT set this - it is what lets queue wiring
# distinguish the default nobody chose (replaceable) from an explicitly
# configured manager (never replaced). An isinstance check cannot make that
# distinction for in-memory managers and their subclasses.
_cancellation_manager_explicitly_set: bool = False

# Per team run_id, the async delegate tasks the model spawned. The team's cancel
# handler awaits these before persisting so each member's post-cancel
# add_member_run lands on run_response in time.
_member_drain_tasks: Dict[str, Set[asyncio.Task]] = {}


def set_cancellation_manager(manager: BaseRunCancellationManager) -> None:
    """Set a custom cancellation manager.

    Args:
        manager: A BaseRunCancellationManager instance or subclass.

    Example:
        ```python
        class MyCustomManager(BaseRunCancellationManager):
            ....

        set_cancellation_manager(MyCustomManager())
        ```
    """
    global _cancellation_manager, _cancellation_manager_explicitly_set
    _cancellation_manager = manager
    _cancellation_manager_explicitly_set = True
    logger.info(f"Cancellation manager set to {type(manager).__name__}")


def get_cancellation_manager() -> BaseRunCancellationManager:
    """Get the current cancellation manager instance."""
    return _cancellation_manager


def cancellation_manager_explicitly_set() -> bool:
    """Whether a manager was ever installed via ``set_cancellation_manager()``.

    False means the process is running on the import-time in-memory default,
    which coordination wiring may replace.
    """
    return _cancellation_manager_explicitly_set


def register_run(run_id: str) -> None:
    """Register a new run for cancellation tracking."""
    _cancellation_manager.register_run(run_id)


async def aregister_run(run_id: str) -> None:
    """Register a new run for cancellation tracking (async version)."""
    await _cancellation_manager.aregister_run(run_id)


def cancel_run(run_id: str) -> bool:
    """Cancel a run."""
    return _cancellation_manager.cancel_run(run_id)


async def acancel_run(run_id: str) -> bool:
    """Cancel a run (async version)."""
    return await _cancellation_manager.acancel_run(run_id)


class cancel_method:
    """Bind a component's cancel_run to its instance, or to None when called on the class.

    On an instance it can also save a paused run as cancelled; on the class it only stores the cancel, as before.
    """

    def __init__(self, func: Callable[..., Any]) -> None:
        self.func = func
        self.__doc__ = func.__doc__

    def __get__(self, obj: Any, objtype: Any = None) -> Callable[..., Any]:
        return functools.partial(self.func, obj)


async def acall_cancel_run(component: Any, run_id: str, session_id: Optional[str]) -> Any:
    """Call component.acancel_run(run_id), saving a paused run as cancelled only in session_id when given.

    Called with run_id alone, as subclasses may override acancel_run with that older signature; the session reaches
    the paused-run write through a context variable, so an override that calls super() keeps the check.
    """
    token = _cancel_session_id.set(session_id)
    try:
        return await component.acancel_run(run_id=run_id)
    finally:
        _cancel_session_id.reset(token)


def _is_own_paused_run(stored: Any, component_type: str, component_id: Optional[str]) -> bool:
    from agno.run.base import RunStatus

    if stored is None or isinstance(stored, dict) or stored.status != RunStatus.paused:
        return False
    return getattr(stored, f"{component_type}_id", None) == component_id


def _cancel_paused_args(db: Any, run_id: str, stored: Any) -> Optional[tuple]:
    from agno.run.base import CancellationStage, RunStatus

    # Only as one atomic step that finds the run still paused: a continue that saved the run first must win, and a
    # read followed by a write cannot promise that. Without it the run stays paused, with the cancel's intent stored
    if not callable(getattr(db, "update_run_if_matches", None)):
        log_debug(f"Run {run_id} stays paused: {type(db).__name__} cannot cancel a paused run atomically")
        return None
    fields = {"status": RunStatus.cancelled.value, "cancellation_stage": CancellationStage.paused.value}
    return (run_id, stored.session_id, {"status": RunStatus.paused.value}, fields)


def _has_db(db: Any) -> bool:
    from agno.remote.base import RemoteDb

    return db is not None and not isinstance(db, RemoteDb)


def cancel_paused_run(
    db: Any, run_id: str, *, component_type: str, component_id: Optional[str], session_id: Optional[str] = None
) -> bool:
    """Save a paused run as cancelled, and return whether it was.

    A cancel only asks a running run to stop at its next checkpoint, and a paused run is not running anywhere,
    so without this it stays PAUSED. The write is one atomic step that applies only while the run is still paused,
    so a continue that took the run first wins. It needs an adapter with a conditional update (``update_run_if_matches``:
    Postgres and SQLite); on any other the run stays paused. A run on a durable queue ticket is cancelled by the queue.
    """
    if not _has_db(db):
        return False
    if inspect.iscoroutinefunction(getattr(db, "get_run", None)):
        log_debug(f"Run {run_id} stays paused: use acancel_run with an async db")
        return False
    stored = db.get_run(run_id)
    if not _is_own_paused_run(stored, component_type, component_id):
        return False
    session_id = session_id if session_id is not None else _cancel_session_id.get()
    if session_id is not None and stored.session_id != session_id:
        return False
    args = _cancel_paused_args(db, run_id, stored)
    return args is not None and bool(db.update_run_if_matches(*args, user_id=stored.user_id))


async def acancel_paused_run(
    db: Any, run_id: str, *, component_type: str, component_id: Optional[str], session_id: Optional[str] = None
) -> bool:
    """Save a paused run as cancelled, and return whether it was (async version of ``cancel_paused_run``)."""
    from agno.agents._hitl import db_call

    if not _has_db(db):
        return False
    stored = await db_call(db, "get_run", run_id)
    if not _is_own_paused_run(stored, component_type, component_id):
        return False
    session_id = session_id if session_id is not None else _cancel_session_id.get()
    if session_id is not None and stored.session_id != session_id:
        return False
    args = _cancel_paused_args(db, run_id, stored)
    return args is not None and bool(await db_call(db, "update_run_if_matches", *args, user_id=stored.user_id))


def is_cancelled(run_id: str) -> bool:
    """Check if a run is cancelled."""
    return _cancellation_manager.is_cancelled(run_id)


async def ais_cancelled(run_id: str) -> bool:
    """Check if a run is cancelled (async version)."""
    return await _cancellation_manager.ais_cancelled(run_id)


def cleanup_run(run_id: str) -> None:
    """Clean up cancellation tracking for a completed run."""
    _cancellation_manager.cleanup_run(run_id)


async def acleanup_run(run_id: str) -> None:
    """Clean up cancellation tracking for a completed run (async version)."""
    await _cancellation_manager.acleanup_run(run_id)


def raise_if_cancelled(run_id: str) -> None:
    """Check if a run should be cancelled and raise exception if so."""
    _cancellation_manager.raise_if_cancelled(run_id)


async def araise_if_cancelled(run_id: str) -> None:
    """Check if a run should be cancelled and raise exception if so (async version)."""
    await _cancellation_manager.araise_if_cancelled(run_id)


def get_active_runs() -> Dict[str, bool]:
    """Get all currently tracked runs and their cancellation status."""
    return _cancellation_manager.get_active_runs()


async def aget_active_runs() -> Dict[str, bool]:
    """Get all currently tracked runs and their cancellation status (async version)."""
    return await _cancellation_manager.aget_active_runs()


def register_member_run(team_run_id: str, member_run_id: str) -> None:
    """Record that a member run belongs to a team run for cancel-cascade."""
    _cancellation_manager.register_member_run(team_run_id, member_run_id)


async def aregister_member_run(team_run_id: str, member_run_id: str) -> None:
    """Record that a member run belongs to a team run for cancel-cascade (async version)."""
    await _cancellation_manager.aregister_member_run(team_run_id, member_run_id)


def get_member_run_ids(team_run_id: str) -> Set[str]:
    """Return the in-flight member run_ids of a team run."""
    return _cancellation_manager.get_member_run_ids(team_run_id)


async def aget_member_run_ids(team_run_id: str) -> Set[str]:
    """Return the in-flight member run_ids of a team run (async version)."""
    return await _cancellation_manager.aget_member_run_ids(team_run_id)


def cleanup_member_runs(team_run_id: str) -> None:
    """Drop a team run's member tracking when the team run finishes."""
    _cancellation_manager.cleanup_member_runs(team_run_id)
    _member_drain_tasks.pop(team_run_id, None)


async def acleanup_member_runs(team_run_id: str) -> None:
    """Drop a team run's member tracking when the team run finishes (async version)."""
    await _cancellation_manager.acleanup_member_runs(team_run_id)
    _member_drain_tasks.pop(team_run_id, None)


def register_member_drain_task(team_run_id: str, task: asyncio.Task) -> None:
    """Track an async delegate task so its post-cancel cleanup can be awaited."""
    _member_drain_tasks.setdefault(team_run_id, set()).add(task)

    def _discard(t: asyncio.Task) -> None:
        # Drop the finished task and the now-empty bucket so the run never leaks
        # an empty set if cleanup_member_runs is not reached.
        tasks = _member_drain_tasks.get(team_run_id)
        if tasks is not None:
            tasks.discard(t)
            if not tasks:
                _member_drain_tasks.pop(team_run_id, None)

    task.add_done_callback(_discard)


async def adrain_member_tasks(team_run_id: str, timeout: float = 5.0) -> None:
    """Await all in-flight delegate tasks for a team run, bounded by timeout."""
    tasks = {t for t in _member_drain_tasks.get(team_run_id, set()) if not t.done()}
    if not tasks:
        return
    try:
        await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning(f"Timed out draining {len(tasks)} member task(s) for run {team_run_id}")
