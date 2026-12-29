"""Photon events as delivered by the event stream or a signed webhook.

One validation, two policies: ``PhotonMessage.from_api`` decides whether a message carries the
identity and content needed to answer it. The event stream keeps an event whose message fails that
check, with ``message`` unset, so its cursor can move past it; ``parse_webhook`` rejects such a
``message.received`` outright, so the HTTP route can answer 400.

The SDK reads verified webhooks for the client's API date. The stream checks the same date before
reading a delivery, because an event on another date can have another shape.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, Field

try:
    from photon_api import EventDecodeError, verify_webhook
except ImportError:
    raise ImportError("`photonhq-api` not installed. Please install using `pip install 'agno[photon]'`")

from agno.tools.photon._sdk import entry_point

__all__ = ["PhotonApiVersionMismatch", "PhotonEvent", "PhotonMessage", "parse_webhook"]


class PhotonApiVersionMismatch(ValueError):
    """An event written for another API date than the client's.

    ``expected`` is the client's date and ``actual`` the event's. Photon writes each event for the
    date of the webhook destination or event stream subscription that delivers it.
    """

    def __init__(self, expected: str, actual: str) -> None:
        super().__init__(
            f"This Photon event is on API date {actual}, but the PhotonClient is on {expected}. The webhook "
            f"destination or event stream subscription that delivered it is on another date. Set the "
            f"destination's API date to {expected}, or move the client to {actual} once your code reads that date."
        )
        self.expected = expected
        self.actual = actual


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _related_id(record: Mapping[str, Any], name: str) -> str | None:
    relation = record.get(name)
    if relation is None:
        return None
    if not isinstance(relation, Mapping):
        raise ValueError(f"Malformed Photon message relationship: {name}")
    related = relation.get("id")
    return related if _nonempty_string(related) else None


def _content_parts(content: Any) -> list[dict[str, Any]]:
    if not isinstance(content, Mapping) or not _nonempty_string(content.get("type")):
        raise ValueError("Missing Photon message content type")
    parts = content.get("parts") if content["type"] == "group" else [content]
    if not isinstance(parts, list) or any(not isinstance(part, dict) for part in parts):
        raise ValueError("Malformed Photon message content")
    for part in parts:
        if part.get("type") == "text" and not isinstance(part.get("text"), str):
            raise ValueError("Malformed Photon message text")
        if part.get("type") == "attachment" and not _nonempty_string(part.get("attachmentId")):
            raise ValueError("Missing Photon attachment identity")
    return parts


class PhotonMessage(BaseModel):
    """The fields of a message needed to answer it. ``agent_user_id`` is the line that received it."""

    id: str
    platform: str
    space_id: str
    sender_id: str
    agent_user_id: str | None = None
    content: dict[str, Any] = Field(default_factory=dict)
    parent_message_id: str | None = None

    @classmethod
    def from_api(cls, message: Mapping[str, Any]) -> "PhotonMessage":
        """Validate a Photon message object. Raises ``ValueError`` when it cannot be answered."""
        space_id, sender_id = _related_id(message, "space"), _related_id(message, "sentBy")
        message_id, platform = message.get("id"), message.get("platform")
        if not (_nonempty_string(message_id) and _nonempty_string(platform) and space_id and sender_id):
            raise ValueError("Missing Photon message routing identity")
        _content_parts(message.get("content"))
        return cls(
            id=str(message_id),
            platform=str(platform),
            space_id=space_id,
            sender_id=sender_id,
            agent_user_id=_related_id(message, "receivedBy"),
            content=dict(message["content"]),
            parent_message_id=message.get("parentMessageId"),
        )

    @property
    def content_type(self) -> str:
        content_type: str = self.content.get("type", "")
        return content_type

    def text(self) -> str:
        """The text of a text message, or the text parts of a group joined by newlines."""
        return "\n".join(part["text"] for part in _content_parts(self.content) if part.get("type") == "text")

    def attachment_ids(self) -> list[str]:
        """Attachment ids of an attachment message, or of the attachment parts of a group."""
        return [part["attachmentId"] for part in _content_parts(self.content) if part.get("type") == "attachment"]


class PhotonEvent(BaseModel):
    """One Photon event.

    ``raw`` is the event exactly as delivered, for event types and fields this package does not
    model. ``message`` is set for ``message.*`` events whose message can be answered. ``seq`` is
    the stream position; webhook events have none.
    """

    id: str
    type: str
    seq: int | None = None
    project_id: str | None = None
    message: PhotonMessage | None = None
    raw: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_api(cls, event: Mapping[str, Any], seq: int | None = None) -> "PhotonEvent":
        """Read a delivered event. Raises ``ValueError`` only when the event has no identity or data."""
        if not isinstance(event, Mapping) or not all(_nonempty_string(event.get(key)) for key in ("id", "type")):
            raise ValueError("Malformed Photon event identity")
        data = event.get("data")
        data = {} if data is None else data
        if not isinstance(data, Mapping):
            raise ValueError("Malformed Photon event data")
        obj = data.get("object")
        obj = {} if obj is None else obj
        if not isinstance(obj, Mapping):
            raise ValueError("Malformed Photon event object")
        message = None
        if event["type"].startswith("message."):
            try:
                message = PhotonMessage.from_api(obj)
            except ValueError:
                message = None
        return cls(
            id=event["id"],
            type=event["type"],
            seq=seq,
            project_id=data.get("projectId"),
            message=message,
            raw=dict(event),
        )


def read_event(payload: Any, api_version: str, *, seq: int | None = None) -> PhotonEvent:
    """Read a Socket.IO delivery written for ``api_version``. Package-internal.

    Switch to the SDK's dated reader when it accepts deliveries from an authenticated socket
    owned by the caller. Raises ``PhotonApiVersionMismatch`` for another date and ``ValueError``
    for an envelope without one.
    """
    actual = payload.get("apiVersion") if isinstance(payload, Mapping) else None
    if not isinstance(actual, str) or not actual.strip():
        raise ValueError("Missing Photon event apiVersion")
    if actual != api_version:
        raise PhotonApiVersionMismatch(api_version, actual)
    return PhotonEvent.from_api(payload, seq=seq)


def parse_webhook(
    body: bytes, headers: Mapping[str, str], secret: str, *, api_version: str, expected_project_id: str | None = None
) -> PhotonEvent:
    """Verify a webhook signature and read its event for ``api_version``, optionally binding it to a project.

    Pass the client's ``api_version``. Raises ``WebhookVerificationError`` for an invalid signature or
    a ``webhook-id`` that is not the event's ``id``, ``PhotonApiVersionMismatch`` for an event on
    another date, and ``ValueError`` for a malformed event or a ``message.received`` that cannot be
    answered.
    """
    try:
        envelope = verify_webhook(body, headers, secret=secret)
        entry_point(api_version).parse_webhook_envelope(envelope)
    except EventDecodeError as error:
        failure = error.failure
        if failure.kind == "versionMismatch" and failure.actual.strip():
            raise PhotonApiVersionMismatch(failure.expected, failure.actual) from None
        raise ValueError(f"Malformed Photon webhook event: {error}") from None
    # Preserve the signed JSON in PhotonEvent.raw, including fields the SDK does not model.
    payload = json.loads(body)
    event = PhotonEvent.from_api(payload)
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("object"), dict):
        raise ValueError("Malformed Photon webhook envelope")
    project_id = data.get("projectId")
    if not _nonempty_string(project_id) or (expected_project_id is not None and project_id != expected_project_id):
        raise ValueError("Photon webhook project does not match the configured project")
    if event.type == "message.received" and (event.message is None or not event.message.agent_user_id):
        raise ValueError("Missing Photon message routing identity")
    return event
