"""Run cancellation management."""

import asyncio
from dataclasses import replace
from threading import Lock
from time import monotonic
from typing import Any, Dict, Optional, Set, Tuple
from uuid import uuid4

from agno.run.base import RunStatus
from agno.run.cancellation_management.base import BaseRunCancellationManager, RunOwner
from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager
from agno.run.steer import adrop_steers, drop_steers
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


class _LocalRuns:
    """The executions registered in this process, by run id.

    A cancellation manager shared between processes lists the runs of all of them, so it cannot say
    a run executes here. It also keeps one registration per run id, whoever registers under it: this
    says when the last execution under an id has ended, so that an execution that ends while another
    still runs under the id does not take the registration down.
    """

    # A run whose cleanup was missed is forgotten after the in-memory manager's default TTL.
    TTL_SECONDS = float(InMemoryRunCancellationManager.DEFAULT_TTL_SECONDS)
    # Runs past their TTL are looked for only once this many are registered
    PURGE_ABOVE = 1024

    def __init__(self) -> None:
        # Sync runs register from their own threads.
        self._lock = Lock()
        self._registered_at: Dict[str, float] = {}
        self._executions: Dict[str, Set[str]] = {}
        # The run ids whose registration an execution of another process holds.
        self._held_elsewhere: Set[str] = set()

    def _forget(self, run_id: str) -> None:
        self._registered_at.pop(run_id, None)
        self._executions.pop(run_id, None)
        self._held_elsewhere.discard(run_id)

    def add(self, run_id: str, execution_id: Optional[str] = None) -> None:
        """Note an execution that registers under ``run_id``. One that registers twice is noted once."""
        now = monotonic()
        with self._lock:
            if len(self._registered_at) >= self.PURGE_ABOVE:
                for stale in [known for known, at in self._registered_at.items() if now - at > self.TTL_SECONDS]:
                    self._forget(stale)
            self._registered_at[run_id] = now
            if execution_id is not None:
                self._executions.setdefault(run_id, set()).add(execution_id)

    def has(self, run_id: str) -> bool:
        with self._lock:
            at = self._registered_at.get(run_id)
            return at is not None and monotonic() - at <= self.TTL_SECONDS

    def note_holder(self, run_id: str, owner: RunOwner, held_by: Optional[RunOwner]) -> None:
        """Note whether the registration of ``run_id`` is held by an execution of another process.

        ``owner`` is the execution that just registered and ``held_by`` the owner the manager kept,
        the first one. An owner that differs in its execution alone, of an execution not known here,
        is what an execution that died in another process left behind: a retry replaces it.
        """
        if held_by is None or held_by == owner:
            return
        with self._lock:
            if held_by.execution_id in self._executions.get(run_id, ()):
                return
            if replace(held_by, execution_id=owner.execution_id) != owner:
                self._held_elsewhere.add(run_id)

    def end(self, run_id: str, execution_id: Optional[str] = None) -> bool:
        """Note that an execution under ``run_id`` ended. True when the registration is to be taken down.

        It stays while another execution here runs under the id, and when an execution of another
        process holds it. ``execution_id`` is None when the caller cannot tell which execution ended.
        """
        with self._lock:
            executions = self._executions.get(run_id)
            if executions:
                if execution_id is None:
                    executions.pop()
                else:
                    executions.discard(execution_id)
                if executions:
                    return False
            held_elsewhere = run_id in self._held_elsewhere
            self._forget(run_id)
            return not held_elsewhere


_local_runs = _LocalRuns()

# A run in one of these states cannot be continued under its run id: the steers it never took in are dropped.
_ENDED_FOR_GOOD = (RunStatus.completed, RunStatus.cancelled)


def _execution_id_of(run_output: Any) -> str:
    """An id for this execution of a run: the same each time it is asked of the same run output."""
    execution_id = getattr(run_output, "_execution_id", None)
    if execution_id is None:
        execution_id = uuid4().hex
        setattr(run_output, "_execution_id", execution_id)
    return execution_id


def _as_execution(owner: Optional[RunOwner], run_output: Any) -> Tuple[Optional[RunOwner], Optional[str]]:
    """The owner with its execution id, and that id. ``run_output`` is the output of the execution registering."""
    if run_output is None:
        return owner, owner.execution_id if owner is not None else None
    execution_id = _execution_id_of(run_output)
    return (replace(owner, execution_id=execution_id) if owner is not None else None), execution_id


def _registers_for_another_run(run_id: str, run_output: Any) -> bool:
    """Whether the execution registers under the id of a run that is not its own.

    A step of a workflow does: it runs in the workflow's run context, and ends under its own run id.
    The id belongs to the workflow, which cleans it up. The step neither owns the run nor keeps it
    registered: it would never take that registration down again.
    """
    own_run_id = getattr(run_output, "run_id", None)
    return own_run_id is not None and own_run_id != run_id


# What a step says of the run it executes in: the run of a workflow, not of the step's agent or team
RUN_OF_A_WORKFLOW = "workflow"


def _as_run_of_a_workflow(owner: Optional[RunOwner]) -> Optional[RunOwner]:
    """Who the run a step executes in belongs to, as far as the step can say.

    Not to the step's agent or team: a steer sent to the run through either is refused, where it
    would be accepted and never read. The session and the user are the step's own.
    """
    if owner is None:
        return None
    return RunOwner(RUN_OF_A_WORKFLOW, None, owner.session_id, owner.user_id)


def _ended_for_good(run_output: Any) -> bool:
    return getattr(run_output, "status", None) in _ENDED_FOR_GOOD


def is_run_registered_here(run_id: str) -> bool:
    """Whether the run registered as executing in this process and has not been cleaned up."""
    return _local_runs.has(run_id)


async def ais_run_registered_here(run_id: str) -> bool:
    """Whether the run registered as executing in this process (async version)."""
    return is_run_registered_here(run_id)


def register_run(run_id: str, owner: Optional[RunOwner] = None, run_output: Any = None) -> None:
    """Register a new run for cancellation tracking. ``owner`` is kept for as long as the run executes.

    ``run_output`` is the output of the execution that registers: it tells this execution from
    another under the same run id. The first owner of a run id stays. A second execution that
    registers under the id while the first holds it does not take the registration down when it ends.
    """
    if _registers_for_another_run(run_id, run_output):
        _cancellation_manager.register_run(run_id)
        owner = _as_run_of_a_workflow(owner)
        if owner is not None:
            _cancellation_manager.set_run_owner(run_id, owner)
        return
    owner, execution_id = _as_execution(owner, run_output)
    _local_runs.add(run_id, execution_id)
    _cancellation_manager.register_run(run_id)
    if owner is not None:
        _cancellation_manager.set_run_owner(run_id, owner)
        _local_runs.note_holder(run_id, owner, _cancellation_manager.get_run_owner(run_id))


async def aregister_run(run_id: str, owner: Optional[RunOwner] = None, run_output: Any = None) -> None:
    """Register a new run for cancellation tracking (async version)."""
    if _registers_for_another_run(run_id, run_output):
        await _cancellation_manager.aregister_run(run_id)
        owner = _as_run_of_a_workflow(owner)
        if owner is not None:
            await _cancellation_manager.aset_run_owner(run_id, owner)
        return
    owner, execution_id = _as_execution(owner, run_output)
    _local_runs.add(run_id, execution_id)
    await _cancellation_manager.aregister_run(run_id)
    if owner is not None:
        await _cancellation_manager.aset_run_owner(run_id, owner)
        _local_runs.note_holder(run_id, owner, await _cancellation_manager.aget_run_owner(run_id))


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


def cleanup_run(run_id: str, run_output: Any = None) -> None:
    """Clean up cancellation tracking for a run that stopped executing.

    ``run_output`` is the output of the execution that stopped. When it ended for good (completed
    or cancelled), the steers still held for it are dropped: a paused or failed run keeps them for
    its continue.
    """
    if not _local_runs.end(run_id, getattr(run_output, "_execution_id", None)):
        return
    _cancellation_manager.cleanup_run(run_id)
    if _ended_for_good(run_output):
        drop_steers(run_id, run_output)


async def acleanup_run(run_id: str, run_output: Any = None) -> None:
    """Clean up cancellation tracking for a run that stopped executing (async version)."""
    if not _local_runs.end(run_id, getattr(run_output, "_execution_id", None)):
        return
    await _cancellation_manager.acleanup_run(run_id)
    if _ended_for_good(run_output):
        await adrop_steers(run_id, run_output)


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
