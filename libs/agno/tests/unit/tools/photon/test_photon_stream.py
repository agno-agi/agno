"""PhotonEventStream against a local Socket.IO server that speaks Photon's event stream protocol.

Deliveries that must be queued together are sent in the server's burst, before the subscription is
acknowledged, so tests wait on events rather than on time.
"""

import asyncio
import logging
import math
from collections.abc import AsyncIterator, Callable, Coroutine, Mapping
from contextlib import asynccontextmanager
from typing import Any

import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")

from agno.tools.photon import (
    Disposition,
    MemoryCursorStore,
    PhotonApiVersionMismatch,
    PhotonApiVersionRejected,
    PhotonEvent,
    PhotonEventStream,
)
from tests.unit.tools.photon.http_mock import MockRouter
from tests.unit.tools.photon.support import (
    API_VERSION,
    PROJECT,
    SPACE,
    ClientFactory,
    LoopbackStream,
    WatchedCursor,
    api_url,
    event_json,
    problem,
)

StreamFactory = Callable[..., PhotonEventStream]
TIMEOUT = 5.0


def delivery(seq: int, type: str = "message.received", space_id: str = SPACE) -> dict[str, Any]:
    return event_json(event_id=f"evt_{seq}", type=type, space_id=space_id)


def burst(*seqs: int) -> list[tuple[Any, Any]]:
    return [(delivery(seq), {"seq": seq}) for seq in seqs]


@pytest.fixture
async def server() -> AsyncIterator[LoopbackStream]:
    async with LoopbackStream() as loopback:
        yield loopback


@pytest.fixture
def make_stream(make_client: ClientFactory, server: LoopbackStream) -> StreamFactory:
    def make(auth: Any = None, api_version: str = API_VERSION, **options: Any) -> PhotonEventStream:
        client = make_client(base_url=server.base_url, api_version=api_version, **({"auth": auth} if auth else {}))
        return PhotonEventStream(client, **{"reconnect_delay_seconds": 0, **options})

    return make


@asynccontextmanager
async def running(stream: PhotonEventStream, listening: Coroutine[Any, Any, None]) -> AsyncIterator[asyncio.Task[None]]:
    """Listen in the background; on exit close the stream and surface any error the listener raised."""
    task = asyncio.create_task(listening)
    try:
        yield task
    finally:
        await stream.close()
        await asyncio.wait_for(task, TIMEOUT)


async def ignore(event: PhotonEvent) -> None:
    return None


async def test_subscription_carries_the_credential_cursor_and_the_client_api_date(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    async def token() -> str:
        return "token-from-provider"

    stream = make_stream(auth=token, api_version="2027-03-15", cursor_store=MemoryCursorStore(4))
    async with running(stream, stream.listen(ignore)):
        _, payload = await server.subscribed()

    assert payload == {"startSeq": 4, "apiVersion": "2027-03-15"}
    assert server.authorizations == ["Bearer token-from-provider"]


async def test_one_listener_at_a_time(make_stream: StreamFactory, server: LoopbackStream) -> None:
    stream = make_stream()
    async with running(stream, stream.listen(ignore)):
        await server.subscribed()
        with pytest.raises(RuntimeError, match="active listener"):
            await stream.listen(ignore)


@pytest.mark.parametrize("failure", ["raises", "returns RETRY"])
async def test_failing_event_is_retried_then_skipped_and_replays_are_ignored(
    make_stream: StreamFactory, server: LoopbackStream, caplog: pytest.LogCaptureFixture, failure: str
) -> None:
    handled: list[int | None] = []

    async def handler(event: PhotonEvent) -> Disposition | None:
        handled.append(event.seq)
        if event.seq != 5:
            return None
        if failure == "raises":
            raise RuntimeError("agent failed")
        return Disposition.RETRY

    cursor = WatchedCursor(4)
    stream = make_stream(cursor_store=cursor)
    async with running(stream, stream.listen(handler)):
        sid, _ = await server.subscribed()
        for seq in (3, 5, 6, 6, 7):
            await server.deliver(sid, delivery(seq), seq)
        await cursor.reaches(7)

    assert handled == [5, 5, 5, 6, 7]
    [skipped] = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert "evt_5" in skipped.getMessage()


async def test_checkpoint_stays_before_an_unfinished_event_of_a_batch(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    cursor = WatchedCursor(3)
    batches: list[tuple[list[int | None], int]] = []

    async def handler(batch: list[PhotonEvent]) -> Mapping[str, Disposition] | None:
        batches.append(([event.seq for event in batch], cursor.seq))
        return {"evt_11": Disposition.HANDLED} if len(batches) == 1 else None

    server.burst = burst(5, 11)
    stream = make_stream(cursor_store=cursor)
    async with running(stream, stream.listen_batches(handler, window_seconds=0.01, max_wait_seconds=TIMEOUT)):
        await cursor.reaches(11)

    assert batches == [([5, 11], 3), ([5], 3)]


async def test_spaces_run_side_by_side_each_in_order_and_the_checkpoint_follows_sequence(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    cursor = WatchedCursor(9)
    starts: list[int | None] = []
    a_started, b_second_started, release_a = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def handler(batch: list[PhotonEvent]) -> None:
        [event] = batch
        starts.append(event.seq)
        if event.seq == 10:
            a_started.set()
            await release_a.wait()
        elif event.seq == 13:
            b_second_started.set()

    stream = make_stream(cursor_store=cursor, max_concurrent_spaces=2)
    async with running(stream, stream.listen_batches(handler, window_seconds=0)):
        sid, _ = await server.subscribed()
        await server.deliver(sid, delivery(10, space_id="pho_spc_a"), 10)
        await asyncio.wait_for(a_started.wait(), TIMEOUT)
        for seq, space in ((11, "pho_spc_a"), (12, "pho_spc_b"), (13, "pho_spc_b")):
            await server.deliver(sid, delivery(seq, space_id=space), seq)
        await asyncio.wait_for(b_second_started.wait(), TIMEOUT)
        assert starts == [10, 12, 13] and cursor.seq == 9
        release_a.set()
        await cursor.reaches(13)

    assert starts == [10, 12, 13, 11]


async def test_close_waits_for_running_spaces_and_starts_no_waiting_work(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    cursor = WatchedCursor()
    started: asyncio.Queue[int | None] = asyncio.Queue()
    release = asyncio.Event()

    async def handler(batch: list[PhotonEvent]) -> None:
        started.put_nowait(batch[0].seq)
        await release.wait()

    stream = make_stream(cursor_store=cursor, max_concurrent_spaces=2)
    async with running(stream, stream.listen_batches(handler, window_seconds=0)):
        sid, _ = await server.subscribed()
        for seq, space in ((1, "pho_spc_a"), (2, "pho_spc_b"), (3, "pho_spc_c")):
            await server.deliver(sid, delivery(seq, space_id=space), seq)
        assert {await asyncio.wait_for(started.get(), TIMEOUT) for _ in range(2)} == {1, 2}
        closing = asyncio.create_task(stream.close())
        await asyncio.sleep(0)
        assert not closing.done()
        release.set()
        await asyncio.wait_for(closing, TIMEOUT)

    assert started.empty() and cursor.seq == 2


async def test_deliveries_over_capacity_are_received_again_from_the_checkpoint(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    cursor = WatchedCursor()
    handled: list[int | None] = []

    async def handler(event: PhotonEvent) -> None:
        handled.append(event.seq)

    server.burst = burst(1, 2)
    stream = make_stream(cursor_store=cursor, max_pending_deliveries=1)
    async with running(stream, stream.listen(handler)):
        first, _ = await server.subscribed()
        second, payload = await server.subscribed()
        assert second != first and payload["startSeq"] == 1
        await server.deliver(second, delivery(2), 2)
        await cursor.reaches(2)

    assert handled == [1, 2]


async def test_lost_connection_resubscribes_from_the_checkpoint(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    cursor = WatchedCursor()
    acknowledged: asyncio.Queue[None] = asyncio.Queue()
    stream = make_stream(cursor_store=cursor)
    async with running(stream, stream.listen(ignore, on_subscribed=lambda: acknowledged.put_nowait(None))):
        first, _ = await server.subscribed()
        await asyncio.wait_for(acknowledged.get(), TIMEOUT)
        await server.deliver(first, delivery(1), 1)
        await cursor.reaches(1)
        await server.sio.disconnect(first)
        second, payload = await server.subscribed()
        await asyncio.wait_for(acknowledged.get(), TIMEOUT)

    assert second != first
    assert payload == {"startSeq": 1, "apiVersion": API_VERSION}


@pytest.mark.parametrize(
    "stored,start_seq,checkpoint",
    [(0, 42, 42), (7, 42, 7), (0, None, 0), (0, "42", 0), (0, 2**53, 0)],
    ids=["adopted-at-zero", "positive-kept", "absent", "not-an-integer", "beyond-safe-integers"],
)
async def test_acknowledged_start_becomes_the_first_checkpoint(
    make_stream: StreamFactory, server: LoopbackStream, stored: int, start_seq: Any, checkpoint: int
) -> None:
    cursor = MemoryCursorStore(stored)
    server.ack = {"ok": True, **({"startSeq": start_seq} if start_seq is not None else {})}
    at_subscription: asyncio.Future[int] = asyncio.get_running_loop().create_future()
    stream = make_stream(cursor_store=cursor)

    async with running(stream, stream.listen(ignore, on_subscribed=lambda: at_subscription.set_result(cursor.seq))):
        assert await asyncio.wait_for(at_subscription, TIMEOUT) == checkpoint


async def test_a_burst_of_messages_is_handed_over_as_one_batch(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    batches: asyncio.Queue[list[int | None]] = asyncio.Queue()

    async def handler(batch: list[PhotonEvent]) -> None:
        batches.put_nowait([event.seq for event in batch])

    server.burst = burst(1, 2, 3)
    stream = make_stream()
    async with running(stream, stream.listen_batches(handler, window_seconds=0.05, max_wait_seconds=TIMEOUT)):
        sid, _ = await server.subscribed()
        assert await asyncio.wait_for(batches.get(), TIMEOUT) == [1, 2, 3]
        await server.deliver(sid, delivery(4), 4)
        assert await asyncio.wait_for(batches.get(), TIMEOUT) == [4]


@pytest.mark.parametrize(
    "type,window,max_wait",
    [("message.delivered", 60.0, 60.0), ("message.received", 60.0, 0.05)],
    ids=["status-event-is-not-held", "max-wait-ends-the-window"],
)
async def test_batch_window_never_holds_status_events_or_outlasts_max_wait(
    make_stream: StreamFactory, server: LoopbackStream, type: str, window: float, max_wait: float
) -> None:
    batches: asyncio.Queue[list[int | None]] = asyncio.Queue()

    async def handler(batch: list[PhotonEvent]) -> None:
        batches.put_nowait([event.seq for event in batch])

    stream = make_stream()
    async with running(stream, stream.listen_batches(handler, window_seconds=window, max_wait_seconds=max_wait)):
        sid, _ = await server.subscribed()
        await server.deliver(sid, delivery(1, type=type), 1)
        assert await asyncio.wait_for(batches.get(), TIMEOUT) == [1]


@pytest.mark.parametrize(
    "deliveries,error",
    [
        (burst(6, 5), "out of sequence"),
        ([(delivery(1), {"seq": "1"})], "Malformed"),
        ([(delivery(1), {"seq": 2**53})], "Malformed"),
        ([(delivery(1), {})], "Malformed"),
        ([({"type": "message.received", "data": {"projectId": PROJECT}}, {"seq": 1})], "Malformed"),
    ],
    ids=["out-of-order", "sequence-not-an-integer", "sequence-beyond-safe-integers", "no-sequence", "no-event-id"],
)
async def test_deliveries_that_break_the_protocol_stop_the_stream(
    make_stream: StreamFactory, server: LoopbackStream, deliveries: list[tuple[Any, Any]], error: str
) -> None:
    handled: list[PhotonEvent] = []

    async def handler(event: PhotonEvent) -> None:
        handled.append(event)

    server.burst = deliveries
    stream = make_stream()

    with pytest.raises(RuntimeError, match=error) as raised:
        await asyncio.wait_for(stream.listen(handler), TIMEOUT)

    assert stream.failure is raised.value
    assert handled == []


async def test_an_event_on_another_api_date_ends_the_stream(make_stream: StreamFactory, server: LoopbackStream) -> None:
    # Photon sends a subscription only its own date, so another date is a broken contract, not an event to skip.
    handled: list[PhotonEvent] = []

    async def handler(event: PhotonEvent) -> None:
        handled.append(event)

    server.burst = [({**delivery(1), "apiVersion": "2027-01-15"}, {"seq": 1})]
    stream = make_stream()

    with pytest.raises(PhotonApiVersionMismatch) as raised:
        await asyncio.wait_for(stream.listen(handler), TIMEOUT)

    assert (raised.value.expected, raised.value.actual) == (API_VERSION, "2027-01-15")
    assert stream.failure is raised.value
    assert handled == []


@pytest.mark.parametrize(
    "reason,probe,rejection,supported",
    [
        (
            "api_version_retired",
            problem(410, code="RETIRED_API_VERSION", title="Retired", supportedVersions=["2027-01-15", "2027-06-01"]),
            "retired",
            ("2027-01-15", "2027-06-01"),
        ),
        ("api_version_invalid", problem(500, code="INTERNAL"), "invalid", None),
    ],
    ids=["retired-and-the-probe-lists-dates", "invalid-and-the-probe-fails"],
)
async def test_a_refused_api_date_ends_the_stream_with_the_supported_dates(
    make_stream: StreamFactory,
    server: LoopbackStream,
    photon: MockRouter,
    reason: str,
    probe: Any,
    rejection: str,
    supported: tuple[str, ...] | None,
) -> None:
    frame = {"code": "protocol_violation", "message": "refused", "fatal": True, "retryable": False, "reason": reason}
    server.ack_errors = [frame]
    server.ack = {"ok": False, "error": frame}
    users = photon.get(api_url("/users", server.base_url)).mock(return_value=probe)
    stream = make_stream(api_version="2026-01-01")

    with pytest.raises(PhotonApiVersionRejected) as raised:
        await asyncio.wait_for(stream.listen(ignore), TIMEOUT)

    error = raised.value
    assert (error.requested, error.reason, error.supported_versions) == ("2026-01-01", rejection, supported)
    assert stream.failure is error
    assert ("2027-01-15, 2027-06-01" in str(error)) is (supported is not None)
    [request] = [call.request for call in users.calls]
    assert request.headers["photon-version"] == "2026-01-01" and request.url.params["pageSize"] == "1"


@pytest.mark.parametrize(
    "trigger,error,match",
    [
        ("refused connection", ConnectionError, "project:read"),
        ("rejected subscription", RuntimeError, "forbidden"),
        ("fatal delivery error", RuntimeError, "protocol_violation"),
    ],
)
async def test_unrecoverable_errors_end_listen(
    make_stream: StreamFactory, server: LoopbackStream, trigger: str, error: type[Exception], match: str
) -> None:
    server.refuse = trigger == "refused connection"
    if trigger == "rejected subscription":
        server.ack = {"ok": False, "error": {"code": "forbidden"}}
    stream = make_stream()
    listening = asyncio.create_task(stream.listen(ignore))
    if trigger == "fatal delivery error":
        sid, _ = await server.subscribed()
        await server.fail(sid, code="protocol_violation", message="bad cursor", fatal=True, retryable=False)

    with pytest.raises(error, match=match):
        await asyncio.wait_for(listening, TIMEOUT)


async def test_a_retryable_subscribe_failure_waits_as_asked_then_subscribes_again(
    make_stream: StreamFactory, server: LoopbackStream
) -> None:
    server.ack = {
        "ok": False,
        "error": {"code": "server_draining", "fatal": True, "retryable": True, "retryAfterMs": 20},
    }
    subscribed = asyncio.Event()
    # Without the server's retryAfterMs, the next attempt would wait 30 to 90 seconds.
    stream = make_stream(reconnect_delay_seconds=60.0)

    async with running(stream, stream.listen(ignore, on_subscribed=subscribed.set)):
        await server.subscribed()
        server.ack = {"ok": True, "connectionId": "conn_2"}
        await server.subscribed()
        await asyncio.wait_for(subscribed.wait(), TIMEOUT)
        assert stream.failure is None


@pytest.mark.parametrize(
    "options,window",
    [
        ({"max_pending_deliveries": 0}, 0.0),
        ({"reconnect_delay_seconds": -1.0}, 0.0),
        ({"reconnect_delay_seconds": math.inf}, 0.0),
        ({"max_concurrent_spaces": 0}, 0.0),
        ({}, -1.0),
    ],
)
async def test_invalid_settings_are_refused_before_connecting(
    make_client: ClientFactory, options: dict[str, Any], window: float
) -> None:
    async def handler(batch: list[PhotonEvent]) -> None:
        return None

    with pytest.raises(ValueError):
        stream = PhotonEventStream(make_client(), **options)
        await stream.listen_batches(handler, window_seconds=window)
