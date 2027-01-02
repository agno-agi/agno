"""AgentOSClient wire contracts and waits without a network or model."""

import asyncio
import json
import ssl
import threading
from datetime import date
from enum import Enum
from typing import Any, Optional
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_serializer

from agno.client import AgentOSClient, Wait
from agno.exceptions import RemoteServerUnavailableError, RunStatusError, RunWaitError, RunWaitTimeout
from agno.media import Audio, File, Image, Video
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.utils.agent import validate_input

COMPONENTS = [("agent", RunOutput), ("team", TeamRunOutput), ("workflow", WorkflowRunOutput)]
BASE = "https://server.test/api"
IDS = {"run_id": "run#1", "session_id": "s +&?"}


@pytest.fixture
def wire(monkeypatch):
    replies = []
    requests = []

    def respond(request):
        requests.append(request)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            return httpx.Response(200, json={**IDS, "status": reply})
        return reply

    transport = httpx.MockTransport(respond)
    sync = httpx.Client(transport=transport, follow_redirects=True)
    client = httpx.AsyncClient(transport=transport, follow_redirects=True)
    monkeypatch.setattr("agno.client.os.get_default_sync_client", lambda: sync)
    monkeypatch.setattr("agno.client.os.get_default_async_client", lambda: client)
    return requests, replies


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,cls", COMPONENTS)
async def test_submit_and_wait(wire, kind, cls):
    requests, replies = wire
    replies.extend(
        [
            httpx.Response(202, json={**IDS, "status": "PENDING"}),
            httpx.ConnectError("offline"),
            httpx.Response(503),
            httpx.ReadError("broken"),
            "PENDING",
            "RUNNING",
            "COMPLETED",
        ]
    )
    defaults = {"Authorization": "Bearer default", "X-Client": "python"}
    override = {"authorization": "Bearer override", "Idempotency-Key": "same"}
    client = AgentOSClient(BASE, 20, headers=defaults)
    media = {
        "images": Image(url="https://example.org/pic.png"),
        "audio": Audio(url="https://example.org/sample.wav"),
        "videos": Video(url="https://example.org/clip.mp4"),
        "input_files": File(url="https://example.org/input.txt"),
    }
    run = await getattr(client, f"run_{kind}")(
        "a/b ?",
        "hello",
        IDS["session_id"],
        "user",
        [media["images"]],
        [media["audio"]],
        [media["videos"]],
        [media["input_files"]],
        override,
        background=Wait(timeout=1, poll_interval=0.001),
        dependencies={"n": 1},
        metadata={"key": "val"},
        session_state={"k": "v"},
    )
    assert isinstance(run, cls) and run.status is RunStatus.completed
    assert [req.method for req in requests] == ["POST"] + ["GET"] * 6
    assert requests[0].url.raw_path == f"/api/{kind}s/a%2Fb%20%3F/runs".encode()
    assert parse_qs(requests[0].content.decode()) == {
        **{key: [json.dumps([item.to_dict()])] for key, item in media.items()},
        "background": ["true"],
        "stream": ["false"],
        "message": ["hello"],
        "session_id": [IDS["session_id"]],
        "user_id": ["user"],
        "dependencies": ['{"n": 1}'],
        "metadata": ['{"key": "val"}'],
        "session_state": ['{"k": "v"}'],
    }
    for request in requests:
        assert request.headers.get_list("Authorization") == ["Bearer override"]
        assert request.headers["X-Client"] == "python"
        assert request.headers["Idempotency-Key"] == "same"
        if request.method == "GET":
            assert request.url.raw_path.split(b"?")[0] == requests[0].url.raw_path + b"/run%231"
            assert dict(request.url.params) == {"session_id": IDS["session_id"]}
    assert defaults["Authorization"] == "Bearer default" and "X-Client" not in override


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,cls", COMPONENTS)
async def test_foreground_and_legacy_background(wire, kind, cls):
    requests, replies = wire
    replies.extend(
        [
            httpx.Response(200, json={"content": "old server"}),
            httpx.Response(202, json={**IDS, "status": "PENDING"}),
            "RUNNING",
        ]
    )
    submit = getattr(AgentOSClient(BASE), f"run_{kind}")
    foreground = await submit(
        "x", "go", wait=True, timeout=3, poll_interval=9, wait_for_completion=True, wait_timeout=0, wait_poll_interval=4
    )
    assert isinstance(foreground, cls)
    assert parse_qs(requests[0].content.decode()) == {
        "stream": ["false"],
        "message": ["go"],
        "wait": ["true"],
        "timeout": ["3"],
        "poll_interval": ["9"],
        "wait_for_completion": ["true"],
        "wait_timeout": ["0"],
        "wait_poll_interval": ["4"],
    }
    ticket = await submit("x", "go", background="true")
    assert (
        ticket.status is RunStatus.pending and ticket.run_id == IDS["run_id"] and ticket.session_id == IDS["session_id"]
    )
    assert len(requests) == 2
    run = await getattr(AgentOSClient(BASE), f"get_{kind}_run")("x", **IDS)
    assert isinstance(run, cls) and run.status is RunStatus.running


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,cls", COMPONENTS)
@pytest.mark.parametrize("status", ["COMPLETED", "PAUSED", "CANCELLED", "ERROR", "REGENERATED"])
async def test_stop_without_raising(wire, kind, cls, status):
    requests, replies = wire
    replies.extend(
        [
            httpx.Response(202, json={**IDS, "status": status, "component_id": "x"}),
            httpx.Response(200, json={**IDS, "status": status, "content": "stored"}),
            status,
        ]
    )
    client = AgentOSClient(BASE)
    run = await getattr(client, f"run_{kind}")("x", "go", background=Wait())
    assert run.content == "stored" and [r.method for r in requests] == ["POST", "GET"]
    restored = await getattr(client, f"wait_for_{kind}_run")("x", **IDS)
    assert isinstance(restored, cls) and restored.status is RunStatus(status)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {**IDS},
        {**IDS, "status": "UNKNOWN"},
        {**IDS, "status": []},
        {**IDS, "run_id": " ", "status": "PENDING"},
        {**IDS, "session_id": 42, "status": "PENDING"},
    ],
)
async def test_invalid_ticket_or_poll_response(wire, payload):
    requests, replies = wire
    replies.extend([httpx.Response(202, json=payload), httpx.Response(200, json=payload)])
    client = AgentOSClient(BASE)
    with pytest.raises(ValueError):
        await client.run_agent("x", "hi", background=True)
    with pytest.raises(ValueError):
        await client.wait_for_agent_run("x", **IDS)
    assert len(requests) == 2


@pytest.mark.asyncio
async def test_no_resubmission_or_wrong_run(wire):
    requests, replies = wire
    replies.extend(
        [httpx.ReadTimeout("lost"), httpx.Response(200, json={**IDS, "run_id": "other", "status": "COMPLETED"})]
    )
    client = AgentOSClient(BASE)
    with pytest.raises(RemoteServerUnavailableError):
        await client.run_team("x", "go", background=Wait())
    with pytest.raises(ValueError, match="different"):
        await client.get_team_run("x", **IDS)
    assert [r.method for r in requests] == ["POST", "GET"]


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [0, -1, True, float("nan"), float("inf"), "1"])
async def test_invalid_options_before_submit(wire, value):
    client = AgentOSClient(BASE)
    with pytest.raises(ValueError):
        await client.run_workflow("x", "go", background=Wait(timeout=value))
    with pytest.raises(ValueError):
        await client.wait_for_team_run("x", **IDS, poll_interval=value)
    assert not wire[0]


@pytest.mark.asyncio
async def test_deadline_and_cancellation(monkeypatch, wire):
    requests, replies = wire
    replies.append("PENDING")
    client = AgentOSClient(BASE)
    with pytest.raises(RunWaitTimeout, match="run#1.*s ") as exc:
        await client.wait_for_workflow_run("x", **IDS, timeout=0.02, poll_interval=30)
    assert exc.value.run_id == IDS["run_id"] and exc.value.session_id == IDS["session_id"]
    assert [r.method for r in requests] == ["GET"]
    started = asyncio.Event()

    async def blocked(request):
        started.set()
        await asyncio.sleep(30)

    async with httpx.AsyncClient(transport=httpx.MockTransport(blocked)) as http:
        monkeypatch.setattr("agno.client.os.get_default_async_client", lambda: http)
        with pytest.raises(TimeoutError, match="health"):
            await client.wait_until_ready(timeout=0.02)
        started.clear()
        task = asyncio.create_task(client.wait_for_agent_run("x", **IDS, timeout=2))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [400, 401, 403, 404, 422])
async def test_permanent_errors(wire, code):
    requests, replies = wire
    replies.extend([httpx.Response(code), httpx.Response(code)])
    client = AgentOSClient(BASE)
    with pytest.raises(httpx.HTTPStatusError):
        await client.wait_until_ready(path="/readyz")
    with pytest.raises(httpx.HTTPStatusError):
        await client.wait_for_agent_run("x", **IDS)
    assert len(requests) == 2 and requests[0].url.path == "/api/readyz"


@pytest.mark.asyncio
async def test_readiness_and_header_isolation(wire):
    requests, replies = wire
    defaults = {"X-Key": "private"}
    client = AgentOSClient(BASE, headers=defaults)
    defaults.clear()
    replies.extend(
        [
            *(httpx.ConnectError("starting") for _ in range(5)),
            httpx.Response(429),
            httpx.Response(200, json={"ready": False}),
            httpx.Response(200, json={"status": "ok"}),
            httpx.Response(204),
            httpx.Response(200, json={}),
            httpx.Response(200, text=": heartbeat\n\n"),
            httpx.Response(200, json={}),
            httpx.Response(307, headers={"location": "https://elsewhere.test"}),
        ]
    )
    await client.wait_until_ready("/readyz", poll_interval=0.001)
    assert all(req.url.path == "/api/readyz" and req.headers["x-key"] == "private" for req in requests)
    client.wait_until_ready_sync(headers={"x-key": "sync"})
    await client._apost_multipart("/upload", {}, files={"file": ("x", b"test")})
    assert [event async for event in client.run_agent_stream("x", "go", headers={"x-key": "stream"})] == []
    await AgentOSClient(BASE)._aget("/other")
    assert [req.headers.get("x-key") for req in requests[-4:]] == ["sync", "private", "stream", None]
    with pytest.raises(httpx.HTTPStatusError):
        await client._aget("/redirect")
    for path in ("https://elsewhere.test", "//elsewhere.test", "other"):
        with pytest.raises(ValueError):
            await client.wait_until_ready(path)
    assert all(req.url.host == "server.test" for req in requests)


@pytest.mark.parametrize("kind,cls", COMPONENTS)
def test_sync_reads(wire, kind, cls):
    requests, replies = wire
    replies.extend(["PENDING", "RUNNING", "COMPLETED"])
    client = AgentOSClient(BASE, headers={"Authorization": "Bearer sync"})
    assert getattr(client, f"get_{kind}_run_sync")("x", **IDS).status is RunStatus.pending
    run = getattr(client, f"wait_for_{kind}_run_sync")("x", **IDS, timeout=1, poll_interval=0.001)
    assert isinstance(run, cls) and run.status is RunStatus.completed
    assert all(req.headers["Authorization"] == "Bearer sync" for req in requests)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,cls", COMPONENTS)
async def test_continuation_stream_and_cancel(wire, kind, cls):
    requests, replies = wire
    replies.extend(["COMPLETED", httpx.Response(200, text=": heartbeat\n\n"), httpx.Response(204)])
    client = AgentOSClient(BASE, headers={"Authorization": "Bearer default"})
    continued = await getattr(client, f"continue_{kind}_run")("x", "r", [], "s", "u", {"authorization": "Bearer once"})
    assert isinstance(continued, cls)
    stream = getattr(client, f"run_{kind}_stream")("x", "hi", background=True, timeout=42)
    assert [event async for event in stream] == []
    await getattr(client, f"cancel_{kind}_run")("x", "r")
    assert [req.headers["authorization"] for req in requests] == ["Bearer once", "Bearer default", "Bearer default"]
    assert requests[0].url.path.endswith("/runs/r/continue")
    assert parse_qs(requests[1].content.decode()) == {
        "stream": ["true"],
        "message": ["hi"],
        "background": ["true"],
        "timeout": ["42"],
    }
    assert requests[2].url.path.endswith("/runs/r/cancel")


@pytest.mark.asyncio
async def test_remote_workflow(wire):
    from agno.workflow.remote import RemoteWorkflow

    requests, replies = wire
    replies.append("COMPLETED")
    remote = RemoteWorkflow(base_url=BASE, workflow_id="x")
    run = await remote.arun(input="go", auth_token="remote", timeout=5)
    assert run.status is RunStatus.completed
    assert requests[0].headers["authorization"] == "Bearer remote"
    assert parse_qs(requests[0].content.decode())["timeout"] == ["5"]


@pytest.mark.asyncio
async def test_unbounded_wait_stops_on_persistent_transport_failure(wire):
    requests, replies = wire
    replies.extend(httpx.Response(503) for _ in range(4))
    with pytest.raises(httpx.HTTPStatusError):
        await AgentOSClient(BASE).wait_for_team_run("x", **IDS, poll_interval=0.001)
    assert len(requests) == 4


@pytest.mark.asyncio
async def test_bounded_wait_outlasts_an_outage(wire):
    requests, replies = wire
    client = AgentOSClient(BASE)
    replies.extend([httpx.ConnectError("restarting")] * 6 + ["COMPLETED"])
    run = await client.wait_for_team_run("x", **IDS, timeout=30, poll_interval=0.001)
    assert run.status is RunStatus.completed and len(requests) == 7


def test_bounded_sync_wait_outlasts_an_outage(wire):
    requests, replies = wire
    replies.extend([httpx.ConnectError("restarting")] * 6 + ["COMPLETED"])
    run = AgentOSClient(BASE).wait_for_team_run_sync("x", **IDS, timeout=30, poll_interval=0.001)
    assert run.status is RunStatus.completed and len(requests) == 7


@pytest.mark.asyncio
async def test_timeout_names_the_last_polling_error(wire):
    _, replies = wire
    replies.append(httpx.Response(503))
    with pytest.raises(RunWaitTimeout) as exc:
        await AgentOSClient(BASE).wait_for_team_run("x", **IDS, timeout=0.03, poll_interval=30)
    assert isinstance(exc.value.__cause__, httpx.HTTPStatusError)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,cls", COMPONENTS)
@pytest.mark.parametrize(
    "reply,cause",
    [
        (httpx.Response(403), httpx.HTTPStatusError),
        (httpx.Response(200, json={**IDS, "status": "UNKNOWN"}), ValueError),
    ],
)
async def test_failed_wait_keeps_the_accepted_run_ids(wire, kind, cls, reply, cause):
    requests, replies = wire
    replies.extend([httpx.Response(202, json={**IDS, "status": "PENDING"}), reply])
    with pytest.raises(RunWaitError) as exc:
        await getattr(AgentOSClient(BASE), f"run_{kind}")("x", "go", background=Wait(timeout=5))
    assert (exc.value.run_id, exc.value.session_id) == (IDS["run_id"], IDS["session_id"])
    assert isinstance(exc.value.__cause__, cause) and not isinstance(exc.value, TimeoutError)
    assert [r.method for r in requests] == ["POST", "GET"]


@pytest.mark.asyncio
async def test_https_upgrade_on_the_same_host_is_followed(wire):
    requests, replies = wire
    client = AgentOSClient("http://server.test", headers={"X-Key": "private"})
    for location in ["https://server.test/agents/x/runs", "https://server.test:443/agents/x/runs"]:
        replies.extend([httpx.Response(308, headers={"location": location}), "COMPLETED"])
        await client.run_agent("x", "go")
        assert requests[-1].url.scheme == "https" and requests[-1].headers["X-Key"] == "private"
    replies.extend([httpx.Response(301, headers={"location": "https://server.test/r"}), "COMPLETED"])
    assert client.get_agent_run_sync("x", **IDS).status is RunStatus.completed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "base,location",
    [
        ("http://server.test", "https://elsewhere.test/r"),
        ("http://server.test", "https://server.test:8443/r"),
        ("http://server.test:8080", "https://server.test/r"),
        ("https://server.test", "http://server.test/r"),
        ("http://server.test", "https://user:pw@server.test/r"),
    ],
)
async def test_other_cross_origin_redirects_are_refused(wire, base, location):
    requests, replies = wire
    replies.append(httpx.Response(308, headers={"location": location}))
    with pytest.raises(httpx.HTTPStatusError):
        await AgentOSClient(base).run_agent("x", "go")
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_extra_ticket_fields_do_not_hide_failed_steps(wire):
    requests, replies = wire
    ticket = {**IDS, "status": "COMPLETED", "workflow_id": "x"}
    replies.extend(
        [
            httpx.Response(202, json=ticket),
            httpx.Response(
                200,
                json={**ticket, "step_results": [{"success": False, "error": "index failed", "is_paused": "false"}]},
            ),
        ]
    )
    run = await AgentOSClient(BASE).run_workflow("x", "go", background=Wait(timeout=1))
    assert [req.method for req in requests] == ["POST", "GET"]
    with pytest.raises(RunStatusError, match="index failed"):
        run.raise_for_status()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "inner", [{"run_id": "other"}, {"session_id": "other"}, {"status": "COMPLETED"}, {"status": None}]
)
async def test_conflicting_agent_envelope(wire, inner):
    _, replies = wire
    outer = {**IDS, "status": "ERROR"}
    payload = {**outer, "run": {**outer, **inner}}
    replies.extend([httpx.Response(200, json=payload), httpx.Response(202, json=payload)])
    client = AgentOSClient(BASE)
    with pytest.raises(ValueError, match="nested run"):
        await client.wait_for_agent_run("a", **IDS)
    with pytest.raises(ValueError, match="nested run"):
        await client.run_agent("a", "go", background=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [None, 2])
async def test_transport_timeout_stays_distinct_from_deadline(wire, timeout):
    _, replies = wire
    error = TimeoutError("transport timeout")
    replies.append(error)
    with pytest.raises(TimeoutError) as exc:
        await AgentOSClient(BASE).wait_for_agent_run("a", **IDS, timeout=timeout)
    assert exc.value is error


@pytest.mark.asyncio
async def test_permanent_failures_and_recovery(wire):
    requests, replies = wire
    client = AgentOSClient(BASE)
    tls = httpx.ConnectError("verification failed")
    tls.__cause__ = ssl.SSLCertVerificationError("bad certificate")
    replies.extend([tls, tls, httpx.Response(503, json={"error": {"code": "output_limit"}})])
    with pytest.raises(httpx.ConnectError):
        await client.wait_until_ready(timeout=1, poll_interval=0.001)
    with pytest.raises(RemoteServerUnavailableError) as exc:
        await client.wait_for_team_run("x", **IDS, timeout=1, poll_interval=0.001)
    assert exc.value.original_error is tls
    with pytest.raises(httpx.HTTPStatusError) as original:
        await client.wait_for_workflow_run("x", **IDS, timeout=1, poll_interval=0.001)
    assert original.value.response.status_code == 503 and len(requests) == 3

    for status in ["RUNNING", "COMPLETED"]:
        replies.extend(httpx.Response(503) for _ in range(3))
        replies.append(status)
    run = await client.wait_for_team_run("x", **IDS, timeout=1, poll_interval=0.001)
    assert run.status is RunStatus.completed


@pytest.mark.asyncio
@pytest.mark.parametrize("after", ["30", "Fri, 01 Jan 2100 00:00:00 GMT"])
async def test_retry_after_is_bounded_by_deadline(wire, after):
    requests, replies = wire
    replies.extend([httpx.Response(429, headers={"Retry-After": after}), "COMPLETED"])
    with pytest.raises(RunWaitTimeout):
        await AgentOSClient(BASE).wait_for_team_run("x", **IDS, timeout=0.03, poll_interval=0.001)
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_same_origin_redirects_keep_headers_and_bodies(wire):
    requests, replies = wire
    client = AgentOSClient(BASE, headers={"X-Key": "private"})
    for result in ["COMPLETED", "COMPLETED", httpx.Response(200, text=": heartbeat\n\n"), httpx.Response(200, json={})]:
        replies.extend([httpx.Response(307, headers={"Location": "/canonical/"}), result])
    await client.run_agent("x", "go", headers={"X-Trace": "one"})
    client.get_agent_run_sync("x", **IDS)
    assert [event async for event in client.run_agent_stream("x", "go")] == []
    await client._apost_multipart("/upload", {}, files={"file": ("x", b"test")})
    assert len(requests) == 8
    for original, redirected in zip(requests[::2], requests[1::2]):
        assert redirected.url.path == "/canonical/"
        assert redirected.headers["X-Key"] == "private"
        assert redirected.method == original.method and redirected.content == original.content
    assert requests[1].headers["X-Trace"] == "one"


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [True, False])
@pytest.mark.parametrize("status", [307, 308])
async def test_knowledge_preview_never_replays_post(wire, sync, status):
    requests, replies = wire
    replies.extend([httpx.Response(status, headers={"Location": "/api/knowledge/refresh"}), "PENDING"])
    client = AgentOSClient(BASE)
    with pytest.raises(httpx.HTTPStatusError):
        if sync:
            client.preview_knowledge_refresh_sync("docs", reindex=True)
        else:
            await client.preview_knowledge_refresh("docs", reindex=True)
    assert [(r.method, r.url.path) for r in requests] == [("POST", "/api/knowledge/refresh/preview")]


@pytest.mark.asyncio
async def test_redirect_origin_checked_at_every_hop_and_no_background_replay(wire):
    requests, replies = wire
    local = "/canonical"
    foreign = "https://elsewhere.test/collect"
    replies.extend(
        httpx.Response(307, headers={"location": url}) for url in [local, foreign, foreign, local, local, local]
    )
    client = AgentOSClient(BASE, headers={"X-Key": "private"})
    with pytest.raises(httpx.HTTPStatusError):
        await client.run_agent("x", "go", headers={"Authorization": "Bearer once"})
    with pytest.raises(httpx.HTTPStatusError):
        client.get_team_run_sync("x", **IDS)
    for mode in (True, Wait()):
        with pytest.raises(httpx.HTTPStatusError):
            await client.run_workflow("x", "go", background=mode)
    with pytest.raises(httpx.HTTPStatusError):
        await client.wait_until_ready(path="/readyz")
    assert len(requests) == 6
    assert all(r.url.host == "server.test" for r in requests)


def test_sync_deadline_does_not_wait_for_slow_body(monkeypatch):
    started = threading.Event()
    release = threading.Event()
    closed = threading.Event()
    advanced = threading.Event()

    class SlowBody(httpx.SyncByteStream):
        def __iter__(self):
            started.set()
            release.wait(2)
            yield b"chunk"
            advanced.set()

        def close(self):
            closed.set()

    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=SlowBody()))
    with httpx.Client(transport=transport) as http:
        monkeypatch.setattr("agno.client.os.get_default_sync_client", lambda: http)
        try:
            with pytest.raises(RunWaitTimeout):
                AgentOSClient(BASE).wait_for_agent_run_sync("x", **IDS, timeout=0.1)
            assert started.is_set() and not closed.is_set()
        finally:
            release.set()
        assert closed.wait(1)
        assert not advanced.is_set()


class Visibility(Enum):
    public = "public"


class Article(BaseModel):
    title: str
    published: date
    visibility: Visibility = Visibility.public
    draft: bool = False
    description: Optional[str] = None

    @field_serializer("title")
    def format_title(self, title):
        return title.upper()


class RequestBody(BaseModel):
    article: Any


ARTICLE = Article(title="Café + tea", published=date(2026, 12, 21))


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,cls", COMPONENTS)
@pytest.mark.parametrize("mode", ["foreground", "background", "stream"])
@pytest.mark.parametrize(
    "message", ["Hello + &\n世界", '{"reason":"manual"}', "", {"article": ARTICLE}, RequestBody(article=ARTICLE)]
)
async def test_run_message_form(wire, kind, cls, mode, message):
    requests, replies = wire
    client = AgentOSClient(BASE)
    streaming = mode == "stream"
    submit = getattr(client, f"run_{kind}" + ("_stream" if streaming else ""))
    image = Image(url="https://example.org/a.png")
    options = dict(
        images=[image],
        headers={"X-Request": "example"},
        metadata={"source": "test"},
        timeout=12,
    )
    if streaming:
        replies.append(httpx.Response(200, text=": heartbeat\n\n"))
        assert [event async for event in submit("x?#", message, "s", "u", **options)] == []
    else:
        replies.append("PENDING" if mode == "background" else "COMPLETED")
        run = await submit("x?#", message, "s", "u", background=mode == "background", **options)
        assert isinstance(run, cls)

    (request,) = requests
    assert request.url.raw_path == f"/api/{kind}s/x%3F%23/runs".encode()
    assert request.headers["X-Request"] == "example"
    form = parse_qs(request.content.decode(), keep_blank_values=True)
    (sent,) = form.pop("message")
    if isinstance(message, str):
        assert sent == message
    else:
        assert json.loads(sent) == {
            "article": {
                "title": "CAFÉ + TEA",
                "published": "2026-12-21",
                "visibility": "public",
                "draft": False,
                "description": None,
            }
        }
    assert form == {
        "stream": ["true" if streaming else "false"],
        "session_id": ["s"],
        "user_id": ["u"],
        "images": [json.dumps([image.to_dict()])],
        "metadata": ['{"source": "test"}'],
        "timeout": ["12"],
        **({"background": ["true"]} if mode == "background" else {}),
    }


class Score(BaseModel):
    value: Optional[float] = Field(None, alias="Value")
    model_config = ConfigDict(populate_by_name=True)


class NamedScore(BaseModel):
    model_config = ConfigDict(ser_json_inf_nan="strings")

    value: float


@pytest.mark.asyncio
async def test_real_nulls_and_opted_in_strings_are_sent(wire):
    requests, replies = wire
    messages = [Score(value=None), {"a": None, "b": Score(value=1.5)}, NamedScore(value=float("inf"))]
    replies.extend(["COMPLETED"] * 3)
    for message in messages:
        await AgentOSClient(BASE).run_agent("x", message)
    sent = [json.loads(parse_qs(r.content.decode())["message"][0]) for r in requests]
    assert sent == [{"Value": None}, {"a": None, "b": {"Value": 1.5}}, {"value": "Infinity"}]
    assert validate_input(json.dumps(sent[2]), NamedScore) == messages[2]


class AliasedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: int = Field(alias="itemId")

    @computed_field
    @property
    def label(self) -> str:
        return f"item {self.item_id}"


@pytest.mark.asyncio
async def test_model_message_validates_against_its_own_schema(wire):
    requests, replies = wire
    replies.extend(["COMPLETED", "COMPLETED"])
    client = AgentOSClient(BASE)
    message = AliasedRequest(itemId=42)
    await client.run_agent("x", message)
    await client.run_agent("x", {"nested": message})
    direct, nested = (parse_qs(r.content.decode())["message"][0] for r in requests)
    assert validate_input(direct, AliasedRequest) == message
    assert json.loads(nested) == {"nested": {"itemId": 42}}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,cls", COMPONENTS)
@pytest.mark.parametrize(
    "message",
    [
        {"bad": object()},
        RequestBody(article=object()),
        {"items": [{1: "one", "1": "two"}]},
        RequestBody(article={1: "one", "1": "two"}),
        {"scores": [float("nan")]},
        {"limit": float("inf")},
        Score(value=float("nan")),
        Score(value=float("-inf")),
        {"nested": [Score(value=float("nan"))]},
        RequestBody(article=Score(value=float("inf"))),
        RequestBody(article={"scores": (1.0, float("nan"))}),
    ],
)
async def test_unserializable_message_never_posts(wire, kind, cls, message):
    requests, _ = wire
    client = AgentOSClient(BASE)
    with pytest.raises(ValueError, match="serialize message"):
        await getattr(client, f"run_{kind}")("x", message, background=Wait(timeout=1))
    with pytest.raises(ValueError, match="serialize message"):
        async for _ in getattr(client, f"run_{kind}_stream")("x", message):
            pytest.fail("unexpected stream event")
    assert not requests


@pytest.mark.asyncio
async def test_circular_and_unsupported_messages_never_post(wire):
    requests, _ = wire
    client = AgentOSClient(BASE)
    circular = {}
    circular["self"] = circular
    with pytest.raises(ValueError, match="serialize message"):
        await client.run_workflow("release", circular)
    with pytest.raises(TypeError, match="message"):
        await client.run_workflow("release", ["unsupported"])
    assert not requests


@pytest.mark.asyncio
async def test_dictionary_keys_and_values_preserve_their_json_meaning(wire):
    requests, replies = wire
    replies.append("COMPLETED")
    message = {"by_id": {1: date(2026, 1, 2)}, "visibility": Visibility.public, "score": 0.0}
    await AgentOSClient(BASE).run_agent("x", message)
    sent = parse_qs(requests[0].content.decode())["message"][0]
    assert json.loads(sent) == {"by_id": {"1": "2026-01-02"}, "visibility": "public", "score": 0.0}


@pytest.mark.asyncio
async def test_wait_preserves_missing_step_success(wire):
    requests, replies = wire
    replies.extend(
        [
            "PENDING",
            httpx.Response(
                200,
                json={**IDS, "status": "COMPLETED", "step_results": [{"step_name": "publish", "content": "done"}]},
            ),
        ]
    )
    run = await AgentOSClient(BASE).run_workflow("release", {"draft": False}, background=Wait(timeout=1))
    assert [r.method for r in requests] == ["POST", "GET"]
    run.raise_for_status()
    assert run.step_results[0].success is True
    with pytest.raises(RunStatusError, match="explicit success.*publish"):
        run.raise_for_status(expected_steps=["publish"])
