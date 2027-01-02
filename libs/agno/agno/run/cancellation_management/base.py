from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Optional, Set


@dataclass(frozen=True)
class RunOwner:
    """Who a run belongs to while it executes: its agent or team, its session and its user.

    ``execution_id`` tells one execution of the run from another under the same run id.
    """

    component_type: str
    component_id: Optional[str] = None
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    execution_id: Optional[str] = None


class BaseRunCancellationManager(ABC):
    """Manages cancellation state for agent runs.

    This class can be extended to implement custom cancellation logic.
    Use set_cancellation_manager() to replace the global instance with your own.
    """

    # Whether this manager is shared with other processes: it then lists the runs of all of them,
    # and a run it does not list executes nowhere. Set it to False on a manager of one process.
    reaches_other_processes: bool = True

    @abstractmethod
    def register_run(self, run_id: str) -> None:
        """Register a new run as not cancelled."""
        pass

    @abstractmethod
    async def aregister_run(self, run_id: str) -> None:
        """Register a new run as not cancelled (async version)."""
        pass

    @abstractmethod
    def cancel_run(self, run_id: str) -> bool:
        """Cancel a run by marking it as cancelled.

        Always stores cancellation intent, even for runs not yet registered
        (cancel-before-start support for background runs).

        Returns:
            bool: True if run was previously registered, False if storing
            cancellation intent for an unregistered run.
        """
        pass

    @abstractmethod
    async def acancel_run(self, run_id: str) -> bool:
        """Cancel a run by marking it as cancelled (async version).

        Always stores cancellation intent, even for runs not yet registered
        (cancel-before-start support for background runs).

        Returns:
            bool: True if run was previously registered, False if storing
            cancellation intent for an unregistered run.
        """
        pass

    @abstractmethod
    def is_cancelled(self, run_id: str) -> bool:
        """Check if a run is cancelled."""
        pass

    @abstractmethod
    async def ais_cancelled(self, run_id: str) -> bool:
        """Check if a run is cancelled (async version)."""
        pass

    @abstractmethod
    def cleanup_run(self, run_id: str) -> None:
        """Remove a run from tracking (called when run completes)."""
        pass

    @abstractmethod
    async def acleanup_run(self, run_id: str) -> None:
        """Remove a run from tracking (called when run completes) (async version)."""
        pass

    @abstractmethod
    def raise_if_cancelled(self, run_id: str) -> None:
        """Check if a run should be cancelled and raise exception if so."""
        pass

    @abstractmethod
    async def araise_if_cancelled(self, run_id: str) -> None:
        """Check if a run should be cancelled and raise exception if so (async version)."""
        pass

    @abstractmethod
    def get_active_runs(self) -> Dict[str, bool]:
        """Get all currently tracked runs and their cancellation status."""
        pass

    @abstractmethod
    async def aget_active_runs(self) -> Dict[str, bool]:
        """Get all currently tracked runs and their cancellation status (async version)."""
        pass

    def is_executing(self, run_id: str) -> bool:
        """Whether the run is registered and nobody asked to cancel it: it executes where this manager reaches.

        A run registers itself when it starts or is continued and is removed when it ends, so this
        is true for a run in flight whatever its stored row still says. The default lists every
        run; override it when the manager can answer for one.
        """
        return self.get_active_runs().get(run_id) is False

    async def ais_executing(self, run_id: str) -> bool:
        """Whether the run is registered and nobody asked to cancel it (async version)."""
        return (await self.aget_active_runs()).get(run_id) is False

    # Who an executing run belongs to. Default no-ops so existing custom managers stay
    # instantiable; a run whose owner is not kept is known by its stored row only.
    def set_run_owner(self, run_id: str, owner: RunOwner) -> None:
        """Keep who a registered run belongs to, until the run is cleaned up.

        The first owner stays: a second run registering under the same id must not take the run over.
        """
        pass

    async def aset_run_owner(self, run_id: str, owner: RunOwner) -> None:
        """Keep who a registered run belongs to (async version)."""
        pass

    def get_run_owner(self, run_id: str) -> Optional[RunOwner]:
        """Who a registered run belongs to, or None when it is not known."""
        return None

    async def aget_run_owner(self, run_id: str) -> Optional[RunOwner]:
        """Who a registered run belongs to (async version)."""
        return None

    # Member-run tracking (team cancel-cascade). Default no-ops so existing custom
    # managers stay instantiable; override these to support team cancel-cascade.
    def register_member_run(self, team_run_id: str, member_run_id: str) -> None:
        """Record that a member run belongs to a team run for cancel-cascade."""
        pass

    async def aregister_member_run(self, team_run_id: str, member_run_id: str) -> None:
        """Record that a member run belongs to a team run for cancel-cascade (async version)."""
        pass

    def get_member_run_ids(self, team_run_id: str) -> Set[str]:
        """Return the in-flight member run_ids of a team run."""
        return set()

    async def aget_member_run_ids(self, team_run_id: str) -> Set[str]:
        """Return the in-flight member run_ids of a team run (async version)."""
        return set()

    def cleanup_member_runs(self, team_run_id: str) -> None:
        """Drop a team run's member mapping when the team run finishes."""
        pass

    async def acleanup_member_runs(self, team_run_id: str) -> None:
        """Drop a team run's member mapping when the team run finishes (async version)."""
        pass
