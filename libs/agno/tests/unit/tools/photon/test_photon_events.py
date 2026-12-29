"""Photon events: what the stream and webhooks hand over, and which deliveries are refused.

The stream keeps a ``message.*`` event whose message cannot be answered (``message`` is unset) so its
cursor can move on; a webhook refuses such a ``message.received`` so the route can answer 400.
"""

import json
from typing import Any

import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")

from photon_api import WebhookVerificationError

from agno.tools.photon import PhotonApiVersionMismatch, PhotonEvent, PhotonMessage, parse_webhook
from tests.unit.tools.photon.support import (
    API_VERSION,
    HUMAN,
    LINE,
    PROJECT,
    SPACE,
    WEBHOOK_SECRET,
    event_json,
    signed,
)

GROUP = {
    "type": "group",
    "parts": [
        {"type": "text", "text": "look"},
        {"type": "attachment", "attachmentId": "pho_att_1"},
        {"type": "text", "text": "here"},
    ],
}


def without(raw: dict[str, Any], *path: str) -> dict[str, Any]:
    """``raw`` with the key at ``path`` removed."""
    target = raw
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    return raw


def test_event_carries_its_identity_position_and_message() -> None:
    raw = event_json(GROUP)

    event = PhotonEvent.from_api(raw, seq=7)

    assert (event.id, event.type, event.seq, event.project_id, event.raw) == (
        "evt_1",
        "message.received",
        7,
        PROJECT,
        raw,
    )
    assert event.message == PhotonMessage(
        id="pho_msg_evt_1", platform="imessage", space_id=SPACE, sender_id=HUMAN, agent_user_id=LINE, content=GROUP
    )
    assert (event.message.text(), event.message.attachment_ids()) == ("look\nhere", ["pho_att_1"])


@pytest.mark.parametrize(
    "raw",
    [
        without(event_json(), "data", "object", "sentBy"),
        event_json({"type": "group", "parts": [None]}, type="message.updated"),
        {"id": "evt_1", "type": "space.updated", "data": {"projectId": PROJECT, "object": {"id": SPACE}}},
    ],
    ids=["message-without-sender", "message-with-malformed-content", "not-a-message-event"],
)
def test_stream_keeps_events_without_an_answerable_message(raw: dict[str, Any]) -> None:
    event = PhotonEvent.from_api(raw, seq=1)

    assert event.id == "evt_1" and event.message is None


@pytest.mark.parametrize(
    "raw",
    [
        {**event_json(), "id": ""},
        {**event_json(), "type": ["message.received"]},
        {**event_json(), "data": ["not", "an", "object"]},
        {**event_json(), "data": {"projectId": PROJECT, "object": "pho_msg_1"}},
    ],
    ids=["empty-id", "type-not-a-string", "data-not-an-object", "object-not-an-object"],
)
def test_events_without_identity_or_data_are_refused(raw: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        PhotonEvent.from_api(raw, seq=1)


@pytest.mark.parametrize(
    "raw",
    [event_json(), event_json({"type": "group", "parts": [None]}, type="message.updated")],
    ids=["message-received", "other-message-event-with-unreadable-message"],
)
def test_webhook_returns_a_verified_event_of_the_project(raw: dict[str, Any]) -> None:
    body = json.dumps(raw).encode()

    event = parse_webhook(body, signed(body), WEBHOOK_SECRET, api_version=API_VERSION, expected_project_id=PROJECT)

    assert event == PhotonEvent.from_api(raw)


def test_webhook_with_a_foreign_signature_is_refused() -> None:
    body = json.dumps(event_json()).encode()
    other_secret = "whsec_" + "b3RoZXIta2V5"

    with pytest.raises(WebhookVerificationError):
        parse_webhook(body, signed(body, other_secret), WEBHOOK_SECRET, api_version=API_VERSION)


def test_webhook_signed_under_another_id_than_its_event_is_refused() -> None:
    body = json.dumps(event_json()).encode()

    with pytest.raises(WebhookVerificationError, match="does not match the event ID"):
        parse_webhook(body, signed(body, message_id="evt_other"), WEBHOOK_SECRET, api_version=API_VERSION)


@pytest.mark.parametrize(
    "body",
    [
        b"{",
        json.dumps({**event_json(), "data": ["not", "an", "object"]}).encode(),
        json.dumps({**event_json(), "data": {**event_json()["data"], "projectId": "pho_prj_other"}}).encode(),
        json.dumps(without(event_json(), "data", "object", "receivedBy")).encode(),
        json.dumps(event_json({"type": "text", "text": ["not", "text"]})).encode(),
        json.dumps(without(event_json(), "apiVersion")).encode(),
        json.dumps(without(event_json(), "source")).encode(),
        json.dumps(without(event_json(), "timestamp")).encode(),
        b"[]",
    ],
    ids=[
        "bad-json",
        "envelope-shape",
        "other-project",
        "missing-routing-id",
        "malformed-content",
        "no-api-date",
        "no-event-source",
        "no-event-timestamp",
        "not-an-envelope",
    ],
)
def test_webhook_refuses_a_message_it_cannot_answer(body: bytes) -> None:
    with pytest.raises(ValueError) as raised:
        parse_webhook(body, signed(body), WEBHOOK_SECRET, api_version=API_VERSION, expected_project_id=PROJECT)

    assert not isinstance(raised.value, PhotonApiVersionMismatch)


def test_webhook_on_another_api_date_is_a_mismatch_before_its_shape_is_read() -> None:
    # The other date's envelope need not have this date's shape, so only the date decides.
    body = json.dumps({"id": "evt_1", "type": "message.received", "apiVersion": "2027-01-15"}).encode()

    with pytest.raises(PhotonApiVersionMismatch, match="destination") as raised:
        parse_webhook(body, signed(body), WEBHOOK_SECRET, api_version=API_VERSION, expected_project_id=PROJECT)

    assert (raised.value.expected, raised.value.actual) == (API_VERSION, "2027-01-15")
