"""The package-internal Photon engine shared by the toolkit, the responder, and the event stream.

Multi-step work (resolve the sender, upload files, then send) is written once as a *plan*: a
generator that yields steps and receives their results. ``run`` executes a plan with the sync
SDK client and ``arun`` with the async one, so the sync and async paths share every line of
logic and differ only in how a single step is performed.

Nothing here knows about Agno runs. Callers that already know the sender or need a specific
idempotency key pass them in explicitly.
"""

from __future__ import annotations

import asyncio
import inspect
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Generator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import (
    Any,
    Generic,
    TypeVar,
)
from uuid import uuid4

import httpx
from pydantic import ValidationError

try:
    import photon_api.rpc_generated as rpc
    from photon_api import ApiError, AsyncPhoton, Photon, PhotonError, ResponseValidationError, UploadFile
except ImportError:
    raise ImportError("`photonhq-api` not installed. Please install using `pip install 'agno[photon]'`")

from agno.tools.photon._attachments import (
    MAX_REDIRECTS,
    AttachmentSource,
    FetchAttachment,
    FetchedAttachment,
    Origin,
    PreparedAttachment,
    ReadAttachment,
    check_size,
    check_url,
    response_redirect,
)
from agno.tools.photon._results import PhotonToolError
from agno.tools.photon.models import EmailOptions, TelegramOptions
from agno.utils.log import log_debug

T = TypeVar("T")
K = TypeVar("K")
V = TypeVar("V")

TokenProvider = Callable[[], str | Awaitable[str]]
"""Returns a bearer token. Called before every request attempt, so it can refresh tokens."""

_MAX_PAGE = 100
_CACHE_SIZE = 4096
_ATTACHMENT_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_FILE_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,16}")
_VERSION_ERRORS = ("INVALID_API_VERSION", "RETIRED_API_VERSION")


@dataclass(frozen=True)
class ApiStep:
    """One Photon API request. ``operation`` is the SDK method name under ``projects``; a dotted
    name such as ``platforms.list_resources`` reaches a nested resource."""

    operation: str
    parts: dict[str, Any] = field(default_factory=dict)


Step = ApiStep | FetchAttachment | ReadAttachment
Plan = Generator[Step, Any, T]


@dataclass(frozen=True)
class MessageContent:
    """What one send carries. ``channel_options`` holds only the channel bags that set something."""

    text: str | None
    format: str
    parent_message_id: str | None
    attachments: Sequence[PreparedAttachment]
    channel_options: Mapping[str, dict[str, Any]]

    @classmethod
    def prepare(
        cls,
        text: str | None,
        *,
        format: str = "plain",
        parent_message_id: str | None = None,
        attachments: Sequence[PreparedAttachment] = (),
        email: EmailOptions | None = None,
        telegram: TelegramOptions | None = None,
    ) -> "MessageContent":
        return cls(
            text or None,
            format,
            parent_message_id or None,
            attachments,
            {
                channel: values
                for channel, option in (("email", email), ("telegram", telegram))
                if option is not None and (values := option.to_api())
            },
        )

    def signature_payload(self) -> dict[str, Any]:
        """Everything that makes two sends the same send, for deriving a stable idempotency key."""
        return {
            "text": self.text,
            "format": self.format if self.text else None,
            "parent_message_id": self.parent_message_id,
            "attachments": [(file.filename, file.content_type, file.digest) for file in self.attachments],
            **self.channel_options,
        }


class _BoundedCache(Generic[K, V]):
    """A dict that forgets its least recently used entries beyond ``size``."""

    def __init__(self, size: int = _CACHE_SIZE) -> None:
        self._size = size
        self._items: OrderedDict[K, V] = OrderedDict()

    def get(self, key: K) -> V | None:
        if key not in self._items:
            return None
        self._items.move_to_end(key)
        return self._items[key]

    def put(self, key: K, value: V) -> None:
        self._items[key] = value
        self._items.move_to_end(key)
        if len(self._items) > self._size:
            self._items.popitem(last=False)


def _input_model(operation: str) -> Any:
    name = "".join(part.capitalize() for part in operation.rsplit(".", 1)[-1].split("_")) + "Input"
    return getattr(rpc, name)


def _sdk_method(projects: Any, operation: str) -> Any:
    target = projects
    for name in operation.split("."):
        target = getattr(target, name)
    return target


def _resource_id(user: Mapping[str, Any]) -> str | None:
    """The line or email domain behind an agent user. Shared lines have none."""
    resource: str | None = (user.get("details") or {}).get("resourceId")
    return resource


def supported_versions(problem: Any) -> tuple[str, ...] | None:
    """The API dates listed by a problem document that refuses the requested date, if it lists them."""
    if not isinstance(problem, Mapping) or problem.get("code") not in _VERSION_ERRORS:
        return None
    dates = problem.get("supportedVersions")
    if not isinstance(dates, list) or not dates or not all(isinstance(value, str) for value in dates):
        return None
    return tuple(dates)


def to_tool_error(error: Exception) -> PhotonToolError:
    """Map any failure of a step to the stable error shape the tools return."""
    if isinstance(error, PhotonToolError):
        return error
    if isinstance(error, ApiError):
        body = error.body if isinstance(error.body, dict) else {}
        code = body.get("code") or f"HTTP_{error.status}"
        message = body.get("detail") or body.get("title") or str(error)
        issues = [issue.get("message") for issue in body.get("issues") or [] if isinstance(issue, dict)]
        if any(issues):
            message = f"{message}: " + "; ".join(issue for issue in issues if issue)
        hint = body.get("remediation")
        dates = supported_versions(body)
        if dates:
            hint = (
                f"{hint + ' ' if hint else ''}Photon supports the API dates {', '.join(dates)}. "
                "Pass one as PhotonClient(api_version=...) or PHOTON_API_VERSION."
            )
        return PhotonToolError(code, message, hint=hint, status=error.status, request_id=error.request_id)
    if isinstance(error, ResponseValidationError):
        # A 2xx whose body the SDK cannot read: the request may well have succeeded, so retrying blindly
        # could repeat it. Not a transport failure.
        return PhotonToolError("RESPONSE_INVALID", str(error), request_id=error.request_id)
    if isinstance(error, PhotonError):
        return PhotonToolError("TRANSPORT_ERROR", str(error), request_id=error.request_id)
    if isinstance(error, ValidationError):
        return PhotonToolError(
            "INVALID_INPUT", f"The arguments do not match the Photon API: {error.errors()[0]['msg']}"
        )
    if isinstance(error, httpx.HTTPError):
        return PhotonToolError("ATTACHMENT_FETCH_FAILED", "Could not download the attachment URL.")
    return PhotonToolError("CLIENT_ERROR", f"{type(error).__name__}: {error}")


def is_retryable(error: PhotonToolError) -> bool:
    """Whether the same request can succeed later: a lost connection, a timeout, rate limiting, or a 5xx."""
    return error.code == "TRANSPORT_ERROR" or error.status in (408, 429) or (error.status or 0) >= 500


def _dump(result: Any) -> Any:
    if result is None or isinstance(result, bytes):
        return result
    return result.model_dump(mode="json", by_alias=True)


async def _read_limited(chunks: Any, name: str) -> bytes:
    data = bytearray()
    async for chunk in chunks:
        check_size(len(data) + len(chunk), name)
        data.extend(chunk)
    return bytes(data)


def _read_limited_sync(chunks: Any, name: str) -> bytes:
    data = bytearray()
    for chunk in chunks:
        check_size(len(data) + len(chunk), name)
        data.extend(chunk)
    return bytes(data)


class Api:
    """Credentials, the sync and async SDK clients, the plan drivers, and the domain plans."""

    def __init__(
        self,
        project_id: str,
        api_version: str,
        auth: str | TokenProvider,
        agent_user_id: str | None,
        base_url: str | None,
        timeout_seconds: float,
    ) -> None:
        self.project_id = project_id
        self.api_version = api_version
        self.base_url = base_url
        self._auth = auth
        self._agent_user_id = agent_user_id
        self._timeout_seconds = timeout_seconds
        self._sync: Photon | None = None
        self._async: AsyncPhoton | None = None
        self._agent_users: dict[str, list[dict[str, Any]]] = {}
        self._spaces: _BoundedCache[str, dict[str, Any]] = _BoundedCache()
        self._senders: _BoundedCache[str, str] = _BoundedCache()

    # -- credentials and SDK clients ------------------------------------------

    def _token(self) -> str:
        if isinstance(self._auth, str):
            return self._auth
        token = self._auth()
        if inspect.isawaitable(token):
            if inspect.iscoroutine(token):
                token.close()
            raise TypeError(
                "An async token provider can only be used from async code (the async tools and the responder)."
            )
        return token

    async def _atoken(self) -> str:
        if isinstance(self._auth, str):
            return self._auth
        token = self._auth()
        return await token if inspect.isawaitable(token) else token

    async def auth_headers(self) -> dict[str, str]:
        """The bearer header for connections the SDK does not make, such as the event stream."""
        return {"Authorization": f"Bearer {await self._atoken()}"}

    def _sdk_options(self) -> dict[str, Any]:
        # An unreadable send acknowledgement must reach the responder as RESPONSE_INVALID.
        options: dict[str, Any] = {"timeout": self._timeout_seconds, "strict_response_validation": True}
        if self.base_url:
            options["base_url"] = self.base_url
        return options

    def _sync_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token()}", "Photon-Version": self.api_version}

    async def _async_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {await self._atoken()}", "Photon-Version": self.api_version}

    def _sync_sdk(self) -> Photon:
        if self._sync is None:
            self._sync = Photon(headers=self._sync_headers, **self._sdk_options())
        return self._sync

    def _async_sdk(self) -> AsyncPhoton:
        if self._async is None:
            self._async = AsyncPhoton(headers=self._async_headers, **self._sdk_options())
        return self._async

    def close(self) -> None:
        if self._sync is not None:
            self._sync.close()
            self._sync = None

    async def aclose(self) -> None:
        if self._async is not None:
            await self._async.close()
            self._async = None

    # -- drivers -------------------------------------------------------------

    def _fetch(self, url: httpx.URL) -> FetchedAttachment | httpx.URL:
        with httpx.stream(
            "GET", url, follow_redirects=False, timeout=self._timeout_seconds, headers={"Accept-Encoding": "identity"}
        ) as response:
            redirect = response_redirect(response)
            if redirect is not None:
                return redirect
            data = _read_limited_sync(response.iter_bytes(chunk_size=65536), "Attachment")
            return FetchedAttachment(data, response.headers.get("content-type"))

    async def _afetch(self, url: httpx.URL) -> FetchedAttachment | httpx.URL:
        async with httpx.AsyncClient(follow_redirects=False, timeout=self._timeout_seconds) as http:
            async with http.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
                redirect = response_redirect(response)
                if redirect is not None:
                    return redirect
                data = await _read_limited(response.aiter_bytes(chunk_size=65536), "Attachment")
                return FetchedAttachment(data, response.headers.get("content-type"))

    def _request(self, step: ApiStep) -> Any:
        model = _input_model(step.operation)
        path = model.model_fields.get("path")
        fields = path.annotation.model_fields if path is not None else {}
        aliases = {field.alias or name for name, field in fields.items()}
        project_param = next((name for name in ("projectId", "id") if name in aliases), None)
        if project_param is None:
            raise RuntimeError(f"Photon SDK operation {step.operation} has no projectId or id path parameter.")
        parts = dict(step.parts)
        parts["path"] = {**parts.get("path", {}), project_param: self.project_id}
        return model.model_validate(parts)

    def run(self, plan: Plan[T]) -> T:
        """Execute a plan with the sync SDK client."""
        try:
            step = next(plan)
            while True:
                try:
                    if isinstance(step, FetchAttachment):
                        result: Any = self._fetch(step.url)
                    elif isinstance(step, ReadAttachment):
                        result = step.read()
                    else:
                        log_debug(f"Photon {step.operation}")
                        result = _dump(_sdk_method(self._sync_sdk().projects, step.operation)(self._request(step)))
                except Exception as error:
                    step = plan.throw(to_tool_error(error))
                    continue
                step = plan.send(result)
        except StopIteration as stop:
            value: T = stop.value
            return value

    async def arun(self, plan: Plan[T]) -> T:
        """Execute a plan with the async SDK client."""
        try:
            step = next(plan)
            while True:
                try:
                    if isinstance(step, FetchAttachment):
                        result: Any = await self._afetch(step.url)
                    elif isinstance(step, ReadAttachment):
                        result = await asyncio.to_thread(step.read)
                    else:
                        log_debug(f"Photon {step.operation}")
                        method = _sdk_method(self._async_sdk().projects, step.operation)
                        result = _dump(await method(self._request(step)))
                except Exception as error:
                    step = plan.throw(to_tool_error(error))
                    continue
                step = plan.send(result)
        except StopIteration as stop:
            value: T = stop.value
            return value

    async def fetch_supported_versions(self) -> tuple[str, ...] | None:
        """Ask Photon which API dates it supports, to explain why it refused this client's date.

        The event stream refuses a date without listing the supported ones; an HTTP request on the
        same date is refused with a problem document that lists them. Reading one user is the
        cheapest request the package already makes. Returns ``None`` when the request is not
        refused that way or cannot be made.
        """
        step = ApiStep("list_users", {"query": {"pageSize": 1}})
        try:
            await _sdk_method(self._async_sdk().projects, step.operation)(self._request(step))
        except ApiError as error:
            return supported_versions(error.body)
        except Exception as error:
            log_debug(f"Photon could not read the supported API dates: {error}")
        return None

    # -- plans ---------------------------------------------------------------

    def request(self, operation: str, **parts: Any) -> Plan[Any]:
        """A single API request. ``parts`` are the SDK input members: path, query, body, headers."""
        return (yield ApiStep(operation, parts))

    def space(self, space_id: str) -> Plan[dict[str, Any]]:
        """Read a space for choosing its sender, cached by id.

        Only the platform and the agent user in the space matter here, and neither changes. Other
        participants can, so anything showing participants reads the space fresh.
        """
        space = self._spaces.get(space_id)
        if space is None:
            space = yield ApiStep("get_space", {"path": {"spaceId": space_id}})
            self._spaces.put(space_id, space)
        return space

    def _agent_users_on(self, platform: str, refresh: bool) -> Plan[list[dict[str, Any]]]:
        """List the project's agent users on a platform. Photon cannot filter by kind, so read every page."""
        if refresh or platform not in self._agent_users:
            agents: list[dict[str, Any]] = []
            query: dict[str, Any] = {"platform": platform, "pageSize": _MAX_PAGE}
            while True:
                page = yield ApiStep("list_users", {"query": query})
                agents += [user for user in page.get("items", []) if user.get("kind") == "agent"]
                token = page.get("nextPageToken")
                if not token:
                    break
                query = {**query, "pageToken": token}
            self._agent_users[platform] = yield from self._drop_released(agents)
        return self._agent_users[platform]

    def _drop_released(self, agents: list[dict[str, Any]]) -> Plan[list[dict[str, Any]]]:
        """Drop agent users whose line or email domain is no longer active.

        Photon keeps listing them as agents after the project releases the resource, so a
        project that moved its email to a new domain would otherwise have two candidate
        senders. One paged read of the active resources covers every candidate.
        """
        if not any(_resource_id(user) for user in agents):
            return agents
        active: set[str] = set()
        query: dict[str, Any] = {"state": "active", "pageSize": _MAX_PAGE}
        try:
            while True:
                page = yield ApiStep("platforms.list_resources", {"query": query})
                active.update(resource["id"] for resource in page.get("resources", []))
                token = page.get("nextPageToken")
                if not token:
                    break
                query = {**query, "pageToken": token}
        except PhotonToolError as error:
            # Reading resources needs platforms:read. Without it, keep every candidate.
            log_debug(f"Photon could not list active resources ({error.code}); keeping all agent users")
            return agents
        return [user for user in agents if _resource_id(user) in active or not _resource_id(user)]

    def resolve_sender(self, space_id: str) -> Plan[str]:
        """The agent user that sends in a space: the fixed one, or the project's agent user in that space."""
        if self._agent_user_id:
            return self._agent_user_id
        cached = self._senders.get(space_id)
        if cached is not None:
            return cached
        space = yield from self.space(space_id)
        platform, participants = space.get("platform", ""), set(space.get("participantIds", []))
        candidates: list[dict[str, Any]] = []
        for refresh in (False, True):
            candidates = yield from self._agent_users_on(platform, refresh)
            in_space = [user for user in candidates if user["id"] in participants]
            sender: str | None = None
            if len(in_space) == 1:
                sender = in_space[0]["id"]
            elif refresh and not in_space and len(candidates) == 1:
                # The space lists no agent user we know; let Photon judge the only candidate.
                sender = candidates[0]["id"]
            if sender is not None:
                self._senders.put(space_id, sender)
                return sender
            if len(in_space) > 1:
                candidates = in_space
                break
        ids = ", ".join(user["id"] for user in candidates) or "none"
        raise PhotonToolError(
            "SENDER_UNRESOLVED", f"Cannot tell which agent user sends in {space_id} ({platform}). Candidates: {ids}."
        )

    def create_or_get_space(self, platform: str, participant_ids: Sequence[str]) -> Plan[dict[str, Any]]:
        """Create or get a space, adding the project's agent user. iMessage needs it first."""
        participants = list(dict.fromkeys(participant_ids))
        if self._agent_user_id:
            agent_ids = [self._agent_user_id]
        else:
            agents = yield from self._agent_users_on(platform, refresh=False)
            if not agents:
                agents = yield from self._agent_users_on(platform, refresh=True)
            agent_ids = [user["id"] for user in agents]
        if not any(agent_id in participants for agent_id in agent_ids):
            if len(agent_ids) != 1:
                raise PhotonToolError(
                    "SENDER_UNRESOLVED",
                    f"The project has {len(agent_ids)} agent users on {platform}: {', '.join(agent_ids) or 'none'}.",
                )
            participants.append(agent_ids[0])
        if platform == "imessage":
            participants.sort(key=lambda user_id: user_id not in agent_ids)
        space: dict[str, Any] = yield ApiStep(
            "create_or_get_space",
            {
                "body": {"platform": platform, "participantIds": participants},
                "headers": {"Idempotency-Key": uuid4().hex},
            },
        )
        self._spaces.put(space["id"], space)
        return space

    def prepare_attachment(self, source: AttachmentSource, origins: frozenset[Origin]) -> Plan[PreparedAttachment]:
        """Read or download the exact bytes to send. Every URL hop must stay on a permitted origin."""
        if isinstance(source, ReadAttachment):
            data = yield source
            return PreparedAttachment.from_source(source, data)

        url = source.url
        for _ in range(MAX_REDIRECTS + 1):
            check_url(url, origins)
            fetched = yield FetchAttachment(url)
            if isinstance(fetched, FetchedAttachment):
                return PreparedAttachment.from_source(source, fetched.data, fetched.declared_type)
            url = fetched
        raise PhotonToolError("ATTACHMENT_FETCH_FAILED", "The attachment URL redirected too many times.")

    def _upload(self, file: PreparedAttachment, idempotency_key: str) -> Plan[str]:
        body = UploadFile(data=file.data, content_type=file.content_type, filename=file.filename)
        attachment = yield ApiStep("upload_attachment", {"body": body, "headers": {"Idempotency-Key": idempotency_key}})
        attachment_id: str = attachment["id"]
        return attachment_id

    def send(
        self,
        space_id: str,
        content: MessageContent,
        *,
        sender_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> Plan[dict[str, Any]]:
        """Upload the attachments, then send text, attachments, or both as one message."""
        if not content.text and not content.attachments:
            raise PhotonToolError("INVALID_INPUT", "Pass text, attachments, or both.")
        key = idempotency_key or uuid4().hex
        sender = sender_id or (yield from self.resolve_sender(space_id))
        parts: list[dict[str, Any]] = []
        if content.text:
            parts.append({"type": "text", "text": content.text, "format": content.format})
        for index, file in enumerate(content.attachments):
            attachment_id = yield from self._upload(file, f"{key}.file{index}")
            parts.append({"type": "attachment", "attachmentId": attachment_id})
        body: dict[str, Any] = {
            "spaceId": space_id,
            "senderId": sender,
            "content": parts[0] if len(parts) == 1 else {"type": "group", "parts": parts},
            **content.channel_options,
        }
        if content.parent_message_id:
            body["parentMessageId"] = content.parent_message_id
        try:
            sent: dict[str, Any] = yield ApiStep("send_message", {"body": body, "headers": {"Idempotency-Key": key}})
        except PhotonToolError as error:
            if error.code == "UNSUPPORTED_CONTENT" and len(parts) > 1:
                # Seen on shared iMessage lines and Telegram: each part alone is accepted, the group is not.
                error.hint = (
                    "This line cannot combine parts in one message. Send the text and each attachment separately."
                )
            raise
        return sent

    def set_typing(self, space_id: str, sender_id: str, is_typing: bool) -> Plan[Any]:
        """Start or stop the typing indicator. Photon carries it as a ``typing`` message."""
        body = {"spaceId": space_id, "senderId": sender_id, "content": {"type": "typing", "active": is_typing}}
        return self.request("send_message", body=body)

    def mark_read(
        self, space_id: str, platform: str, reader_id: str, message_id: str, idempotency_key: str | None = None
    ) -> Plan[Any]:
        """Send a read receipt for a received message, the way its platform reads.

        iMessage reads a whole conversation: Photon marks the space read up to the newest message
        the line received. Other platforms read one message: a ``message.read`` message that
        replies to it. A platform that has neither refuses the request.
        """
        headers = {"Idempotency-Key": idempotency_key or uuid4().hex}
        if platform == "imessage":
            return self.request(
                "mark_space_read", path={"spaceId": space_id}, query={"actorId": reader_id}, headers=headers
            )
        body = {
            "spaceId": space_id,
            "senderId": reader_id,
            "parentMessageId": message_id,
            "content": {"type": "message.read"},
        }
        return self.request("send_message", body=body, headers=headers)

    def attachment_bytes(self, attachment_id: str) -> Plan[tuple[bytes, dict[str, Any]]]:
        """Read an attachment and its metadata into memory, refusing files over the size limit."""
        meta = yield ApiStep("get_attachment", {"path": {"attachmentId": attachment_id}})
        check_size(int(meta.get("sizeBytes") or 0), attachment_id)
        data = yield ApiStep("download_attachment", {"path": {"attachmentId": attachment_id}})
        return data, meta

    def download_attachment(self, attachment_id: str, directory: Path) -> Plan[tuple[Path, dict[str, Any]]]:
        """Save an attachment as ``<attachment id><suffix>`` in ``directory``.

        The local name is built from the id, never from the server's filename, so no file name
        can reach outside ``directory``. The suffix keeps the type visible to tools that read it.
        """
        if not _ATTACHMENT_ID.fullmatch(attachment_id):
            raise PhotonToolError("INVALID_INPUT", f"Not an attachment id: {attachment_id!r}.")
        data, meta = yield from self.attachment_bytes(attachment_id)
        suffix = PurePosixPath(str(meta.get("filename") or "")).suffix
        target = directory / (attachment_id + (suffix if _FILE_SUFFIX.fullmatch(suffix) else ""))
        target.write_bytes(data)
        return target, meta
