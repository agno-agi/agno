import threading
import time
from typing import Dict, Iterable, List, Optional

from agno.run.steering_management.base import BaseRunSteeringManager, RunSteer


class InMemoryRunSteeringManager(BaseRunSteeringManager):
    """In-memory steering manager: reaches runs executing in this process only.

    Args:
        ttl_seconds: How long a steer waits for its run. Defaults to 3600 (1 hour).
            A steer nobody takes in or drops (its run never started, or stopped where it
            can be continued and never was) is dropped after this long. Set to None to
            disable expiration.
    """

    DEFAULT_TTL_SECONDS = 60 * 60  # 1 hour, matching RedisRunSteeringManager
    reaches_other_processes = False

    def __init__(self, ttl_seconds: Optional[float] = DEFAULT_TTL_SECONDS):
        self.ttl_seconds = ttl_seconds
        self._steers: Dict[str, Dict[str, RunSteer]] = {}
        # A dict keeps insertion order, so a run's steers are read in the order they were added.
        # No await happens under the lock, so the async methods share it.
        self._lock = threading.Lock()
        self._clock = time.time

    def _purge_expired(self) -> None:
        """Drop expired steers. Must be called with the lock held."""
        if self.ttl_seconds is None:
            return
        cutoff = self._clock() - self.ttl_seconds
        for run_id in list(self._steers):
            steers = self._steers[run_id]
            for steer_id in [steer_id for steer_id, steer in steers.items() if steer.created_at <= cutoff]:
                del steers[steer_id]
            if not steers:
                del self._steers[run_id]

    def add_steer(self, run_id: str, steer: RunSteer) -> None:
        """Hold a steer for a run. Raises when it cannot be held."""
        with self._lock:
            self._purge_expired()
            self._steers.setdefault(run_id, {})[steer.id] = steer

    async def aadd_steer(self, run_id: str, steer: RunSteer) -> None:
        """Hold a steer for a run (async version)."""
        self.add_steer(run_id, steer)

    def get_pending_steers(self, run_id: str) -> List[RunSteer]:
        """The steers a run has not acknowledged, oldest first."""
        with self._lock:
            # The common case, a run nobody steered, stays one dict lookup.
            if run_id not in self._steers:
                return []
            self._purge_expired()
            return list(self._steers.get(run_id, {}).values())

    async def aget_pending_steers(self, run_id: str) -> List[RunSteer]:
        """The steers a run has not acknowledged, oldest first (async version)."""
        return self.get_pending_steers(run_id)

    def ack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop the steers a run has stored."""
        with self._lock:
            steers = self._steers.get(run_id)
            if steers is None:
                return
            for steer_id in steer_ids:
                steers.pop(steer_id, None)
            if not steers:
                del self._steers[run_id]

    async def aack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop the steers a run has stored (async version)."""
        self.ack_steers(run_id, steer_ids)

    def drop_steers(self, run_id: str) -> int:
        """Drop every steer held for a run. Returns how many."""
        with self._lock:
            return len(self._steers.pop(run_id, {}))

    async def adrop_steers(self, run_id: str) -> int:
        """Drop every steer held for a run (async version). Returns how many."""
        return self.drop_steers(run_id)
