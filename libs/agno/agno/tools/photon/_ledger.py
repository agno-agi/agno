"""Own admitted deliveries and advance the checkpoint through finished work."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass

from agno.tools.photon.delivery import MAX_ATTEMPTS, BatchHandler, CursorStore, Disposition, retry_delays
from agno.tools.photon.events import PhotonEvent
from agno.utils.log import log_error, log_warning


@dataclass
class Delivery:
    event: PhotonEvent
    disposition: Disposition | None = None
    """None until a handler has answered for it."""

    @property
    def is_done(self) -> bool:
        return self.disposition in (Disposition.HANDLED, Disposition.SKIPPED)


class DeliveryLedger:
    """The admitted deliveries, in sequence order, and the checkpoint below the first unfinished one."""

    def __init__(self, store: CursorStore, checkpoint: int, capacity: int) -> None:
        self._store = store
        self._checkpoint = checkpoint
        self._saved = checkpoint
        self._saving = asyncio.Lock()
        self._capacity = capacity
        self._entries: dict[int, Delivery] = {}
        self._queued: deque[Delivery] = deque()
        self.available = asyncio.Event()

    @classmethod
    async def open(cls, store: CursorStore, capacity: int) -> "DeliveryLedger":
        return cls(store, await store.load(), capacity)

    @property
    def checkpoint(self) -> int:
        return self._checkpoint

    async def adopt(self, seq: int) -> None:
        """Take the subscription's starting sequence as the first checkpoint.

        Subscribing with cursor 0 starts at the current end of the stream. Saving where that was
        lets a reconnect before the first handled event resume there instead of at a new end.
        """
        if self._checkpoint == 0 and not self._entries and seq > 0:
            self._checkpoint = seq
            await self._persist()

    def offer(self, event: PhotonEvent) -> bool:
        """Accept a delivery or a replay of one already tracked. Return false at capacity."""
        seq = event.seq
        if seq is None or seq <= 0:
            raise ValueError("Photon delivery requires a positive sequence")
        if seq <= self._checkpoint or seq in self._entries:
            return True
        if self._entries and seq < next(reversed(self._entries)):
            raise RuntimeError("Photon deliveries arrived out of sequence")
        if len(self._entries) == self._capacity:
            return False
        item = self._entries[seq] = Delivery(event)
        self._queued.append(item)
        self.available.set()
        return True

    def take(self) -> Delivery | None:
        if not self._queued:
            return None
        item = self._queued.popleft()
        if not self._queued:
            self.available.clear()
        return item

    async def _commit(self) -> None:
        # Advance in memory without yielding, so spaces finishing at the same time cannot interleave.
        completed: list[int] = []
        for seq, item in self._entries.items():
            if not item.is_done:
                break
            completed.append(seq)
        if not completed:
            return
        self._checkpoint = completed[-1]
        for seq in completed:
            del self._entries[seq]
        await self._persist()

    async def _persist(self) -> None:
        """Save the checkpoint, one save at a time and never moving the stored cursor backwards."""
        async with self._saving:
            checkpoint = self._checkpoint
            if checkpoint > self._saved:
                await self._store.save(checkpoint)
                self._saved = checkpoint

    async def process(
        self, items: list[Delivery], handler: BatchHandler, stop: asyncio.Event, retry_delay_seconds: float
    ) -> None:
        """Hand a batch to the handler, retrying what it asks to retry, then skipping what still fails."""
        pending = items
        delays = retry_delays(retry_delay_seconds)
        for attempt in range(MAX_ATTEMPTS):
            try:
                results = await handler([item.event for item in pending])
            except Exception as error:
                log_warning(f"Photon delivery handler failed: {error}")
                results = {}
            for item in pending:
                item.disposition = (
                    Disposition.HANDLED if results is None else results.get(item.event.id, Disposition.RETRY)
                )
            await self._commit()
            pending = [item for item in pending if item.disposition is Disposition.RETRY]
            if not pending or stop.is_set():
                return
            if attempt < len(delays):
                try:
                    await asyncio.wait_for(stop.wait(), timeout=delays[attempt])
                    return
                except TimeoutError:
                    pass
        failed = [item.event.id for item in pending]
        log_error(f"Photon events {failed} still failed after {MAX_ATTEMPTS} attempts; skipping them")
        for item in pending:
            item.disposition = Disposition.SKIPPED
        await self._commit()


class SpaceDispatch:
    """Run each space's batches in order, with a shared limit on active handlers."""

    def __init__(
        self,
        workers: asyncio.TaskGroup,  # type: ignore[name-defined]  # Python 3.11 API
        ledger: DeliveryLedger,
        handler: BatchHandler,
        stop: asyncio.Event,
        retry_delay_seconds: float,
        limit: int,
    ) -> None:
        self._workers = workers
        self._ledger = ledger
        self._handler = handler
        self._stop = stop
        self._retry_delay_seconds = retry_delay_seconds
        self._active = asyncio.Semaphore(limit)
        self._pending: dict[str | None, deque[list[Delivery]]] = {}

    def submit(self, batch: list[Delivery]) -> None:
        spaces: dict[str | None, list[Delivery]] = {}
        for item in batch:
            message = item.event.message
            key = message.space_id if message is not None else None
            spaces.setdefault(key, []).append(item)

        for key, items in spaces.items():
            pending = self._pending.get(key)
            if pending is None:
                self._pending[key] = deque([items])
                self._workers.create_task(self._run_space(key))
            else:
                pending.append(items)

    async def _run_space(self, key: str | None) -> None:
        pending = self._pending[key]
        try:
            while pending:
                async with self._active:
                    if self._stop.is_set():
                        break
                    await self._ledger.process(pending.popleft(), self._handler, self._stop, self._retry_delay_seconds)
        finally:
            del self._pending[key]
