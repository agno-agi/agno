"""AgentOSClient wire contracts and waits without a network or model."""

import asyncio
import json
from urllib.parse import parse_qs

import httpx
import pytest

from agno.client import AgentOSClient
from agno.exceptions import RemoteServerUnavailableError, RunWaitTimeout
from agno.media import Audio, File, Image, Video
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput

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
        background=True,
        wait_for_completion=True,
        wait_timeout=1,
        wait_poll_interval=0.001,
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
    foreground = await submit("x", "go", wait=True, timeout=3, poll_interval=9, wait_for_completion=True)
    assert isinstance(foreground, cls)
    assert parse_qs(requests[0].content.decode()) == {
        "stream": ["false"],
        "message": ["go"],
        "wait": ["true"],
        "timeout": ["3"],
        "poll_interval": ["9"],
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
    replies.extend([httpx.Response(200, json={**IDS, "status": status, "content": "immediate"}), status])
    client = AgentOSClient(BASE)
    run = await getattr(client, f"run_{kind}")("x", "go", background=True, wait_for_completion=True)
    assert run.content == "immediate" and len(requests) == 1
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
        await client.run_team("x", "go", background=True, wait_for_completion=True)
    with pytest.raises(ValueError, match="different"):
        await client.get_team_run("x", **IDS)
    assert [r.method for r in requests] == ["POST", "GET"]


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [0, -1, True, float("nan"), float("inf"), "1"])
async def test_invalid_options_before_submit(wire, value):
    client = AgentOSClient(BASE)
    with pytest.raises(ValueError):
        await client.run_workflow("x", "go", background=True, wait_for_completion=True, wait_timeout=value)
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
            httpx.ConnectError("starting"),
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
    assert [req.headers.get("x-key") for req in requests[4:]] == ["sync", "private", "stream", None]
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
