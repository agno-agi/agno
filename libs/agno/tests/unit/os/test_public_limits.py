"""Tool quota decisions and lifetime through the public ASGI middleware."""

import asyncio
from contextvars import copy_context
from threading import Event
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest
from sqlalchemy import create_engine
from starlette.requests import Request

from agno.os._public_context import _public_request, _PublicRequest
from agno.os.authz.run_context import RunAuthorizationMiddleware
from agno.os.public import (
    Admission,
    NotPublicRequestError,
    PublicSurface,
    aconsume_public_limit,
    consume_public_limit,
    get_public_client_id,
)
from agno.os.public._limits import PublicLimiter
from agno.os.public._middleware import PublicMiddleware

from .test_public_stream_bounds import invoke, middleware


def test_client_ip_header_rejects_conflicting_or_invalid_configuration():
    with pytest.raises(ValueError, match="client_id.*client_ip_header"):
        PublicSurface(client_id=lambda request: "custom", client_ip_header="True-Client-IP")
    surface = PublicSurface(client_ip_header="True-Client-IP")
    surface.client_id = lambda request: "custom"
    with pytest.raises(ValueError, match="client_id.*client_ip_header"):
        surface._bind(Mock())
    for name in ("", "Bad Header", "X-Client:"):
        with pytest.raises(ValueError, match="client_ip_header"):
            PublicSurface(client_ip_header=name)


def _identity_app(**options):
    agent = SimpleNamespace(id="docs")
    surface = PublicSurface(agents=[agent], **options)
    surface._limiter = Mock(ready=True, aconsume=AsyncMock(return_value=Admission(True)))
    return PublicMiddleware(
        AsyncMock(), surface=surface, agent_os=SimpleNamespace(agents=[agent], teams=[], workflows=[])
    )


@pytest.mark.parametrize(
    "host, expected",
    [
        ("8.8.8.8", "8.8.8.8"),
        ("::ffff:8.8.8.8", "8.8.8.8"),
        ("2606:4700:4700:0:1234::1", "2606:4700:4700::/64"),
        ("10.0.0.1", "10.0.0.1"),
        ("::ffff:127.0.0.1", "127.0.0.1"),
        ("fd00::1", "fd00::/64"),
        ("invalid", "unknown"),
        (None, "unknown"),
    ],
)
async def test_default_identity_uses_only_the_peer(host, expected):
    app = _identity_app()
    headers = [(b"true-client-ip", b"1.1.1.1"), (b"x-forwarded-for", b"9.9.9.9")]
    request = Request({"type": "http", "client": (host, 80) if host else None, "headers": headers})
    assert await app._identity(request) == expected


@pytest.mark.parametrize(
    "values, expected",
    [
        ([b" 8.8.8.8\t"], "8.8.8.8"),
        ([b"::ffff:8.8.8.8"], "8.8.8.8"),
        ([b"2606:4700:4700:0:1234::1"], "2606:4700:4700::/64"),
        ([], "unknown"),
        ([b"8.8.8.8", b"8.8.8.8"], "unknown"),
        ([b"8.8.8.8, 1.1.1.1"], "unknown"),
        ([b"8.8.8.8:443"], "unknown"),
        ([b"2606:4700::1%eth0"], "unknown"),
        ([b"10.0.0.1"], "unknown"),
        ([b"::ffff:100.64.0.1"], "unknown"),
        ([b"::1"], "unknown"),
        ([b"fe80::1"], "unknown"),
        ([b"fec0::1"], "unknown"),
        ([b"224.0.0.1"], "unknown"),
    ],
)
async def test_only_the_configured_header_supplies_the_rate_limit_identity(values, expected):
    app = _identity_app(client_ip_header="True-Client-IP")
    headers = [(b"x-forwarded-for", b"9.9.9.9"), (b"x-real-ip", b"1.1.1.1")]
    # A globally routable proxy would pass IP validation if we fell back to the peer.
    await invoke(app, headers=headers + [(b"true-client-ip", value) for value in values], client_host="8.8.4.4")
    app.surface.limiter.aconsume.assert_awaited_once_with("run", client_id=expected)


@pytest.mark.parametrize(
    "headers, expected",
    [
        ([(b"X-Visitor-IP", b"8.8.8.8")], "8.8.8.8"),
        ([(b"x-visitor-ip", b"8.8.8.8"), (b"X-Visitor-IP", b"1.1.1.1")], "unknown"),
    ],
)
async def test_client_ip_header_counts_all_case_variants(headers, expected):
    app = _identity_app(client_ip_header="X-Visitor-Ip")
    await invoke(app, headers=headers)
    app.surface.limiter.aconsume.assert_awaited_once_with("run", client_id=expected)


async def test_custom_identity_accepts_non_ip_values():
    async def identify(request):
        return request.headers["x-account"]

    app = _identity_app(client_id=identify)
    await invoke(app, headers=[(b"x-account", b"reader"), (b"true-client-ip", b"8.8.8.8")])
    app.surface.limiter.aconsume.assert_awaited_once_with("run", client_id="reader")


async def test_public_helpers_require_admission_and_reject_overrides():
    for helper in (consume_public_limit, aconsume_public_limit):
        for name in ("client_id", "user_id", "namespace", "limiter", "headers"):
            with pytest.raises(TypeError):
                helper("feedback", **{name: "override"})
    with pytest.raises(NotPublicRequestError, match="active PublicSurface request"):
        consume_public_limit("feedback")
    with pytest.raises(NotPublicRequestError, match="active PublicSurface request"):
        await aconsume_public_limit("feedback")


async def test_deadline_ends_the_request_without_looking_private():
    token = _public_request.set(_PublicRequest(Mock(), monotonic() - 1))
    try:
        with pytest.raises(RuntimeError, match="has ended") as sync_error:
            consume_public_limit("feedback")
        with pytest.raises(RuntimeError, match="has ended") as async_error:
            await aconsume_public_limit("feedback")
    finally:
        _public_request.reset(token)
    # A tool may let NotPublicRequestError through for signed-in callers.
    assert sync_error.type is async_error.type is RuntimeError


async def test_unknown_identity_and_cost_are_forwarded_once():
    allowed = Admission(True)
    denied = Admission(False, 37, "rate_limited")
    limiter = Mock(
        consume=Mock(side_effect=[allowed, denied]), aconsume=AsyncMock(side_effect=[allowed, denied, allowed])
    )
    decisions = []

    async def endpoint(scope, receive, send):
        decisions.append(await asyncio.to_thread(consume_public_limit, "feedback"))
        decisions.append(consume_public_limit("feedback", cost=2))
        decisions.append(await aconsume_public_limit("feedback"))
        decisions.append(await aconsume_public_limit("feedback", cost=3))

    app = middleware(endpoint)
    app.surface.limiter = limiter
    app.surface.client_id = lambda request: None
    await invoke(app)
    assert decisions == [allowed, denied, denied, allowed]
    assert limiter.consume.call_args_list == [
        call("feedback", cost=1, client_id="unknown"),
        call("feedback", cost=2, client_id="unknown"),
    ]
    assert limiter.aconsume.await_args_list == [
        call("run", client_id="unknown"),
        call("feedback", cost=1, client_id="unknown"),
        call("feedback", cost=3, client_id="unknown"),
    ]


async def test_validation_and_storage_failures_propagate():
    engine = create_engine("postgresql+psycopg://unused@127.0.0.1:1/unused")
    limiter = PublicLimiter(engine, "test")
    limiter.engine.begin = Mock(side_effect=OSError("storage unavailable"))
    token = _public_request.set(_PublicRequest(limiter, monotonic() + 10))
    try:
        with pytest.raises(ValueError, match="not prepared"):
            consume_public_limit("feedback")
        with pytest.raises(ValueError, match="not prepared"):
            await aconsume_public_limit("feedback")

        limiter.ready = True
        for bucket, cost, error, reason in [
            ("other", 1, ValueError, "bucket"),
            ("feedback", 0, ValueError, "cost"),
            ("feedback", True, ValueError, "cost"),
            ("feedback", 101, ValueError, "cost"),
            ("feedback", 1, OSError, "storage unavailable"),
        ]:
            with pytest.raises(error, match=reason):
                consume_public_limit(bucket, cost=cost)
            with pytest.raises(error, match=reason):
                await aconsume_public_limit(bucket, cost=cost)

        assert limiter.engine.begin.call_count == 2
    finally:
        _public_request.reset(token)
        limiter.engine.dispose()
        engine.dispose()


@pytest.mark.parametrize("outcome", ["success", "error", "timeout", "cancel"])
async def test_copied_context_expires_with_request(outcome):
    entered, resume = asyncio.Event(), asyncio.Event()
    tasks = []
    copied = []

    async def detached():
        await resume.wait()
        await aconsume_public_limit("feedback")

    async def endpoint(scope, receive, send):
        copied.append(copy_context())
        tasks.append(asyncio.create_task(detached()))
        entered.set()
        if outcome == "success":
            await send({"type": "http.response.start", "status": 200})
            await send({"type": "http.response.body", "body": b"{}"})
            # Response background work runs before the ASGI app returns.
            with pytest.raises(RuntimeError, match="active PublicSurface request"):
                await aconsume_public_limit("feedback")
        elif outcome == "error":
            raise ValueError("failed")
        else:
            await asyncio.Event().wait()

    app = middleware(endpoint)
    if outcome == "timeout":
        app.surface.max_run_seconds = 0.05
    task = asyncio.create_task(invoke(app))
    await asyncio.wait_for(entered.wait(), 2)
    if outcome == "cancel":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        assert (await task)[0]["status"] == (200 if outcome == "success" else 503)
    resume.set()
    with pytest.raises(RuntimeError, match="active PublicSurface request") as task_error:
        await tasks[0]
    with pytest.raises(RuntimeError, match="active PublicSurface request") as copy_error:
        copied[0].run(consume_public_limit, "feedback")
    assert task_error.type is copy_error.type is RuntimeError


async def test_nested_and_concurrent_requests_restore_their_own_limits():
    both_entered = asyncio.Event()
    identities = []

    async def inner(scope, receive, send):
        identities.append(get_public_client_id())
        if len(identities) == 2:
            both_entered.set()
        await asyncio.wait_for(both_entered.wait(), 2)
        await aconsume_public_limit("feedback")

    nested = middleware(inner)
    nested.surface.client_id = lambda request: request.headers["x-test"]
    nested.surface.max_active_runs = 2
    nested.surface.limiter = Mock(aconsume=AsyncMock(return_value=Admission(True)))

    async def private(scope, receive, send):
        with pytest.raises(NotPublicRequestError, match="active PublicSurface request"):
            await aconsume_public_limit("feedback")

    async def outer(scope, receive, send):
        await invoke(RunAuthorizationMiddleware(private, authorization_app=object()))
        await asyncio.gather(*(invoke(nested, headers=[(b"x-test", name)]) for name in (b"a", b"b")))
        consume_public_limit("feedback")

    app = middleware(outer)
    app.surface.limiter = Mock(aconsume=AsyncMock(return_value=Admission(True)))
    assert await invoke(app) == []
    assert sorted(identities) == ["a", "b"]
    nested.surface.limiter.aconsume.assert_has_awaits(
        [call("feedback", client_id=name, cost=1) for name in ("a", "b")], any_order=True
    )
    app.surface.limiter.consume.assert_called_once_with("feedback", client_id="127.0.0.1", cost=1)
    assert get_public_client_id() == "unknown"
    with pytest.raises(RuntimeError, match="active PublicSurface request"):
        consume_public_limit("feedback")


async def test_worker_cannot_return_an_allowance_after_response():
    started, resume = Event(), Event()
    workers = []

    def slow_consume(*args, **kwargs):
        started.set()
        assert resume.wait(5)
        return Admission(True)

    async def endpoint(scope, receive, send):
        workers.append(asyncio.create_task(asyncio.to_thread(consume_public_limit, "feedback")))
        assert await asyncio.to_thread(started.wait, 2)

    app = middleware(endpoint)
    app.surface.limiter = Mock(consume=slow_consume, aconsume=AsyncMock(return_value=Admission(True)))
    try:
        assert await invoke(app) == []
    finally:
        resume.set()
    with pytest.raises(RuntimeError, match="active PublicSurface request"):
        await workers[0]


@pytest.mark.parametrize("stop", ["disconnect", "cancel"])
async def test_stream_cleanup_cannot_spend_public_quota(stop):
    from anyio import CancelScope
    from starlette.responses import StreamingResponse

    streaming = asyncio.Event()
    cleaned = asyncio.Event()
    release = Event()
    worker_started = asyncio.Event()
    loop = asyncio.get_running_loop()

    def worker():
        loop.call_soon_threadsafe(worker_started.set)
        assert release.wait(5)
        with pytest.raises(RuntimeError, match="active PublicSurface request") as error:
            consume_public_limit("feedback")
        assert error.type is RuntimeError

    async def stream():
        yield b"event: RunContent\ndata: {}\n\n"
        pending = asyncio.create_task(asyncio.to_thread(worker))
        await worker_started.wait()
        streaming.set()
        try:
            await asyncio.Event().wait()
        finally:
            # Exercise the copied context while the response is still unwinding.
            release.set()
            with CancelScope(shield=True):
                await pending
                with pytest.raises(RuntimeError, match="active PublicSurface request"):
                    await aconsume_public_limit("feedback")
                cleaned.set()

    async def endpoint(scope, receive, send):
        await StreamingResponse(stream(), media_type="text/event-stream")(scope, receive, send)

    app = middleware(endpoint)
    app.surface.max_run_seconds = 10
    limiter = app.surface.limiter = Mock(aconsume=AsyncMock(return_value=Admission(True)))

    async def request(scope, receive, send):
        body = await receive()

        async def incoming():
            nonlocal body
            if body is not None:
                message, body = body, None
                return message
            if stop == "cancel":
                await asyncio.Event().wait()
            await streaming.wait()
            return {"type": "http.disconnect"}

        await app(scope, incoming, send)

    task = asyncio.create_task(invoke(request))
    await asyncio.wait_for(streaming.wait(), 3)
    if stop == "cancel":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        await task
    assert cleaned.is_set()
    assert app.active_runs == 0
    limiter.consume.assert_not_called()
    limiter.aconsume.assert_awaited_once_with("run", client_id="127.0.0.1")


async def test_stream_send_disconnect_revokes_quota_before_error_handler():
    # ASGI 2.4 can signal a disconnected client by raising on send.
    observed = []

    async def endpoint(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/event-stream")]})
        try:
            await send({"type": "http.response.body", "body": b"data: {}\n\n", "more_body": True})
        except BrokenPipeError:
            with pytest.raises(RuntimeError, match="active PublicSurface request"):
                await aconsume_public_limit("feedback")
            observed.append("disconnected")

    async def send(message):
        if message["type"] == "http.response.body":
            raise BrokenPipeError()

    async def request(scope, receive, _send):
        await middleware(endpoint)(scope, receive, send)

    await invoke(request)
    assert observed == ["disconnected"]
