"""Keep a scheduled execution's database claim alive until it releases the row."""

import asyncio
from inspect import signature
from typing import Any, Optional

from agno.db.schemas.scheduler import Schedule
from agno.utils.log import log_warning

# Built-in adapters allow takeover after 300 seconds without a renewal.
_RENEW_INTERVAL = 60


class ScheduleLease:
    """One automatic execution, including any retry delays. Manual runs own no claim."""

    def __init__(self, db: Any, schedule: Schedule) -> None:
        self.db = db
        self.schedule = schedule
        # Keep the original timestamp on the schedule for deadlines and cadence edits.
        self.locked_at = schedule.locked_at
        self.lost = False
        self._stop = asyncio.Event()
        self._task: Optional[asyncio.Task[None]] = None
        if schedule.locked_by is not None and self.locked_at is not None:
            renew = getattr(db, "renew_schedule", None)
            if renew is not None:
                self._task = asyncio.create_task(self._heartbeat(renew, asyncio.current_task()))

    async def _heartbeat(self, renew: Any, owner: Optional[asyncio.Task[Any]]) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=_RENEW_INTERVAL)
                return
            except asyncio.TimeoutError:
                pass

            try:
                args = (self.schedule.id, self.schedule.locked_by, self.locked_at)
                if asyncio.iscoroutinefunction(renew):
                    stamp = await renew(*args)
                else:
                    stamp = renew(*args)
            except NotImplementedError:
                log_warning("Schedule adapter does not support claim renewal")
                return
            except Exception as exc:
                log_warning(f"Could not renew schedule {self.schedule.id}: {exc}")
                continue

            if stamp is None:
                self.lost = True
                log_warning(f"Lost claim for schedule {self.schedule.id}")
                if owner is not None and not self._stop.is_set():
                    owner.cancel("Schedule claim lost")
                return
            self.locked_at = stamp

    async def stop(self) -> bool:
        """Stop renewing and report whether this execution can still release its claim."""
        # Let a pending write finish so release matches the timestamp it committed.
        self._stop.set()
        if self._task is not None:
            await self._task
        return not self.lost

    async def release(self, next_run_at: Optional[int], **kwargs: Any) -> None:
        # Older adapters may accept only the schedule ID and next run time.
        release = self.db.release_schedule
        parameters = signature(release).parameters
        if self.schedule.locked_by is not None and "worker_id" in parameters:
            kwargs["worker_id"] = self.schedule.locked_by
        if self.locked_at is not None and "locked_at" in parameters:
            kwargs["locked_at"] = self.locked_at
        if self.schedule.locked_at is not None and "claimed_at" in parameters:
            kwargs["claimed_at"] = self.schedule.locked_at
        if asyncio.iscoroutinefunction(release):
            await release(self.schedule.id, next_run_at=next_run_at, **kwargs)
        else:
            release(self.schedule.id, next_run_at=next_run_at, **kwargs)
