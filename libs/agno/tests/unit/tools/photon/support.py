"""Test doubles and fixtures for the Photon toolkit and interface tests.

Photon API responses are JSON that the real SDK validates, so the fixtures here are shaped like
what the service returns. The entity is a fake with Agno's ``arun`` call shape. The event stream is
a local Socket.IO server speaking Photon's protocol.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import tempfile
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import socketio
from aiohttp import web
from aiohttp.test_utils import TestServer

from agno.agent import Agent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.tools.photon import MemoryCursorStore, PhotonClient
from tests.unit.tools.photon.http_mock import MockRouter, mock_httpx

PROJECT = "pho_prj_1"
API_KEY = "pho_sk_test"
BASE_URL = "https://photon.test"
API_VERSION = "2026-07-01"
LINE = "pho_usr_line"
"""The agent user that received the inbound message."""
HUMAN = "pho_usr_bob"
SPACE = "pho_spc_1"
NOW = "2026-07-01T00:00:00Z"
MAX_ATTACHMENT_BYTES = 100 * 1024 * 1024
WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"webhook-signing-key").decode()
PNG = b"\x89PNG\r\n\x1a\n" + b"png-body"
TEXT = {"type": "text", "text": "hi", "format": "plain"}

JSON = dict[str, Any]
ClientFactory = Callable[..., PhotonClient]
"""Builds a client for the test project; keyword arguments override the constructor's."""


def api_url(path: str, base_url: str = BASE_URL, project: str = PROJECT) -> str:
    return f"{base_url}/v1/projects/{project}{path}"


# -- Photon API objects ------------------------------------------------------------


def user_json(
    user_id: str,
    *,
    kind: str = "human",
    platform: str = "imessage",
    handle: str = "+15551112222",
    resource_id: str | None = None,
) -> JSON:
    return {
        "id": user_id,
        "platform": platform,
        "kind": kind,
        "handle": handle,
        "projectId": PROJECT,
        "details": {"resourceId": resource_id} if resource_id else {},
        "metadata": {},
        "createdAt": NOW,
        "updatedAt": NOW,
    }


def space_json(
    space_id: str = SPACE, participant_ids: tuple[str, ...] = (LINE, HUMAN), platform: str = "imessage"
) -> JSON:
    return {
        "id": space_id,
        "platform": platform,
        "kind": "direct",
        "participantIds": list(participant_ids),
        "projectId": PROJECT,
        "details": {},
        "metadata": {},
        "name": None,
        "avatar": None,
        "background": None,
        "reads": [],
        "createdAt": NOW,
        "updatedAt": NOW,
    }


def _user_snapshot(user_id: str, kind: str) -> JSON:
    return {
        "id": user_id,
        "platform": "imessage",
        "kind": kind,
        "handle": "+15551112222",
        "projectId": PROJECT,
        "details": {},
        "metadata": {},
    }


def message_json(
    message_id: str = "pho_msg_1",
    *,
    space_id: str = SPACE,
    sender_id: str = LINE,
    receiver_id: str | None = None,
    content: Mapping[str, Any] | None = None,
    platform: str = "imessage",
) -> JSON:
    """A message the line sent, as ``send_message`` and the message reads return it."""
    message: JSON = {
        "id": message_id,
        "platform": platform,
        "status": "accepted",
        "projectId": PROJECT,
        "space": {
            "id": space_id,
            "platform": platform,
            "kind": "direct",
            "participantIds": [LINE, HUMAN],
            "projectId": PROJECT,
            "details": {},
            "metadata": {},
        },
        "sentBy": _user_snapshot(sender_id, "agent" if sender_id == LINE else "human"),
        "content": dict(content or {"type": "text", "text": "hi", "format": "plain"}),
        "acceptance": {"code": "delivery_confirmation_unavailable", "message": "No receipts on this line."},
        "timestamps": {"acceptedAt": NOW, "dispatchedAt": NOW},
        "metadata": {},
        "createdAt": NOW,
        "updatedAt": NOW,
        "deletedAt": None,
    }
    if receiver_id is not None:
        message["receivedBy"] = _user_snapshot(receiver_id, "human")
    return message


def typing_json(typing: bool) -> JSON:
    """The typing message ``send_message`` returns for a typing indicator."""
    record = message_json("pho_msg_typing", content={"type": "typing", "active": typing})
    del record["acceptance"]
    return {**record, "status": "dispatched", "timestamps": {"dispatchedAt": NOW}}


def attachment_json(
    attachment_id: str = "pho_att_1", *, filename: str | None = "a.png", content_type: str = "image/png", size: int = 3
) -> JSON:
    attachment: JSON = {
        "id": attachment_id,
        "contentType": content_type,
        "sizeBytes": size,
        "projectId": PROJECT,
        "createdAt": NOW,
        "updatedAt": NOW,
    }
    if filename is not None:
        attachment["filename"] = filename
    return attachment


def resource_json(resource_id: str) -> JSON:
    return {
        "id": resource_id,
        "type": "email_domain",
        "state": "active",
        "abilities": [],
        "detail": {},
        "projectId": PROJECT,
        "createdAt": NOW,
        "updatedAt": NOW,
    }


def page(items: list[JSON], next_page_token: str | None = None) -> JSON:
    result: JSON = {"items": items}
    if next_page_token:
        result["nextPageToken"] = next_page_token
    return result


def problem(status: int, request_id: str | None = None, **body: Any) -> httpx.Response:
    """A Photon error response."""
    headers = {"x-request-id": request_id} if request_id else {}
    return httpx.Response(status, json=body, headers={"content-type": "application/problem+json", **headers})


# -- Photon events ----------------------------------------------------------------


def event_json(
    content: Mapping[str, Any] = TEXT,
    *,
    event_id: str = "evt_1",
    type: str = "message.received",
    sender_id: str = HUMAN,
    receiver_id: str | None = LINE,
    space_id: str = SPACE,
    platform: str = "imessage",
) -> JSON:
    """A Photon event envelope as the event stream and webhooks deliver it."""
    message = message_json(
        f"pho_msg_{event_id}", platform=platform, space_id=space_id, sender_id=sender_id, content=content
    )
    del message["acceptance"]
    message.update(status="received", timestamps={"receivedAt": NOW})
    if receiver_id is not None:
        message["receivedBy"] = _user_snapshot(receiver_id, "agent")
    return {
        "id": event_id,
        "type": type,
        "apiVersion": API_VERSION,
        "source": f"{platform}.photon",
        "timestamp": NOW,
        "data": {"projectId": PROJECT, "object": message},
    }


def signed(body: bytes, secret: str = WEBHOOK_SECRET, message_id: str | None = None) -> dict[str, str]:
    """Standard Webhooks signature headers for ``body``. Photon's ``webhook-id`` is the event's ``id``."""
    if message_id is None:
        try:
            event = json.loads(body)
        except ValueError:
            event = None
        message_id = event["id"] if isinstance(event, dict) and isinstance(event.get("id"), str) else "msg_1"
    timestamp = str(int(time.time()))
    key = base64.b64decode(secret.removeprefix("whsec_"))
    digest = hmac.new(key, f"{message_id}.{timestamp}.".encode() + body, hashlib.sha256).digest()
    return {
        "webhook-id": message_id,
        "webhook-timestamp": timestamp,
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
    }


# -- the entity -------------------------------------------------------------------


@dataclass
class RunResult:
    """The fields of an Agno run output that the responder reads."""

    content: Any = "hello back"
    status: str = "COMPLETED"
    is_paused: bool = False


class FakeEntity:
    """Records each run. ``during_run`` lets a test call tools or raise inside the run."""

    def __init__(
        self, result: RunResult | None = None, during_run: Callable[[JSON], Awaitable[None]] | None = None
    ) -> None:
        self.result = result or RunResult()
        self.during_run = during_run
        self.runs: list[JSON] = []

    async def arun(self, input: str, **kwargs: Any) -> RunResult:
        run = {"input": input, **kwargs}
        self.runs.append(run)
        if self.during_run is not None:
            await self.during_run(run)
        return self.result

    @property
    def agent(self) -> Agent:
        """This fake, typed as the Agent it stands in for."""
        return cast(Agent, self)


class ScriptedModel(Model):
    """Makes the given tool calls, one per turn, then answers "done". No provider, no network."""

    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        super().__init__(id="scripted", name="scripted", provider="test")
        self.calls = calls
        self.turn = 0

    def __deepcopy__(self, memo: dict[int, Any]) -> "ScriptedModel":
        return ScriptedModel(self.calls)

    def _next(self) -> ModelResponse:
        self.turn += 1
        if self.turn > len(self.calls):
            return ModelResponse(role="assistant", content="done")
        name, arguments = self.calls[self.turn - 1]
        call = {
            "id": f"call_{self.turn}",
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }
        return ModelResponse(role="assistant", tool_calls=[call])

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next()

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next()

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._next()

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self._next()

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return cast(ModelResponse, response)

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return cast(ModelResponse, response)


# -- cursor store and event stream ------------------------------------------------


class WatchedCursor(MemoryCursorStore):
    """A memory cursor store a test can wait on."""

    def __init__(self, seq: int = 0) -> None:
        super().__init__(seq)
        self._changed = asyncio.Event()

    async def save(self, seq: int) -> None:
        await super().save(seq)
        self._changed.set()

    async def reaches(self, seq: int, timeout: float = 5.0) -> None:
        async def wait() -> None:
            while self.seq != seq:
                self._changed.clear()
                await self._changed.wait()

        await asyncio.wait_for(wait(), timeout)


class LoopbackStream:
    """Photon's event stream protocol on a local Socket.IO server.

    ``ack`` is the subscribe acknowledgement; clear ``release_ack`` to hold it. ``burst`` holds
    deliveries sent on the next subscription before its acknowledgement, so the client has them
    all queued when it starts handing events over. ``ack_errors`` are ``delivery_error`` frames sent
    just before the acknowledgement, the way Photon reports a refused subscription.
    """

    def __init__(self) -> None:
        self.sio = socketio.AsyncServer(async_mode="aiohttp", monitor_clients=False)
        app = web.Application()
        self.sio.attach(app, socketio_path=f"/v1/projects/{PROJECT}/events/ws")
        self.server = TestServer(app)
        self.authorizations: list[str | None] = []
        self.subscriptions: asyncio.Queue[tuple[str, JSON]] = asyncio.Queue()
        self.disconnects: asyncio.Queue[str] = asyncio.Queue()
        self.ack: JSON = {"ok": True, "connectionId": "conn_1"}
        self.release_ack = asyncio.Event()
        self.release_ack.set()
        self.burst: list[tuple[Any, Any]] = []
        self.ack_errors: list[JSON] = []
        self.refuse = False

        async def connect(sid: str, environ: JSON, auth: Any = None) -> bool:
            self.authorizations.append(environ.get("HTTP_AUTHORIZATION"))
            return not self.refuse

        async def subscribe(sid: str, data: JSON) -> JSON:
            self.subscriptions.put_nowait((sid, data))
            burst, self.burst = self.burst, []
            for event, meta in burst:
                await self.sio.emit("delivery", (event, meta), to=sid)
            await self.release_ack.wait()
            for error in self.ack_errors:
                await self.sio.emit("delivery_error", error, to=sid)
            return self.ack

        async def disconnect(sid: str, *reason: Any) -> None:
            self.disconnects.put_nowait(sid)

        self.sio.on("connect", connect)
        self.sio.on("subscribe", subscribe)
        self.sio.on("disconnect", disconnect)

    @property
    def base_url(self) -> str:
        return str(self.server.make_url("")).rstrip("/")

    async def __aenter__(self) -> "LoopbackStream":
        await self.server.start_server()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.server.close()

    async def subscribed(self, timeout: float = 5.0) -> tuple[str, JSON]:
        """The next subscription: the connection id and the subscribe payload."""
        return await asyncio.wait_for(self.subscriptions.get(), timeout)

    async def deliver(self, sid: str, event: Any, seq: Any) -> None:
        await self.sio.emit("delivery", (event, {"seq": seq}), to=sid)

    async def fail(self, sid: str, **error: Any) -> None:
        await self.sio.emit("delivery_error", error, to=sid)


# -- fixtures ------------------------------------------------------------------------
# The conftest of each Photon test folder registers these; clean_environment is autouse there.

PHOTON_ENVIRONMENT = (
    "PHOTON_PROJECT_ID",
    "PHOTON_API_KEY",
    "PHOTON_API_VERSION",
    "PHOTON_API_URL",
    "PHOTON_AGENT_USER_ID",
    "PHOTON_WEBHOOK_SECRET",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No PHOTON_* variables from the developer's shell, no Agno telemetry, and temporary directories
    inside tmp_path."""
    for name in PHOTON_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


@pytest.fixture
def photon(monkeypatch: pytest.MonkeyPatch) -> MockRouter:
    """Every HTTP request httpx makes: the Photon API and attachment origins. Unrouted requests fail."""
    return mock_httpx(monkeypatch)


@pytest.fixture
async def make_client() -> AsyncIterator[ClientFactory]:
    """Build clients for the test project and close them afterwards."""
    clients: list[PhotonClient] = []

    def make(**overrides: Any) -> PhotonClient:
        options: dict[str, Any] = {
            "project_id": PROJECT,
            "api_version": API_VERSION,
            "auth": API_KEY,
            "base_url": BASE_URL,
            **overrides,
        }
        client = PhotonClient(options.pop("project_id"), **options)
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()
        await client.aclose()


@pytest.fixture
def client(make_client: ClientFactory) -> PhotonClient:
    return make_client()
