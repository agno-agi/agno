"""Tool results for the model: the error shape, the hints that go with error codes, and the
projections that trim Photon API objects to the fields a model acts on."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class PhotonToolError(Exception):
    """An error the toolkit returns to the model instead of raising.

    ``status`` and ``request_id`` are only set for errors that come from the Photon API.
    """

    def __init__(
        self,
        code: str,
        message: str,
        hint: str | None = None,
        status: int | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = (
            hint if hint is not None else HINTS.get(code, NOT_FOUND_HINT if code.endswith("_NOT_FOUND") else None)
        )
        self.status = status
        self.request_id = request_id

    def to_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        for key, value in (("hint", self.hint), ("status", self.status), ("request_id", self.request_id)):
            if value is not None:
                error[key] = value
        return {"error": error}


HINTS: dict[str, str] = {
    "INVALID_INPUT": "Fix the arguments and call the tool again.",
    "SENDER_UNRESOLVED": (
        "The project has no single agent user for this space. Set agent_user_id on PhotonTools. "
        "On email, call create_or_get_user once with the sending address on the project's connected "
        "domain, such as agent@example.com, to create it. On other platforms, connect a line in the "
        "Photon dashboard."
    ),
    "FILE_NOT_FOUND": "Pass the path of an existing file in a permitted directory.",
    "ATTACHMENT_FETCH_FAILED": "Check that the URL serves the file, or send the link as text.",
    "ATTACHMENT_TOO_LARGE": "Send a smaller file, or send a link to it as text.",
    "UNSUPPORTED_CONTENT": "This platform does not support that content. Send text instead.",
    "OPERATION_UNAVAILABLE": "This platform cannot do that. On Telegram, wait for the user to message first.",
    "SPACE_NOT_SENDABLE": (
        "The line cannot send to this space yet. On a shared iMessage line, the person must message it first."
    ),
    "NOT_AUTHENTICATED": "Check the API key or token provider the PhotonClient was created with.",
    "OUTSIDE_CONVERSATION": (
        "Answer in the conversation from the photon context. While it answers a message, this agent "
        "cannot read or message other conversations, find users, or start conversations."
    ),
    "RESPONSE_INVALID": (
        "Photon answered in a shape this package does not understand. The request may have succeeded; "
        "read the result before retrying, and upgrade agno."
    ),
}

NOT_FOUND_HINT = "Check the id. Ids come from earlier tool results or the inbound message context."


# ---------------------------------------------------------------------------
# Projections: Photon API objects -> compact results for the model.
# Photon field names are kept; ids of nested objects are folded in, and fields the
# model does not act on (projectId, details, metadata, null values) are dropped.
# ---------------------------------------------------------------------------


def _pick(source: Mapping[str, Any], keys: list[str]) -> dict[str, Any]:
    return {key: source[key] for key in keys if source.get(key) is not None}


def project_user(user: Mapping[str, Any]) -> dict[str, Any]:
    return _pick(user, ["id", "platform", "kind", "handle", "createdAt"])


def project_space(space: Mapping[str, Any], timestamp: str = "createdAt") -> dict[str, Any]:
    return _pick(space, ["id", "platform", "kind", "participantIds", timestamp])


def _participant(user: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return _pick(user, ["id", "handle", "kind"]) if user else None


def space_id_of(message: Mapping[str, Any]) -> str | None:
    """The id of the space a Photon message belongs to."""
    space_id = (message.get("space") or {}).get("id")
    return space_id if isinstance(space_id, str) and space_id else None


def project_message(message: Mapping[str, Any], detail: bool = False) -> dict[str, Any]:
    """Project a message; ``detail`` adds the fields only ``get_message`` returns."""
    result = _pick(message, ["id", "platform", "status"])
    if space_id := space_id_of(message):
        result["spaceId"] = space_id
    sent_by = _participant(message.get("sentBy"))
    if sent_by:
        result["sentBy"] = sent_by
    keys = ["content", "parentMessageId", "createdAt"]
    if detail:
        received_by = _participant(message.get("receivedBy"))
        if received_by:
            result["receivedBy"] = received_by
        keys += ["timestamps", "failure", "updatedAt"]
    result.update(_pick(message, keys))
    return result


def project_sent(message: Mapping[str, Any]) -> dict[str, Any]:
    result = _pick(message, ["id", "platform", "status"])
    if space_id := space_id_of(message):
        result["spaceId"] = space_id
    result.update(_pick(message, ["parentMessageId", "failure", "createdAt"]))
    return result


def project_attachment(attachment: Mapping[str, Any]) -> dict[str, Any]:
    return _pick(attachment, ["id", "filename", "contentType", "sizeBytes", "metadata"])


def project_page(page: Mapping[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {"items": items}
    if page.get("nextPageToken"):
        result["nextPageToken"] = page["nextPageToken"]
    return result
