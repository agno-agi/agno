"""Receive and checkpoint events from Photon's Socket.IO event stream."""

from __future__ import annotations

import asyncio
import random

# ExceptionGroup and asyncio.TaskGroup are Python 3.11 APIs; this package imports only on 3.11 or newer.
from builtins import ExceptionGroup  # type: ignore[attr-defined]
from collections.abc import Callable, Mapping
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum, auto
from math import isfinite
from typing import Any, Literal

try:
    import aiohttp
    import socketio
except ImportError:
    raise ImportError("`python-socketio` not installed. Please install using `pip install 'agno[photon]'`")

from agno.tools.photon._ledger import Delivery, DeliveryLedger, SpaceDispatch
from agno.tools.photon.client import PhotonClient
from agno.tools.photon.delivery import BatchHandler, CursorStore, Disposition, EventHandler, MemoryCursorStore
from agno.tools.photon.events import PhotonApiVersionMismatch, PhotonEvent, read_event
from agno.utils.log import log_info, log_warning

__all__ = ["PhotonApiVersionRejected", "PhotonEventStream"]

# iMessage can deliver a link several seconds after the text it was sent with.
DEFAULT_BATCH_WINDOW_SECONDS = 5.0
DEFAULT_BATCH_MAX_WAIT_SECONDS = 10.0
DEFAULT_MAX_CONCURRENT_SPACES = 8
_MAX_SAFE_INTEGER = 2**53 - 1
_MAX_RETRY_AFTER_SECONDS = 300.0

ApiVersionRejection = Literal["invalid", "retired"]
_VERSION_REJECTIONS: dict[str, ApiVersionRejection] = {
    "api_version_invalid": "invalid",
    "api_version_retired": "retired",
}


class PhotonApiVersionRejected(RuntimeError):
    """The event stream refused the client's API date: Photon does not know it, or it has retired.

    ``supported_versions`` lists the dates Photon supports, or is ``None`` when they could not be read.
    """

    def __init__(self, requested: str, reason: ApiVersionRejection, supported_versions: tuple[str, ...] | None) -> None:
        refusal = "has retired" if reason == "retired" else "is not a date Photon supports"
        if supported_versions:
            advice = (
                f"Supported dates: {', '.join(supported_versions)}. Set PhotonClient(api_version=...) or "
                "PHOTON_API_VERSION to one of them."
            )
        else:
            advice = "The supported dates could not be read from Photon; check Photon's API versioning docs."
        super().__init__(f"Photon event stream refused API date {requested}: it {refusal}. {advice}")
        self.requested = requested
        self.reason: ApiVersionRejection = reason
        self.supported_versions = supported_versions


class _Phase(Enum):
    IDLE = auto()
    CONNECTING = auto()
    SUBSCRIBING = auto()
    RECEIVING = auto()
    BACKOFF = auto()
    DRAINING = auto()
    STOPPED = auto()


@dataclass(frozen=True)
class _Failed:
    error: Exception


@dataclass
class _Listener:
    stopped: asyncio.Event = field(default_factory=asyncio.Event)


_active_listener: ContextVar[_Listener | None] = ContextVar("photon_listener", default=None)


def _retryable(error: Any) -> bool:
    """Whether a typed stream error says reconnecting can succeed. Unknown codes follow this flag too."""
    return isinstance(error, Mapping) and error.get("retryable") is True


def _version_rejection(error: Any) -> ApiVersionRejection | None:
    """Why the server refused the subscription's API date, if that is what a typed error says."""
    if not isinstance(error, Mapping) or error.get("code") != "protocol_violation" or _retryable(error):
        return None
    return _VERSION_REJECTIONS.get(str(error.get("reason")))


def _retry_after_seconds(error: Mapping[str, Any]) -> float | None:
    value = error.get("retryAfterMs")
    if isinstance(value, bool) or not isinstance(value, int | float) or not isfinite(value) or value < 0:
        return None
    return min(value / 1000, _MAX_RETRY_AFTER_SECONDS)


class PhotonEventStream:
    """Receive a project's events in order over Socket.IO.

    The stream owns reconnection and resumes from the cursor store. One listener may run at a
    time. Closing waits for work already being handled.
    """

    def __init__(
        self,
        client: PhotonClient | None = None,
        *,
        cursor_store: CursorStore | None = None,
        max_pending_deliveries: int = 128,
        reconnect_delay_seconds: float = 2.0,
        max_concurrent_spaces: int = DEFAULT_MAX_CONCURRENT_SPACES,
    ) -> None:
        """Create a stream.

        Args:
            client: The project connection. Defaults to one built from the environment.
            cursor_store: Where the cursor is kept. Defaults to memory; pass a persistent store to
                resume after a restart.
            max_pending_deliveries: Deliveries held before the stream stops reading and finishes them.
            reconnect_delay_seconds: Wait before reconnecting, randomized by up to half either way so
                clients dropped together do not return together; a ``retryAfterMs`` from the server
                replaces it. Also the first retry delay for a failed handler (doubling on each retry).
            max_concurrent_spaces: Spaces handled at once by ``listen_batches``. Each space stays in order.
        """
        if max_pending_deliveries < 1:
            raise ValueError("max_pending_deliveries must be positive")
        if not isfinite(reconnect_delay_seconds) or reconnect_delay_seconds < 0:
            raise ValueError("reconnect_delay_seconds must be finite and non-negative")
        if max_concurrent_spaces < 1:
            raise ValueError("max_concurrent_spaces must be positive")
        self.client = client or PhotonClient()
        self.cursor_store: CursorStore = cursor_store or MemoryCursorStore()
        self._max_pending = max_pending_deliveries
        self._reconnect_delay = reconnect_delay_seconds
        self._max_concurrent_spaces = max_concurrent_spaces
        self._state: _Phase | _Failed = _Phase.IDLE
        self._stop = asyncio.Event()
        self._listener: _Listener | None = None
        self._retry_after: float | None = None

    @property
    def failure(self) -> Exception | None:
        """The error that stopped the current listener, if it failed."""
        state = self._state
        return state.error if isinstance(state, _Failed) else None

    async def listen(self, handler: EventHandler, *, on_subscribed: Callable[[], None] | None = None) -> None:
        """Connect and hand over one event at a time, in order, until closed or a fatal error.

        ``on_subscribed`` is called after every successful subscription, including reconnects.
        """

        async def each(batch: list[PhotonEvent]) -> Mapping[str, Disposition]:
            results: dict[str, Disposition] = {}
            for event in batch:
                try:
                    results[event.id] = await handler(event) or Disposition.HANDLED
                except Exception as error:
                    log_warning(f"Photon event {event.id} handler failed: {error}")
                    results[event.id] = Disposition.RETRY
            return results

        await self._listen(each, 0, 0, on_subscribed, parallel=False)

    async def listen_batches(
        self,
        handler: BatchHandler,
        *,
        window_seconds: float = DEFAULT_BATCH_WINDOW_SECONDS,
        max_wait_seconds: float = DEFAULT_BATCH_MAX_WAIT_SECONDS,
        on_subscribed: Callable[[], None] | None = None,
    ) -> None:
        """Group bursts, then process each space in order alongside other spaces.

        After an inbound message, the stream waits ``window_seconds`` of quiet (at most
        ``max_wait_seconds`` in all) for more of the same burst, such as a caption and its photo,
        and hands them over as one batch. ``on_subscribed`` is called after every successful
        subscription, including reconnects.
        """
        await self._listen(handler, window_seconds, max_wait_seconds, on_subscribed, parallel=True)

    async def _listen(
        self,
        handler: BatchHandler,
        window: float,
        max_wait: float,
        on_subscribed: Callable[[], None] | None,
        *,
        parallel: bool,
    ) -> None:
        if self._listener is not None:
            raise RuntimeError("PhotonEventStream already has an active listener")
        if not isfinite(window) or not isfinite(max_wait) or min(window, max_wait) < 0:
            raise ValueError("Photon batch durations must be finite and non-negative")
        if self._state is _Phase.IDLE and self._stop.is_set():
            self._state = _Phase.STOPPED
            return

        self._stop.clear()
        listener = self._listener = _Listener()
        token = _active_listener.set(listener)
        subscribed = False
        try:
            ledger = await DeliveryLedger.open(self.cursor_store, self._max_pending)
            while not self._stop.is_set():
                subscribed = await self._connection(
                    ledger, handler, subscribed, window, max_wait, on_subscribed, parallel
                )
                if self._stop.is_set():
                    break
                self._state = _Phase.BACKOFF
                delay = self._retry_after
                if delay is None:
                    delay = self._reconnect_delay * random.uniform(0.5, 1.5)
                self._retry_after = None
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=delay)
            failure = self.failure
            if failure is not None:
                raise failure
        except Exception as error:
            self._state = _Failed(error)
            raise
        finally:
            if not isinstance(self._state, _Failed):
                self._state = _Phase.STOPPED
            self._listener = None
            _active_listener.reset(token)
            listener.stopped.set()

    async def close(self) -> None:
        """Stop accepting deliveries and wait for the running handler."""
        listener = self._listener
        if listener is not None and not isinstance(self._state, _Failed):
            self._state = _Phase.DRAINING
        self._stop.set()
        if listener is not None and _active_listener.get() is not listener:
            await listener.stopped.wait()

    def _fail(self, error: Exception) -> None:
        self._state = _Failed(error)
        self._stop.set()

    async def _connection(
        self,
        ledger: DeliveryLedger,
        handler: BatchHandler,
        previously_subscribed: bool,
        window: float,
        max_wait: float,
        on_subscribed: Callable[[], None] | None,
        parallel: bool,
    ) -> bool:
        api = self.client._api
        self._state = _Phase.CONNECTING
        restart = asyncio.Event()
        http_session = aiohttp.ClientSession()
        try:
            # The host application owns Ctrl+C. Socket.IO's own handler would cancel every task
            # in the loop, including the web server's shutdown, instead of letting close() run.
            sio = socketio.AsyncClient(reconnection=False, http_session=http_session, handle_sigint=False)

            async def delivery(event: dict[str, Any], meta: dict[str, Any]) -> None:
                if self._stop.is_set() or restart.is_set():
                    return
                try:
                    seq = meta["seq"]
                    if type(seq) is not int or seq > _MAX_SAFE_INTEGER:
                        raise ValueError("invalid sequence")
                    accepted = ledger.offer(read_event(event, self.client.api_version, seq=seq))
                except PhotonApiVersionMismatch as error:
                    # The server sends only the subscribed date, so another date breaks its contract.
                    self._fail(error)
                    return
                except (AttributeError, KeyError, TypeError, ValueError):
                    self._fail(RuntimeError("Malformed Photon event stream delivery"))
                    return
                except RuntimeError as error:
                    self._fail(error)
                    return
                if not accepted:
                    log_warning("Photon delivery capacity reached; processing accepted work before reconnecting")
                    restart.set()

            async def delivery_error(error: dict[str, Any]) -> None:
                if _version_rejection(error) is not None:
                    return  # The subscribe acknowledgement carries the same error and ends the stream.
                message = f"Photon event stream error: {error.get('code')}: {error.get('message')}"
                if error.get("fatal") and not error.get("retryable"):
                    self._fail(RuntimeError(message))
                    return
                if error.get("fatal"):
                    # The server closes the connection next; wait as long as it asks before returning.
                    self._retry_after = _retry_after_seconds(error)
                log_warning(message)

            async def disconnect(*reason: Any) -> None:
                if not self._stop.is_set():
                    restart.set()

            sio.on("delivery", delivery)
            sio.on("delivery_error", delivery_error)
            sio.on("disconnect", disconnect)

            try:
                try:
                    await sio.connect(
                        api.base_url or "https://api.photon.codes",
                        socketio_path=f"/v1/projects/{api.project_id}/events/ws",
                        transports=["websocket"],
                        headers=api.auth_headers,
                    )
                except socketio.exceptions.ConnectionError as error:
                    message = (
                        f"Could not connect to the Photon event stream for project {api.project_id}: {error}. "
                        "Check that the credential is valid and has project:read access to this project."
                    )
                    if not previously_subscribed:
                        raise ConnectionError(message) from error
                    log_warning(message)
                    return previously_subscribed

                if self._stop.is_set():
                    return previously_subscribed
                self._state = _Phase.SUBSCRIBING
                cursor = ledger.checkpoint
                try:
                    result = await sio.call(
                        "subscribe", {"startSeq": cursor, "apiVersion": self.client.api_version}, timeout=10
                    )
                except Exception as error:
                    if not previously_subscribed:
                        raise ConnectionError("Photon's initial event stream subscription failed.") from error
                    log_warning(f"Photon subscribe failed; restarting the stream: {error}")
                    return previously_subscribed
                if not (result or {}).get("ok"):
                    rejection = (result or {}).get("error")
                    reason = _version_rejection(rejection)
                    if reason is not None:
                        supported = await api.fetch_supported_versions()
                        raise PhotonApiVersionRejected(self.client.api_version, reason, supported)
                    if not _retryable(rejection):
                        raise RuntimeError(f"Photon subscribe rejected: {rejection}")
                    assert isinstance(rejection, Mapping)
                    self._retry_after = _retry_after_seconds(rejection)
                    log_warning(f"Photon subscribe failed; retrying: {rejection}")
                    return previously_subscribed
                if self._stop.is_set():
                    return previously_subscribed
                start_seq = result.get("startSeq")
                if type(start_seq) is int and 0 < start_seq <= _MAX_SAFE_INTEGER:
                    await ledger.adopt(start_seq)
                self._state = _Phase.RECEIVING
                log_info(
                    f"Photon event stream subscribed from seq {ledger.checkpoint} "
                    f"(connection {result.get('connectionId')})"
                )
                if on_subscribed is not None:
                    on_subscribed()

                async def next_delivery(timeout: float | None) -> Delivery | None:
                    if self._stop.is_set():
                        return None
                    item = ledger.take()
                    if item is not None or restart.is_set():
                        return item
                    tasks = [
                        asyncio.create_task(ledger.available.wait()),
                        asyncio.create_task(self._stop.wait()),
                        asyncio.create_task(restart.wait()),
                    ]
                    try:
                        await asyncio.wait(tasks, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
                        return None if self._stop.is_set() else ledger.take()
                    finally:
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)

                loop = asyncio.get_running_loop()
                try:
                    async with asyncio.TaskGroup() as workers:  # type: ignore[attr-defined]
                        dispatch = (
                            SpaceDispatch(
                                workers, ledger, handler, self._stop, self._reconnect_delay, self._max_concurrent_spaces
                            )
                            if parallel
                            else None
                        )
                        while not self._stop.is_set():
                            item = await next_delivery(None)
                            if item is None or self._stop.is_set():
                                break
                            batch = [item]
                            if window > 0 and item.event.type == "message.received":
                                deadline = loop.time() + max_wait
                                quiet_until = loop.time() + window
                                while loop.time() < min(quiet_until, deadline):
                                    following = await next_delivery(min(quiet_until, deadline) - loop.time())
                                    if following is None:
                                        break
                                    batch.append(following)
                                    if following.event.type == "message.received":
                                        quiet_until = loop.time() + window
                            if dispatch is None:
                                await ledger.process(batch, handler, self._stop, self._reconnect_delay)
                            else:
                                dispatch.submit(batch)
                except ExceptionGroup as errors:
                    if len(errors.exceptions) == 1:
                        raise errors.exceptions[0] from errors
                    raise
                if restart.is_set() and not self._stop.is_set() and ledger.checkpoint == 0:
                    log_warning(
                        "Photon reconnecting before the first checkpoint. Missed deliveries cannot be replayed."
                    )
                return True
            finally:
                await sio.disconnect()
        finally:
            await http_session.close()
