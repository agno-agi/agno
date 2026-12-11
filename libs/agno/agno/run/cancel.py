"""Run cancellation management."""

import asyncio
from dataclasses import replace
from threading import Lock
from time import monotonic
from typing import Any, Dict, Optional, Set
from uuid import uuid4

from agno.run.cancellation_management.base import BaseRunCancellationManager, RunOwner
from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager
from agno.utils.log import logger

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


# The runs that registered in this process, and when. A cancellation manager shared between
# processes lists the runs of all of them, so it cannot say a run executes here.
_local_runs: Dict[str, float] = {}
# A run whose cleanup was missed is forgotten after the in-memory manager's default TTL.
_LOCAL_RUN_TTL_SECONDS = 86400.0


# The executions that registered in this process under a run id another execution held. Each one's
# cleanup leaves the registration in place: the run id is in use until the last of them has ended.
_duplicate_executions: Dict[str, Set[Optional[str]]] = {}
_duplicate_executions_lock = Lock()


def _note_local_run(run_id: str) -> None:
    now = monotonic()
    if len(_local_runs) >= 1024:
        for stale in [known for known, at in list(_local_runs.items()) if now - at > _LOCAL_RUN_TTL_SECONDS]:
            _local_runs.pop(stale, None)
            _duplicate_executions.pop(stale, None)
    _local_runs[run_id] = now


def _execution_id_of(run_response: Any) -> str:
    """An id for this execution of a run: the same each time it is asked of the same run output."""
    execution_id = getattr(run_response, "_execution_id", None)
    if execution_id is None:
        execution_id = uuid4().hex
        setattr(run_response, "_execution_id", execution_id)
    return execution_id


def _note_duplicate_execution(run_id: str, owner: RunOwner, held_by: Optional[RunOwner], was_here: bool) -> None:
    """Note an execution that registered under a run id another execution holds.

    ``held_by`` is the owner the manager kept, the first one. An owner that differs in its execution
    alone is another execution only when the run was registered in this process already: the manager
    of another process can still hold the owner of an execution that died there, which a retry replaces.
    """
    if held_by is None or held_by == owner:
        return
    if not was_here and replace(held_by, execution_id=owner.execution_id) == owner:
        return
    with _duplicate_executions_lock:
        _duplicate_executions.setdefault(run_id, set()).add(owner.execution_id)


def _a_duplicate_execution_ended(run_id: str) -> bool:
    """Whether this cleanup is one of two executions under the run id: the other still holds the registration."""
    with _duplicate_executions_lock:
        duplicates = _duplicate_executions.get(run_id)
        if not duplicates:
            return False
        duplicates.pop()
        if not duplicates:
            del _duplicate_executions[run_id]
        return True


def is_run_registered_here(run_id: str) -> bool:
    """Whether the run registered as executing in this process and has not been cleaned up."""
    at = _local_runs.get(run_id)
    return at is not None and monotonic() - at <= _LOCAL_RUN_TTL_SECONDS


async def ais_run_registered_here(run_id: str) -> bool:
    """Whether the run registered as executing in this process (async version)."""
    return is_run_registered_here(run_id)


def register_run(run_id: str, owner: Optional[RunOwner] = None) -> None:
    """Register a new run for cancellation tracking. ``owner`` is kept for as long as the run executes.

    The first owner of a run id stays. A second execution that registers under the id while the first
    holds it does not take the registration down when it ends.
    """
    was_here = is_run_registered_here(run_id)
    _note_local_run(run_id)
    _cancellation_manager.register_run(run_id)
    if owner is not None:
        _cancellation_manager.set_run_owner(run_id, owner)
        _note_duplicate_execution(run_id, owner, _cancellation_manager.get_run_owner(run_id), was_here)


async def aregister_run(run_id: str, owner: Optional[RunOwner] = None) -> None:
    """Register a new run for cancellation tracking (async version)."""
    was_here = is_run_registered_here(run_id)
    _note_local_run(run_id)
    await _cancellation_manager.aregister_run(run_id)
    if owner is not None:
        await _cancellation_manager.aset_run_owner(run_id, owner)
        _note_duplicate_execution(run_id, owner, await _cancellation_manager.aget_run_owner(run_id), was_here)


def get_run_owner(run_id: str) -> Optional[RunOwner]:
    """Who a run that is executing belongs to, or None when it is not known."""
    return _cancellation_manager.get_run_owner(run_id)


async def aget_run_owner(run_id: str) -> Optional[RunOwner]:
    """Who a run that is executing belongs to (async version)."""
    return await _cancellation_manager.aget_run_owner(run_id)


def cancel_run(run_id: str) -> bool:
    """Cancel a run."""
    return _cancellation_manager.cancel_run(run_id)


async def acancel_run(run_id: str) -> bool:
    """Cancel a run (async version)."""
    return await _cancellation_manager.acancel_run(run_id)


def is_cancelled(run_id: str) -> bool:
    """Check if a run is cancelled."""
    return _cancellation_manager.is_cancelled(run_id)


async def ais_cancelled(run_id: str) -> bool:
    """Check if a run is cancelled (async version)."""
    return await _cancellation_manager.ais_cancelled(run_id)


def cleanup_run(run_id: str) -> None:
    """Clean up cancellation tracking for a completed run."""
    if _a_duplicate_execution_ended(run_id):
        return
    _local_runs.pop(run_id, None)
    _cancellation_manager.cleanup_run(run_id)


async def acleanup_run(run_id: str) -> None:
    """Clean up cancellation tracking for a completed run (async version)."""
    if _a_duplicate_execution_ended(run_id):
        return
    _local_runs.pop(run_id, None)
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


def is_run_executing(run_id: str) -> bool:
    """Whether a run is registered as executing and nobody asked to cancel it."""
    return _cancellation_manager.is_executing(run_id)


async def ais_run_executing(run_id: str) -> bool:
    """Whether a run is registered as executing and nobody asked to cancel it (async version)."""
    return await _cancellation_manager.ais_executing(run_id)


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


def keep_stopped_run(cancellation: BaseException, run_response: Any) -> None:
    """Hand the run that the cancellation of its task stopped to whoever awaited it.

    The run cannot be returned, because the cancellation carries on up. It rides on the exception
    instead. A team reads it to record the run of a member that a steer, or the end of the team's own
    task, stopped while it executed.
    """
    cancellation.stopped_run = run_response  # type: ignore[attr-defined]


def stopped_run(cancellation: BaseException) -> Optional[Any]:
    """The run a cancellation stopped, when the run handed it over (see keep_stopped_run)."""
    return getattr(cancellation, "stopped_run", None)
