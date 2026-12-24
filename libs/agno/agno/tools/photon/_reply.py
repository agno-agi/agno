"""The reply scope: lets Photon tools called during a run know which inbound message they answer.

``PhotonResponder`` opens a scope around the entity run. ``PhotonTools`` looks it up for the space
it sends to; inside the scope it sends as the line that received the message, derives a stable
idempotency key from the event and the content, and marks the event as replied, so the
responder does not send the run's final answer a second time. With ``reach="conversation"`` the
scope also confines the tools to that conversation, also for tasks the run leaves behind; the
checks themselves are in ``PhotonTools``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Literal

Reach = Literal["conversation", "project"]
"""What Photon tools may act on while a run answers a message: that conversation, or the whole project."""


@dataclass(frozen=True)
class ReplyTarget:
    """Where a reply to one inbound message goes, and who sends it."""

    event_id: str
    space_id: str
    agent_user_id: str


def event_key(event_id: str, suffix: str) -> str:
    """An idempotency key derived from an event, within Photon's 1 to 255 printable ASCII limit."""
    if len(event_id) > 200 or any(not 33 <= ord(character) <= 126 for character in event_id):
        event_id = hashlib.sha256(event_id.encode()).hexdigest()
    return f"{event_id}.{suffix}"


_Content = tuple[str | None, str]
"""A run id and a content signature: the sends one claim counts."""


@dataclass(frozen=True)
class KeyClaim:
    key: str
    content: _Content
    occurrence: int


@dataclass
class ReplyScope:
    target: ReplyTarget
    project_id: str
    reach: Reach = "conversation"
    is_active: bool = True
    replied: bool = False
    _counts: dict[_Content, int] = field(default_factory=dict)
    _released: dict[_Content, set[int]] = field(default_factory=dict)
    _attachments: set[str] = field(default_factory=set)
    _lock: Lock = field(default_factory=Lock)

    def see_attachments(self, attachment_ids: Iterable[str]) -> None:
        """Record attachments known to belong to this conversation; only those may be opened."""
        with self._lock:
            self._attachments.update(attachment_ids)

    def has_seen_attachment(self, attachment_id: str) -> bool:
        with self._lock:
            return attachment_id in self._attachments

    def mark_replied(self) -> None:
        self.replied = True

    def claim_key(self, payload: Mapping[str, Any], run_id: str | None) -> KeyClaim:
        """An idempotency key for a send: the same content sent again in the same run gets a new key,
        while a redelivered event that repeats the same sends reuses the same keys. A key released
        after a send that may not have arrived is claimed again first, so retrying that send cannot
        deliver it twice."""
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        signature = hashlib.sha256(canonical.encode()).hexdigest()[:16]
        content = run_id, signature
        with self._lock:
            released = self._released.get(content)
            if released:
                occurrence = min(released)
                released.discard(occurrence)
            else:
                occurrence = self._counts.get(content, 0) + 1
                self._counts[content] = occurrence
        return KeyClaim(event_key(self.target.event_id, f"{signature}.{occurrence}"), content, occurrence)

    def release_key(self, claim: KeyClaim) -> None:
        """Return a key whose send failed for a transient reason, for the retry of that send."""
        with self._lock:
            self._released.setdefault(claim.content, set()).add(claim.occurrence)


_current: ContextVar[ReplyScope | None] = ContextVar("photon_reply", default=None)


@contextmanager
def reply_scope(
    target: ReplyTarget, project_id: str, reach: Reach, attachment_ids: Iterable[str] = ()
) -> Iterator[ReplyScope]:
    """Share one reply scope with the tool calls of the entity run inside this block.

    ``attachment_ids`` are the attachments of the messages being answered.
    """
    scope = ReplyScope(target, project_id, reach)
    scope.see_attachments(attachment_ids)
    token = _current.set(scope)
    try:
        yield scope
    finally:
        scope.is_active = False
        _current.reset(token)


def current_scope() -> ReplyScope | None:
    """The scope of the run this code is part of, if any, even after the run ended: a task the run
    started keeps the run's limits."""
    return _current.get()


def current_reply(project_id: str, space_id: str) -> ReplyScope | None:
    """The open scope that replies in this project's space, if any. A send after the run ended is not
    the run's reply."""
    scope = current_scope()
    if scope is not None and scope.is_active and scope.project_id == project_id and scope.target.space_id == space_id:
        return scope
    return None
