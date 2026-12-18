"""PhotonTools: let an agent message people over iMessage, SMS, WhatsApp, email, and Telegram."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from agno.run.base import RunContext
from agno.tools import Toolkit
from agno.tools.photon._api import MessageContent, Plan, is_retryable
from agno.tools.photon._attachments import AttachmentPolicy
from agno.tools.photon._confine import Confinement
from agno.tools.photon._reply import current_reply
from agno.tools.photon._results import (
    PhotonToolError,
    project_attachment,
    project_message,
    project_page,
    project_sent,
    project_space,
    project_user,
)
from agno.tools.photon.client import PhotonClient
from agno.tools.photon.models import EmailOptions, Platform, TelegramOptions

__all__ = ["PhotonTools"]

# Records the platform stores as messages but that carry no conversation content.
_CONTROL_CONTENT = {"typing", "space.typing.update", "message.read"}


def _content_type(message: dict[str, Any]) -> str | None:
    return (message.get("content") or {}).get("type")


_INSTRUCTIONS = (
    (
        ("create_or_get_user", "create_or_get_space", "send_message"),
        "- To reach someone new: create_or_get_user, then create_or_get_space, then send_message.",
    ),
    (
        ("send_message",),
        "- Never bulk-send or keep messaging people who do not reply. "
        "For inbound messages, the photon context contains the conversation and message IDs.",
    ),
    (("send_message", "get_message"), "- Call get_message after send_message to confirm delivery."),
    (
        ("list_messages",),
        "- To read one conversation, set space_id for list_messages. Direction and pagination can still be used.",
    ),
    (("download_attachment",), "- download_attachment saves the file locally and returns its path."),
)


class PhotonTools(Toolkit):
    """Message people through Photon. The project's agent user, idempotency keys, and the
    participants Photon requires are filled in for the model."""

    DEFAULT_TOOLS = ("create_or_get_user", "create_or_get_space", "send_message", "get_message", "list_messages")
    ALL_TOOLS = DEFAULT_TOOLS + (
        "get_user",
        "get_space",
        "list_spaces",
        "get_attachment",
        "download_attachment",
        "mark_message_read",
        "set_space_typing",
    )

    def __init__(
        self,
        client: PhotonClient | None = None,
        *,
        attachment_dir: str | Path | None = None,
        attachment_roots: Sequence[str | Path] | None = None,
        attachment_origins: Sequence[str] | None = None,
        all: bool = False,
        **kwargs: Any,
    ) -> None:
        """Create the toolkit.

        Args:
            client: The project connection, shared with the responder or event stream. Defaults to
                one built from the environment.
            attachment_dir: Where ``download_attachment`` saves files. Defaults to a new private
                temporary directory for this toolkit.
            attachment_roots: Directories the agent may send local files from. Defaults to
                ``attachment_dir``, so the agent can forward a file it downloaded. An empty list
                disables local files.
            attachment_origins: HTTPS origins, such as ``https://cdn.example.com``, the agent may send
                files from, including any redirect's destination. Defaults to none.
            all: Enable every tool in ``ALL_TOOLS``. ``exclude_tools`` still applies.
            **kwargs: Passed to Agno's ``Toolkit``, for example ``include_tools`` (the complete list of
                tools to enable, defaulting to ``DEFAULT_TOOLS``), ``exclude_tools``, or
                ``requires_confirmation_tools=["send_message"]``.

        An agent answering inbound messages can talk to strangers. The attachment sources limit
        what it can read from the filesystem or fetch on the application's network.
        """
        self.client = client or PhotonClient()
        if attachment_dir is None:
            self.attachment_dir = Path(tempfile.mkdtemp(prefix="agno-photon-"))
        else:
            self.attachment_dir = Path(attachment_dir)
            self.attachment_dir.mkdir(parents=True, exist_ok=True)
        roots = [self.attachment_dir] if attachment_roots is None else attachment_roots
        self._attachment_policy = AttachmentPolicy(roots, attachment_origins or ())
        self._confinement = Confinement(self.client.project_id, self.client._api, self.attachment_dir)
        requested = kwargs.pop("include_tools", None)
        include_tools = list(self.ALL_TOOLS if all else requested or self.DEFAULT_TOOLS)
        if kwargs.get("instructions") is None:
            excluded = set(kwargs.get("exclude_tools") or [])
            built = self._instructions([t for t in include_tools if t not in excluded])
            if built:
                kwargs["instructions"] = built
                kwargs.setdefault("add_instructions", True)
        super().__init__(
            name=kwargs.pop("name", "photon"),
            tools=[getattr(self, name) for name in self.ALL_TOOLS],
            async_tools=[(getattr(self, f"a{name}"), name) for name in self.ALL_TOOLS],
            include_tools=include_tools,
            **kwargs,
        )

    @staticmethod
    def _instructions(enabled: Sequence[str]) -> str:
        enabled_names = set(enabled)
        lines = [text for required, text in _INSTRUCTIONS if enabled_names.issuperset(required)]
        return "Photon messaging tools:\n" + "\n".join(lines) if lines else ""

    def _sync(self, plan: Plan[Any]) -> str:
        try:
            return json.dumps(self.client._api.run(plan), ensure_ascii=False)
        except PhotonToolError as error:
            return json.dumps(error.to_dict(), ensure_ascii=False)

    async def _async(self, plan: Plan[Any]) -> str:
        try:
            return json.dumps(await self.client._api.arun(plan), ensure_ascii=False)
        except PhotonToolError as error:
            return json.dumps(error.to_dict(), ensure_ascii=False)

    # -- plans behind the tools ----------------------------------------------

    def _send_message(
        self,
        space_id: str,
        text: str | None,
        attachments: list[str] | None,
        format: str,
        parent_message_id: str | None,
        email: EmailOptions | None,
        telegram: TelegramOptions | None,
        run_context: RunContext | None,
    ) -> Plan[dict[str, Any]]:
        self._confinement.require_space("send_message", space_id)
        api = self.client._api
        sources = [self._attachment_policy.select(file) for file in attachments or ()]
        yield from self._confinement.check_send(sources, parent_message_id, email)
        files = []
        for source in sources:
            files.append((yield from api.prepare_attachment(source, self._attachment_policy.origins)))
        content = MessageContent.prepare(
            text, format=format, parent_message_id=parent_message_id, attachments=files, email=email, telegram=telegram
        )
        scope = current_reply(self.client.project_id, space_id)
        if scope is None:
            sent = yield from api.send(space_id, content)
            return project_sent(sent)
        claim = scope.claim_key(content.signature_payload(), run_context.run_id if run_context is not None else None)
        try:
            sent = yield from api.send(
                space_id, content, sender_id=scope.target.agent_user_id, idempotency_key=claim.key
            )
        except PhotonToolError as error:
            if is_retryable(error):
                # The send may have arrived; the model's retry must reuse this key.
                scope.release_key(claim)
            raise
        scope.mark_replied()
        return project_sent(sent)

    def _list_messages(
        self,
        space_id: str | None,
        direction: Literal["received", "sent"] | None,
        platform: Platform | None,
        created_since: str | None,
        created_before: str | None,
        page_size: int | None,
        page_token: str | None,
    ) -> Plan[Any]:
        filters = {
            "direction": direction,
            "platform": platform,
            "createdSince": created_since,
            "createdBefore": created_before,
            "pageSize": page_size,
            "pageToken": page_token,
        }
        query = {key: value for key, value in filters.items() if value is not None}
        space_id = space_id or self._confinement.default_space()
        self._confinement.require_space("list_messages", space_id)
        if space_id:
            scope = current_reply(self.client.project_id, space_id)
            query["spaceId"] = space_id
            query["perspectiveUserId"] = (
                scope.target.agent_user_id if scope else (yield from self.client._api.resolve_sender(space_id))
            )
        try:
            page = yield from self.client._api.request("list_messages", query=query)
        except PhotonToolError as error:
            if (
                error.code == "VALIDATION_FAILED"
                and space_id
                and any(key in query for key in ("platform", "createdSince", "createdBefore"))
            ):
                # The server names its own perspectiveUserId parameter; translate it to this tool's arguments.
                error.hint = "With space_id, omit platform, created_since, and created_before."
            raise
        items = [item for item in page.get("items", []) if _content_type(item) not in _CONTROL_CONTENT]
        self._confinement.admit_messages("list_messages", items)
        return project_page(page, [project_message(item) for item in items])

    def _list_spaces(
        self,
        platform: Platform | None,
        participant_handle: str | None,
        participant_id: str | None,
        page_size: int | None,
        page_token: str | None,
    ) -> Plan[Any]:
        self._confinement.refuse("list_spaces")
        filters = {
            "platform": platform,
            "participantHandle": participant_handle,
            "participantId": participant_id,
            "pageSize": page_size,
            "pageToken": page_token,
        }
        page = yield from self.client._api.request(
            "list_spaces", query={key: value for key, value in filters.items() if value is not None}
        )
        return project_page(page, [project_space(item, "updatedAt") for item in page.get("items", [])])

    def _create_or_get_user(self, platform: str, handle: str) -> Plan[Any]:
        self._confinement.refuse("create_or_get_user")
        user = yield from self.client._api.request("create_or_get_user", body={"platform": platform, "handle": handle})
        return project_user(user)

    def _get_user(self, user_id: str) -> Plan[Any]:
        yield from self._confinement.require_participant("get_user", user_id)
        user = yield from self.client._api.request("get_user", path={"userId": user_id})
        return project_user(user)

    def _create_or_get_space(self, platform: str, participant_ids: list[str]) -> Plan[Any]:
        self._confinement.refuse("create_or_get_space")
        space = yield from self.client._api.create_or_get_space(platform, participant_ids)
        return project_space(space)

    def _get_space(self, space_id: str) -> Plan[Any]:
        self._confinement.require_space("get_space", space_id)
        # Read fresh: participants change, so the engine's cache is only for choosing a sender.
        space = yield from self.client._api.request("get_space", path={"spaceId": space_id})
        return project_space(space)

    def _get_message(self, message_id: str) -> Plan[Any]:
        message = yield from self.client._api.request("get_message", path={"messageId": message_id})
        self._confinement.admit_messages("get_message", [message])
        return project_message(message, detail=True)

    def _get_attachment(self, attachment_id: str) -> Plan[Any]:
        self._confinement.require_attachment("get_attachment", attachment_id)
        attachment = yield from self.client._api.request("get_attachment", path={"attachmentId": attachment_id})
        return project_attachment(attachment)

    def _download_attachment(self, attachment_id: str) -> Plan[Any]:
        self._confinement.require_attachment("download_attachment", attachment_id)
        directory = self._confinement.download_dir()
        directory.mkdir(mode=0o700, exist_ok=True)
        path, meta = yield from self.client._api.download_attachment(attachment_id, directory)
        return {"path": str(path), **{k: v for k, v in project_attachment(meta).items() if k != "id"}}

    def _agent_user(self, space_id: str) -> Plan[str]:
        """The project's agent user that acts in the space: the receiving line while answering."""
        scope = current_reply(self.client.project_id, space_id)
        if scope:
            return scope.target.agent_user_id
        sender_id: str = yield from self.client._api.resolve_sender(space_id)
        return sender_id

    def _mark_message_read(self, message_id: str) -> Plan[Any]:
        api = self.client._api
        message = yield from api.request("get_message", path={"messageId": message_id})
        space_id: str = message["space"]["id"]
        self._confinement.require_space("mark_message_read", space_id)
        reader_id = yield from self._agent_user(space_id)
        yield from api.mark_read(space_id, message["platform"], reader_id, message_id)
        return {"messageId": message_id, "read": True}

    def _set_space_typing(self, space_id: str, typing: bool) -> Plan[Any]:
        self._confinement.require_space("set_space_typing", space_id)
        sender_id = yield from self._agent_user(space_id)
        yield from self.client._api.set_typing(space_id, sender_id, typing)
        return {"spaceId": space_id, "typing": typing}

    # -- tools ---------------------------------------------------------------

    def create_or_get_user(self, platform: Platform, handle: str) -> str:
        """Find or create the Photon user for a phone number, email address, or username.

        Args:
            platform: The platform to reach them on.
            handle: Phone number in E.164 form (+14155550100), email address, or platform username.

        Returns:
            str: JSON user {id, platform, kind, handle, createdAt}.
        """
        return self._sync(self._create_or_get_user(platform, handle))

    async def acreate_or_get_user(self, platform: Platform, handle: str) -> str:
        return await self._async(self._create_or_get_user(platform, handle))

    def get_user(self, user_id: str) -> str:
        """Read a user.

        Args:
            user_id: The user id (pho_usr_...).

        Returns:
            str: JSON user {id, platform, kind, handle, createdAt}.
        """
        return self._sync(self._get_user(user_id))

    async def aget_user(self, user_id: str) -> str:
        return await self._async(self._get_user(user_id))

    def create_or_get_space(self, platform: Platform, participant_ids: list[str]) -> str:
        """Find or create the conversation with these users. The project's own line is added for you.

        Args:
            platform: The platform of the conversation. Must match the users' platform.
            participant_ids: User ids from create_or_get_user. One id for a direct conversation.

        Returns:
            str: JSON space {id, platform, kind, participantIds, createdAt}.
        """
        return self._sync(self._create_or_get_space(platform, participant_ids))

    async def acreate_or_get_space(self, platform: Platform, participant_ids: list[str]) -> str:
        return await self._async(self._create_or_get_space(platform, participant_ids))

    def get_space(self, space_id: str) -> str:
        """Read a conversation.

        Args:
            space_id: The space id (pho_spc_...).

        Returns:
            str: JSON space {id, platform, kind, participantIds, createdAt}.
        """
        return self._sync(self._get_space(space_id))

    async def aget_space(self, space_id: str) -> str:
        return await self._async(self._get_space(space_id))

    def list_spaces(
        self,
        platform: Platform | None = None,
        participant_handle: str | None = None,
        participant_id: str | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> str:
        """List conversations, most recently updated first.

        Args:
            platform: Only conversations on this platform.
            participant_handle: Only conversations with this phone number, email, or username.
            participant_id: Only conversations with this user id.
            page_size: Items per page, at most 100.
            page_token: nextPageToken from the previous page.

        Returns:
            str: JSON {items: [{id, platform, kind, participantIds, updatedAt}], nextPageToken?}.
        """
        return self._sync(self._list_spaces(platform, participant_handle, participant_id, page_size, page_token))

    async def alist_spaces(
        self,
        platform: Platform | None = None,
        participant_handle: str | None = None,
        participant_id: str | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> str:
        return await self._async(self._list_spaces(platform, participant_handle, participant_id, page_size, page_token))

    def send_message(
        self,
        space_id: str,
        text: str | None = None,
        attachments: list[str] | None = None,
        format: Literal["plain", "markdown"] = "plain",
        parent_message_id: str | None = None,
        email: EmailOptions | None = None,
        telegram: TelegramOptions | None = None,
        run_context: RunContext | None = None,
    ) -> str:
        """Send text, attachments, or both to a conversation.

        A successful response means Photon accepted the submission. Read the sent message by
        ID to confirm delivery. A shared iMessage line cannot start conversations. Never bulk-send
        or keep messaging people who do not reply.

        Args:
            space_id: The conversation: from create_or_get_space or list_spaces, or the inbound message's space_id.
            text: The message text.
            attachments: File paths under the configured directories or URLs on configured HTTPS origins.
            format: "markdown" to render markdown where the platform supports it.
            parent_message_id: Reply to this message. On iMessage this disables SMS fallback.
            email: Email-only options: subject, cc, bcc, reply_to.
            telegram: Telegram-only options: rich_message, send_as.

        Returns:
            str: JSON {id, spaceId, platform, status, parentMessageId?, failure?, createdAt}.
        """
        return self._sync(
            self._send_message(space_id, text, attachments, format, parent_message_id, email, telegram, run_context)
        )

    async def asend_message(
        self,
        space_id: str,
        text: str | None = None,
        attachments: list[str] | None = None,
        format: Literal["plain", "markdown"] = "plain",
        parent_message_id: str | None = None,
        email: EmailOptions | None = None,
        telegram: TelegramOptions | None = None,
        run_context: RunContext | None = None,
    ) -> str:
        return await self._async(
            self._send_message(space_id, text, attachments, format, parent_message_id, email, telegram, run_context)
        )

    def get_message(self, message_id: str) -> str:
        """Read one message, including its delivery status and failure reason.

        Args:
            message_id: The message id (pho_msg_...).

        Returns:
            str: JSON message {id, spaceId, platform, status, sentBy, receivedBy, content, timestamps, failure?, ...}.
        """
        return self._sync(self._get_message(message_id))

    async def aget_message(self, message_id: str) -> str:
        return await self._async(self._get_message(message_id))

    def list_messages(
        self,
        space_id: str | None = None,
        direction: Literal["received", "sent"] | None = None,
        platform: Platform | None = None,
        created_since: str | None = None,
        created_before: str | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> str:
        """Read messages, newest first. Typing indicators and read receipts are left out.

        Args:
            space_id: Only this conversation. Omit to read across all conversations, or, while answering a
                message, that conversation.
            direction: "received" for inbound only, "sent" for outbound only.
            platform: Only this platform. Not available together with space_id.
            created_since: ISO 8601 time; only messages created at or after it. Not available with space_id.
            created_before: ISO 8601 time; only messages created before it. Not available with space_id.
            page_size: Items per page, at most 200.
            page_token: nextPageToken from the previous page.

        Returns:
            str: JSON {items: [{id, spaceId, platform, status, sentBy, content, parentMessageId?, createdAt}],
            nextPageToken?}.
            items can be empty while nextPageToken is set; call again with page_token to read older messages.
        """
        return self._sync(
            self._list_messages(space_id, direction, platform, created_since, created_before, page_size, page_token)
        )

    async def alist_messages(
        self,
        space_id: str | None = None,
        direction: Literal["received", "sent"] | None = None,
        platform: Platform | None = None,
        created_since: str | None = None,
        created_before: str | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> str:
        return await self._async(
            self._list_messages(space_id, direction, platform, created_since, created_before, page_size, page_token)
        )

    def get_attachment(self, attachment_id: str) -> str:
        """Read an attachment's file name, type, and size.

        Args:
            attachment_id: The attachment id from a message's content.

        Returns:
            str: JSON {id, filename, contentType, sizeBytes, metadata?}.
        """
        return self._sync(self._get_attachment(attachment_id))

    async def aget_attachment(self, attachment_id: str) -> str:
        return await self._async(self._get_attachment(attachment_id))

    def download_attachment(self, attachment_id: str) -> str:
        """Download an attachment to a local file.

        Args:
            attachment_id: The attachment id from a message's content.

        Returns:
            str: JSON {path, filename, contentType, sizeBytes}.
        """
        return self._sync(self._download_attachment(attachment_id))

    async def adownload_attachment(self, attachment_id: str) -> str:
        return await self._async(self._download_attachment(attachment_id))

    def mark_message_read(self, message_id: str) -> str:
        """Send a read receipt for an inbound message.

        On iMessage this marks the whole conversation read, which Photon confirms later.

        Args:
            message_id: The inbound message id.

        Returns:
            str: JSON {messageId, read}.
        """
        return self._sync(self._mark_message_read(message_id))

    async def amark_message_read(self, message_id: str) -> str:
        return await self._async(self._mark_message_read(message_id))

    def set_space_typing(self, space_id: str, typing: bool = True) -> str:
        """Show or hide the typing indicator in a conversation.

        Args:
            space_id: The conversation.
            typing: True to show the indicator, False to hide it.

        Returns:
            str: JSON {spaceId, typing}.
        """
        return self._sync(self._set_space_typing(space_id, typing))

    async def aset_space_typing(self, space_id: str, typing: bool = True) -> str:
        return await self._async(self._set_space_typing(space_id, typing))

    # The async variants describe themselves to the model with the sync docstrings.
    acreate_or_get_user.__doc__ = create_or_get_user.__doc__
    aget_user.__doc__ = get_user.__doc__
    acreate_or_get_space.__doc__ = create_or_get_space.__doc__
    aget_space.__doc__ = get_space.__doc__
    alist_spaces.__doc__ = list_spaces.__doc__
    asend_message.__doc__ = send_message.__doc__
    aget_message.__doc__ = get_message.__doc__
    alist_messages.__doc__ = list_messages.__doc__
    aget_attachment.__doc__ = get_attachment.__doc__
    adownload_attachment.__doc__ = download_attachment.__doc__
    amark_message_read.__doc__ = mark_message_read.__doc__
    aset_space_typing.__doc__ = set_space_typing.__doc__
