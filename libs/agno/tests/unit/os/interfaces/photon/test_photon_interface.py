"""Photon: the AgentOS surface for webhooks and the event stream."""

import asyncio
import json
import logging
from typing import Any, cast

import httpx
import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")

from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.os import AgentOS
from agno.os.interfaces.photon import EventStreamTransport, Photon, Transport, WebhookTransport
from agno.team import Team
from agno.tools.photon import PhotonClient
from tests.unit.tools.photon.http_mock import MockRouter
from tests.unit.tools.photon.support import (
    API_KEY,
    API_VERSION,
    PROJECT,
    WEBHOOK_SECRET,
    ClientFactory,
    FakeEntity,
    LoopbackStream,
    ScriptedModel,
    WatchedCursor,
    api_url,
    event_json,
    message_json,
    signed,
)

TIMEOUT = 5.0


def watch_close(client: PhotonClient, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record calls to the client's close and aclose, which still run."""
    calls: list[str] = []
    close, aclose = client.close, client.aclose

    def recording_close() -> None:
        calls.append("close")
        close()

    async def recording_aclose() -> None:
        calls.append("aclose")
        await aclose()

    monkeypatch.setattr(client, "close", recording_close)
    monkeypatch.setattr(client, "aclose", recording_aclose)
    return calls


async def astart_raises(interface: Photon) -> Exception:
    """Call astart until it raises: a listener that just failed takes a moment to finish."""

    async def attempt() -> Exception:
        while True:
            try:
                await interface.astart()
            except Exception as error:
                return error
            await asyncio.sleep(0)

    return await asyncio.wait_for(attempt(), TIMEOUT)


@pytest.mark.parametrize(
    "entities,transport,error",
    [
        ({}, EventStreamTransport(), "exactly one"),
        ({"agent": FakeEntity().agent, "team": cast(Team, FakeEntity())}, EventStreamTransport(), "exactly one"),
        ({"agent": FakeEntity().agent}, WebhookTransport(), "PHOTON_WEBHOOK_SECRET"),
        ({"agent": FakeEntity().agent}, WebhookTransport(secret="b3RoZXIta2V5"), "starts with whsec_"),
    ],
    ids=["no-entity", "two-entities", "webhook-without-secret", "webhook-secret-not-whsec"],
)
def test_interface_needs_one_entity_and_a_webhook_secret(
    client: PhotonClient, entities: dict[str, Any], transport: Transport, error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        Photon(**entities, client=client, transport=transport)


@pytest.mark.parametrize(
    "transport,paths,authenticates_own_requests",
    [(EventStreamTransport(), [], False), (WebhookTransport(), ["/photon/webhook"], True)],
    ids=["event-stream", "webhook"],
)
def test_transport_decides_the_routes_and_who_authenticates_them(
    client: PhotonClient,
    monkeypatch: pytest.MonkeyPatch,
    transport: Transport,
    paths: list[str],
    authenticates_own_requests: bool,
) -> None:
    monkeypatch.setenv("PHOTON_WEBHOOK_SECRET", WEBHOOK_SECRET)

    interface = Photon(FakeEntity().agent, client=client, transport=transport)

    assert [getattr(route, "path", None) for route in interface.get_router().routes] == paths
    assert interface.authenticates_own_requests is authenticates_own_requests


@pytest.mark.parametrize(
    "raw,secret,status",
    [
        (event_json(), WEBHOOK_SECRET, 204),
        (event_json(), "whsec_" + "b3RoZXIta2V5", 401),
        (event_json(receiver_id=None), WEBHOOK_SECRET, 400),
    ],
    ids=["signed-event", "foreign-signature", "unanswerable-message"],
)
def test_webhook_is_the_only_route_outside_agentos_auth_and_answers_verified_events(
    client: PhotonClient,
    photon: MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    raw: dict[str, Any],
    secret: str,
    status: int,
) -> None:
    monkeypatch.setenv("OS_SECURITY_KEY", "agent-os-key")
    replies = photon.post(api_url("/messages")).respond(202, json=message_json())
    agent = Agent(name="answers", model=ScriptedModel([]))
    interface = Photon(agent, client=client, transport=WebhookTransport(secret=WEBHOOK_SECRET))
    app = AgentOS(agents=[agent], interfaces=[interface], telemetry=False).get_app()
    body = json.dumps(raw).encode()

    with TestClient(app) as http:
        assert http.get("/agents").status_code == 401
        response = http.post("/photon/webhook", content=body, headers=signed(body, secret))

    assert response.status_code == status
    answers = [json.loads(call.request.content)["content"]["text"] for call in replies.calls]
    assert answers == (["done"] if status == 204 else [])


def test_webhook_on_another_api_date_answers_400_and_logs_an_error(
    client: PhotonClient, photon: MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    replies = photon.post(api_url("/messages")).respond(202, json=message_json())
    entity = FakeEntity()
    interface = Photon(entity.agent, client=client, transport=WebhookTransport(secret=WEBHOOK_SECRET))
    app = AgentOS(agents=[Agent(name="unused", model=ScriptedModel([]))], interfaces=[interface], telemetry=False)
    body = json.dumps({**event_json(), "apiVersion": "2027-01-15"}).encode()

    with TestClient(app.get_app()) as http:
        response = http.post("/photon/webhook", content=body, headers=signed(body))

    assert response.status_code == 400
    assert entity.runs == [] and not replies.called
    [logged] = [record for record in caplog.records if record.getMessage().startswith("Photon webhook refused")]
    assert logged.levelno == logging.ERROR
    assert "2027-01-15" in logged.getMessage() and API_VERSION in logged.getMessage()


def test_webhook_resends_a_reply_photon_could_not_take_without_running_again(
    client: PhotonClient, photon: MockRouter
) -> None:
    # Photon does not deliver the event again after the 204, so the interface retries the send itself.
    replies = photon.post(api_url("/messages")).mock(
        side_effect=[httpx.Response(500, json={"code": "INTERNAL"}), httpx.Response(202, json=message_json())]
    )
    entity = FakeEntity()
    interface = Photon(entity.agent, client=client, transport=WebhookTransport(secret=WEBHOOK_SECRET))
    app = AgentOS(agents=[Agent(name="unused", model=ScriptedModel([]))], interfaces=[interface], telemetry=False)
    body = json.dumps(event_json()).encode()

    with TestClient(app.get_app()) as http:
        assert http.post("/photon/webhook", content=body, headers=signed(body)).status_code == 204

    assert len(entity.runs) == 1
    keys = [call.request.headers["idempotency-key"] for call in replies.calls]
    assert keys == ["evt_1.reply", "evt_1.reply"]


@pytest.mark.parametrize("ownership", ["borrowed", "owned"])
async def test_event_stream_answers_between_astart_and_aclose(
    make_client: ClientFactory, photon: MockRouter, monkeypatch: pytest.MonkeyPatch, ownership: str
) -> None:
    async with LoopbackStream() as server:
        replies = photon.post(api_url("/messages", server.base_url)).respond(202, json=message_json())
        if ownership == "owned":
            owned = (("PHOTON_PROJECT_ID", PROJECT), ("PHOTON_API_KEY", API_KEY), ("PHOTON_API_VERSION", API_VERSION))
            for name, value in owned:
                monkeypatch.setenv(name, value)
            monkeypatch.setenv("PHOTON_API_URL", server.base_url)
            client = None
        else:
            client = make_client(base_url=server.base_url)
        entity = FakeEntity()
        cursor = WatchedCursor()
        transport = EventStreamTransport(cursor_store=cursor, batch_window_seconds=0)
        interface = Photon(entity.agent, client=client, transport=transport)
        closes = watch_close(interface.client, monkeypatch)
        server.release_ack.clear()

        starting = asyncio.create_task(interface.astart())
        try:
            sid, _ = await server.subscribed()
            assert not starting.done()
            server.release_ack.set()
            await asyncio.wait_for(starting, TIMEOUT)
            await server.deliver(sid, event_json(), 1)
            await cursor.reaches(1)
        finally:
            await interface.aclose()

        assert await asyncio.wait_for(server.disconnects.get(), TIMEOUT) == sid
    assert len(entity.runs) == replies.call_count == 1
    assert sorted(closes) == (["aclose", "close"] if ownership == "owned" else [])


@pytest.mark.parametrize("stops", ["before subscribing", "after starting"])
async def test_a_stream_that_stops_makes_astart_raise_and_leaves_a_borrowed_client_open(
    make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch, stops: str
) -> None:
    async with LoopbackStream() as server:
        client = make_client(base_url=server.base_url)
        closes = watch_close(client, monkeypatch)
        interface = Photon(FakeEntity().agent, client=client)
        try:
            if stops == "before subscribing":
                server.ack = {"ok": False, "error": {"code": "forbidden"}}
            else:
                await asyncio.wait_for(interface.astart(), TIMEOUT)
                sid, _ = await server.subscribed()
                await server.fail(sid, code="protocol_violation", message="bad cursor", fatal=True, retryable=False)
            assert isinstance(await astart_raises(interface), RuntimeError)
        finally:
            await interface.aclose()

    assert closes == []


def test_interface_passes_reach_to_its_responder(make_client: ClientFactory) -> None:
    interface = Photon(agent=FakeEntity().agent, client=make_client(), reach="project")
    assert interface.responder.reach == "project"
