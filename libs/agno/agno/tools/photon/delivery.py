"""The contract between the event stream and the code that handles its events."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from enum import Enum
from typing import Protocol

from agno.tools.photon.events import PhotonEvent

__all__ = ["BatchHandler", "CursorStore", "Disposition", "EventHandler", "MemoryCursorStore"]


MAX_ATTEMPTS = 3
"""How many times a ``RETRY`` event is handled before it is skipped."""


def retry_delays(first_delay_seconds: float) -> list[float]:
    """The waits between ``MAX_ATTEMPTS`` attempts: the first delay, doubling each time."""
    return [first_delay_seconds * 2**attempt for attempt in range(MAX_ATTEMPTS - 1)]


class Disposition(Enum):
    """What happened to one event. The stream's cursor only moves past handled or skipped events."""

    HANDLED = "handled"
    """Done."""
    SKIPPED = "skipped"
    """Will never be handled, for example an event type the handler ignores."""
    RETRY = "retry"
    """Failed for now. The stream delivers it again a few times, then skips it."""


EventHandler = Callable[[PhotonEvent], Awaitable[Disposition | None]]
"""Handles one event. Returning ``None`` means ``HANDLED``; raising means ``RETRY``."""

BatchHandler = Callable[[list[PhotonEvent]], Awaitable[Mapping[str, Disposition] | None]]
"""Handles a batch and maps event ids to dispositions. Returning ``None`` means every event is
``HANDLED``; an id missing from the mapping, or an exception, means ``RETRY``."""


class CursorStore(Protocol):
    """Where the stream keeps the sequence of the last event it may skip on reconnect.

    Both methods are awaited on the event loop, so a store backed by a file or a database should
    do its I/O asynchronously or in a thread. ``save`` runs after every batch of finished events.
    """

    async def load(self) -> int: ...

    async def save(self, seq: int) -> None: ...


class MemoryCursorStore:
    """Keeps the cursor in memory: after a restart the stream starts again from new events."""

    def __init__(self, seq: int = 0) -> None:
        self.seq = seq

    async def load(self) -> int:
        return self.seq

    async def save(self, seq: int) -> None:
        self.seq = seq
