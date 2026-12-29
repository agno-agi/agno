"""What PhotonTools may act on while a run answers a message with ``reach="conversation"``.

The reply scope says which conversation a run answers; ``Confinement`` decides, call by call, whether
a tool stays inside it. A refused call raises ``OUTSIDE_CONVERSATION`` before anything changes in
Photon. Outside such a scope every check passes. A scope keeps confining after its run ends, for
tasks the run left behind.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any

from agno.tools.photon._api import Api, Plan
from agno.tools.photon._attachments import AttachmentSource, ReadAttachment
from agno.tools.photon._reply import ReplyScope, current_scope
from agno.tools.photon._results import PhotonToolError, space_id_of
from agno.tools.photon.events import PhotonMessage
from agno.tools.photon.models import EmailOptions

_SAFE_NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _outside(tool: str, scope: ReplyScope, detail: str = "") -> PhotonToolError:
    return PhotonToolError(
        "OUTSIDE_CONVERSATION",
        f"While answering a message, {tool} can act only on that conversation ({scope.target.space_id}).{detail}",
    )


class Confinement:
    """The checks for one toolkit: its project, its API, and its download directory."""

    def __init__(self, project_id: str, api: Api, attachment_dir: Path) -> None:
        self._project_id = project_id
        self._api = api
        self._attachment_dir = attachment_dir

    @staticmethod
    def scope() -> ReplyScope | None:
        """The scope of the run this call belongs to, when it confines the tools to one conversation."""
        scope = current_scope()
        return scope if scope is not None and scope.reach == "conversation" else None

    def default_space(self) -> str | None:
        """The conversation a call without a space acts on: the one being answered, if confined."""
        scope = self.scope()
        return scope.target.space_id if scope is not None else None

    def require_space(self, tool: str, space_id: str | None) -> None:
        scope = self.scope()
        if scope is not None and (self._project_id, space_id) != (scope.project_id, scope.target.space_id):
            raise _outside(tool, scope)

    def refuse(self, tool: str) -> None:
        """For tools that reach beyond any one conversation."""
        scope = self.scope()
        if scope is not None:
            raise _outside(tool, scope)

    def admit_messages(self, tool: str, messages: Sequence[Mapping[str, Any]]) -> None:
        """Refuse messages read from another conversation, and let the agent open the attachments of the rest."""
        scope = self.scope()
        if scope is None:
            return
        for message in messages:
            self.require_space(tool, space_id_of(message))
        for message in messages:
            with suppress(ValueError):
                scope.see_attachments(PhotonMessage.from_api(message).attachment_ids())

    def require_message(self, tool: str, message_id: str) -> Plan[None]:
        """Read where a message is before acting on it by id."""
        if self.scope() is not None:
            message = yield from self._api.request("get_message", path={"messageId": message_id})
            self.require_space(tool, space_id_of(message))

    def require_participant(self, tool: str, user_id: str) -> Plan[None]:
        scope = self.scope()
        if scope is None:
            return
        self.require_space(tool, scope.target.space_id)
        space = yield from self._api.request("get_space", path={"spaceId": scope.target.space_id})
        if user_id not in (space.get("participantIds") or []):
            raise _outside(tool, scope, " Only its participants can be read.")

    def require_attachment(self, tool: str, attachment_id: str) -> None:
        scope = self.scope()
        if scope is not None and not scope.has_seen_attachment(attachment_id):
            raise _outside(
                tool, scope, " Read the message that carries the attachment with list_messages or get_message first."
            )

    def download_dir(self) -> Path:
        """Where download_attachment saves: a folder per conversation while confined, so a run can send
        back files from its own conversation but not from another one."""
        scope = self.scope()
        if scope is None:
            return self._attachment_dir
        name = scope.target.space_id
        if not _SAFE_NAME.fullmatch(name):
            name = hashlib.sha256(name.encode()).hexdigest()[:32]
        return self._attachment_dir / name

    def check_send(
        self, sources: Sequence[AttachmentSource], parent_message_id: str | None, email: EmailOptions | None
    ) -> Plan[None]:
        """What a send to the conversation may carry: no extra email recipients, no file downloaded in
        another conversation, and a parent message from this one."""
        scope = self.scope()
        if scope is None:
            return
        if email is not None and (email.cc or email.bcc or email.reply_to):
            raise _outside("send_message", scope, " Copies and reply-to addresses are not allowed.")
        downloads, own = self._attachment_dir.resolve(), self.download_dir().resolve()
        for source in sources:
            if not isinstance(source, ReadAttachment) or not source.path.is_relative_to(downloads):
                continue
            folder = source.path.parent
            if folder != downloads and not folder.is_relative_to(own):
                raise _outside("send_message", scope, " That file was downloaded in another conversation.")
        if parent_message_id:
            yield from self.require_message("send_message", parent_message_id)
