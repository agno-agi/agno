import asyncio
import logging
import os
import random
import re
import sys
import time
from base64 import b64encode
from collections import OrderedDict
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from functools import partial
from json import JSONDecodeError
from mimetypes import guess_type
from pathlib import Path
from struct import unpack_from
from typing import Any, AsyncIterator, Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import urlparse
from zlib import crc32

import httpx
from pydantic import ValidationError

try:
    import httpx2
    from microsoft_teams.api import Account, ApiClient
    from microsoft_teams.api.activities import MessageActivityInput, TypingActivityInput
    from microsoft_teams.api.clients.conversation import CreateConversationParams
    from microsoft_teams.api.models import Attachment, MentionEntity, TeamsChannelAccount
    from microsoft_teams.common import Client, ClientOptions
    from microsoft_teams.common.http import MiddlewareContext, MiddlewareNext
except ImportError as e:
    if sys.version_info < (3, 11):
        raise ImportError("The Microsoft Teams interface requires Python 3.11 or newer.") from e
    raise ImportError("`microsoft-teams-apps` not installed. Please install using `pip install 'agno[msteams]'`") from e

from agno.media import Image
from agno.utils.log import log_error, log_info, log_warning
from agno.utils.media import get_image_type

_LOGIN_BASE = "https://login.microsoftonline.com"
_BOT_SCOPE = "https://api.botframework.com/.default"

_TOKEN_EXPIRY_SKEW_SECONDS = 60
_MISSING_BOT_TOKEN = "Bot Framework token response missing access_token"


# These loggers can write message text, URLs, ids or tokens, so they stay quiet while Agno talks to Teams.
# A filter, not a level: the Teams SDK resets the httpx2 level on every client it builds.
_QUIET_LOGGERS = (
    "httpx",
    "httpx2",
    "microsoft_teams.common.http.client",
    "microsoft_teams.api.clients.conversation.activity",
    "microsoft_teams.api.diagnostics._outbound",
    "microsoft_teams.apps.http_stream",
    "microsoft_teams.apps.utils.retry",
    "microsoft_teams.common.events.event_emitter",
)
_TEAMS_IO: ContextVar[bool] = ContextVar("msteams_io", default=False)


class _QuietTeamsLogs(logging.Filter):
    def __init__(self, drop: Callable[[logging.LogRecord], bool]) -> None:
        super().__init__()
        self._drop = drop

    def filter(self, record: logging.LogRecord) -> bool:
        return not self._drop(record)


def _quiet_logger(name: str, drop: Callable[[logging.LogRecord], bool]) -> None:
    logger = logging.getLogger(name)
    if not any(isinstance(existing, _QuietTeamsLogs) for existing in logger.filters):
        logger.addFilter(_QuietTeamsLogs(drop))


for _logger_name in _QUIET_LOGGERS:
    # Scoped to Agno's Teams calls: model providers log through httpx and httpx2 in the same process.
    _quiet_logger(_logger_name, lambda record: _TEAMS_IO.get())


@contextmanager
def _teams_io() -> Iterator[None]:
    token = _TEAMS_IO.set(True)
    try:
        yield
    finally:
        _TEAMS_IO.reset(token)


def _format_exception(error: Exception) -> str:
    kind = type(error).__name__
    if isinstance(error, (httpx.HTTPStatusError, httpx.RequestError, httpx2.HTTPStatusError, httpx2.RequestError)):
        try:
            request = error.request
        except RuntimeError:
            request = None
        method = request.method if request is not None else None
        details = f"{kind}: {method}" if method in ("GET", "POST", "PUT") else kind
        if isinstance(error, (httpx.HTTPStatusError, httpx2.HTTPStatusError)):
            details += f" status={error.response.status_code}"
        return details
    # URL-free exception text can still carry a token, user ID or model input.
    if type(error) is RuntimeError and error.args == (_MISSING_BOT_TOKEN,):
        return f"{kind}: {_MISSING_BOT_TOKEN}"
    if isinstance(error, JSONDecodeError):
        return f"{kind}: invalid JSON at line {error.lineno}, column {error.colno}"
    return kind


class _ActivityDeduplicator:
    """Bounded, best-effort deduplication per process; another worker may run a retry again."""

    DEDUP_TTL_SECONDS = 600.0
    DEDUP_MAX_ENTRIES = 4096

    def __init__(self) -> None:
        self._seen: OrderedDict[Tuple[str, str], float] = OrderedDict()

    def is_duplicate(self, conversation_id: str, activity_id: str) -> bool:
        key = (conversation_id, activity_id)
        now = time.monotonic()
        expired = [aid for aid, ts in self._seen.items() if now - ts > self.DEDUP_TTL_SECONDS]
        for aid in expired:
            del self._seen[aid]
        if key in self._seen:
            return True
        self._seen[key] = now
        # Capacity eviction can admit a retry before its TTL expires.
        while len(self._seen) > self.DEDUP_MAX_ENTRIES:
            self._seen.popitem(last=False)
        return False


_MemberKey = Tuple[str, str, str]  # service URL, conversation id, sender id


class _MemberCache:
    """Bounded roster cache per mount; each hit is bound to the current activity again."""

    TTL_SECONDS = 600.0
    MAX_ENTRIES = 4096

    def __init__(self) -> None:
        self._entries: OrderedDict[_MemberKey, Tuple[float, TeamsChannelAccount]] = OrderedDict()

    def get(self, key: _MemberKey) -> Optional[TeamsChannelAccount]:
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, member = entry
        if time.monotonic() >= expires_at:
            del self._entries[key]
            return None
        return member

    def set(self, key: _MemberKey, member: TeamsChannelAccount) -> None:
        self._entries[key] = (time.monotonic() + self.TTL_SECONDS, member)
        self._entries.move_to_end(key)
        while len(self._entries) > self.MAX_ENTRIES:
            self._entries.popitem(last=False)


@dataclass
class MSTeamsConfig:
    app_id: str
    app_password: str
    tenant_id: str
    request_timeout: int = 30

    _cached_token: Optional[str] = field(default=None, repr=False)
    _token_expires_at: float = field(default=0.0, repr=False)

    @classmethod
    def init(
        cls,
        app_id: Optional[str] = None,
        app_password: Optional[str] = None,
        tenant_id: Optional[str] = None,
        request_timeout: int = 30,
    ) -> "MSTeamsConfig":
        """Resolve and validate credentials from args, then MICROSOFT_APP_* env vars."""
        from agno.os.interfaces.msteams.security import dev_bypass_enabled

        aid = (app_id or os.getenv("MICROSOFT_APP_ID") or "").strip()
        secret = (app_password or os.getenv("MICROSOFT_APP_PASSWORD") or "").strip()
        tid = (tenant_id or os.getenv("MICROSOFT_APP_TENANT_ID") or "").strip()

        # Both must be missing, not either: half-configured would leave app_id
        # empty, which the validator reads as "no credentials" and waves past.
        if dev_bypass_enabled() and not aid and not secret:
            log_warning("MICROSOFT_APP_SKIP_JWT_VALIDATION=true — Bot Framework JWT check disabled")
            return cls(app_id="", app_password="", tenant_id=tid, request_timeout=request_timeout)

        if not aid:
            raise ValueError("MICROSOFT_APP_ID is not set. Set the environment variable or pass app_id.")
        if not secret:
            raise ValueError("MICROSOFT_APP_PASSWORD is not set. Set the environment variable or pass app_password.")
        if not tid:
            raise ValueError("MICROSOFT_APP_TENANT_ID is not set. Set the environment variable or pass tenant_id.")
        if tid.lower() == "botframework.com":
            raise ValueError(
                "MICROSOFT_APP_TENANT_ID must be your organization's Entra tenant id. "
                "Multi-tenant bot registrations aren't supported."
            )

        return cls(
            app_id=aid,
            app_password=secret,
            tenant_id=tid,
            request_timeout=request_timeout,
        )

    def token_url(self) -> str:
        return f"{_LOGIN_BASE}/{self.tenant_id}/oauth2/v2.0/token"


async def _get_bot_token(config: MSTeamsConfig) -> str:
    if not config.app_id and not config.app_password:
        return ""
    now = time.time()
    if config._cached_token and config._token_expires_at - _TOKEN_EXPIRY_SKEW_SECONDS > now:
        return config._cached_token

    data = {
        "grant_type": "client_credentials",
        "client_id": config.app_id,
        "client_secret": config.app_password,
        "scope": _BOT_SCOPE,
    }

    with _teams_io():
        async with httpx.AsyncClient(timeout=config.request_timeout) as client:
            resp = await client.post(config.token_url(), data=data)
            resp.raise_for_status()
            payload = resp.json()

    token = payload.get("access_token")
    if not token:
        raise RuntimeError(_MISSING_BOT_TOKEN)

    config._cached_token = token
    config._token_expires_at = now + int(payload.get("expires_in", 3600))
    return token


@dataclass
class ActivityContent:
    text: str

    image_attachments: List[dict] = field(default_factory=list)
    file_attachments: List[dict] = field(default_factory=list)
    mention_ids: Dict[str, str] = field(default_factory=dict, repr=False)
    has_html_attachment: bool = False


_HTML_ATTACHMENT_RE = re.compile(r"<attachment\s+[^>]*\bid\s*=", re.IGNORECASE)
_HTML_TYPES = {"text/html", "application/xhtml+xml"}
_GENERIC_FILE_TYPES = {None, "application/octet-stream", "binary/octet-stream"}
_PDF_MIME = "application/pdf"
_TEAMS_FILE_TYPE = "application/vnd.microsoft.teams.file.download.info"

_MENTION_TAG_RE = re.compile(r"<at>(.*?)</at>", flags=re.IGNORECASE | re.DOTALL)


def _clean_mention_text(
    text: Optional[str],
    recipient: Optional[dict] = None,
    entities: Optional[List[dict]] = None,
) -> str:
    if not isinstance(text, str) or not text:
        return ""
    recipient = recipient if isinstance(recipient, dict) else {}
    entities = entities if isinstance(entities, list) else []
    bot_id = recipient.get("id")
    if not isinstance(bot_id, str) or not bot_id:
        return _MENTION_TAG_RE.sub(r"@\1", text).strip()

    owners: Dict[str, List[Tuple[str, bool]]] = {}
    for entity in entities:
        if not isinstance(entity, dict) or entity.get("type") != "mention":
            continue
        mention, person = entity.get("text"), entity.get("mentioned")
        if not isinstance(mention, str) or not isinstance(person, dict):
            continue
        spans = _MENTION_TAG_RE.findall(mention)
        name = " ".join(re.sub(r"&nbsp;", " ", " ".join(spans), flags=re.IGNORECASE).lower().split())
        if name:
            owners.setdefault(name, []).append((mention.strip(), person.get("id") == bot_id))

    human_tags = {mention for mentions in owners.values() for mention, is_bot in mentions if not is_bot}
    human_spans = [match.span() for match in _MENTION_TAG_RE.finditer(text) if match[0] in human_tags]
    remove: List[Tuple[int, int]] = []
    space = r"(?:\s|&nbsp;)"
    join = rf"(?:{space}+|{space}*</at>{space}*<at>{space}*)"
    for name in sorted(owners, key=len, reverse=True):
        pattern = rf"<at>{space}*" + join.join(re.escape(word) for word in name.split()) + rf"{space}*</at>"
        if not any(is_bot for _, is_bot in owners[name]):
            continue
        matches = list(re.finditer(pattern, text, re.IGNORECASE))
        if len(matches) != len(owners[name]):
            continue
        bot_forms = {mention for mention, is_bot in owners[name] if is_bot}
        human_forms = {mention for mention, is_bot in owners[name] if not is_bot}
        for match in matches:
            # Identical same-name tags have no identity in the text; leave them alone.
            if human_forms and (match[0] not in bot_forms or match[0] in human_forms):
                continue
            if not any(left < match.end() and match.start() < right for left, right in (*human_spans, *remove)):
                remove.append(match.span())

    parts = []
    start = 0
    for left, right in sorted(remove):
        before = text[start:left].rstrip()
        if before:
            parts.append(before)
        start = right
        while start < len(text) and text[start].isspace():
            start += 1
    parts.append(text[start:])
    return _MENTION_TAG_RE.sub(r"@\1", " ".join(parts)).strip()


def _mentions_bot(activity: dict) -> bool:
    recipient = activity.get("recipient")
    bot_id = recipient.get("id") if isinstance(recipient, dict) else None
    entities = activity.get("entities")
    return (
        isinstance(bot_id, str)
        and bool(bot_id)
        and isinstance(entities, list)
        and any(
            isinstance(entity, dict)
            and entity.get("type") == "mention"
            and isinstance(entity.get("mentioned"), dict)
            and entity["mentioned"].get("id") == bot_id
            for entity in entities
        )
    )


def _mention_ids(activity: dict) -> Dict[str, str]:
    recipient = activity.get("recipient")
    bot_id = recipient.get("id") if isinstance(recipient, dict) else None
    people = [activity.get("from")]
    entities = activity.get("entities")
    if isinstance(entities, list):
        people.extend(e.get("mentioned") for e in entities if isinstance(e, dict) and e.get("type") == "mention")

    ids_by_name: Dict[str, set[str]] = {}
    for person in people:
        if not isinstance(person, dict):
            continue
        person_id, name = person.get("id"), person.get("name")
        if (
            not isinstance(person_id, str)
            or not person_id.strip()
            or person_id == bot_id
            or not isinstance(name, str)
            or not name.strip()
            or any(char in name for char in "<>\r\n")
        ):
            continue
        ids_by_name.setdefault(name, set()).add(person_id)
    # The reply contains display names, so don't guess when two people share one.
    return {name: next(iter(ids)) for name, ids in ids_by_name.items() if len(ids) == 1}


def extract_activity_content(activity: dict) -> Optional[ActivityContent]:
    """Return no content for unsupported activities; keep bot-only mentions as empty text."""
    activity_type = activity.get("type")
    if activity_type != "message":
        log_info("Ignoring non-message activity")
        return None

    raw_text = activity.get("text")
    text = _clean_mention_text(raw_text, activity.get("recipient"), activity.get("entities"))

    image_atts: List[dict] = []
    file_atts: List[dict] = []
    attachments = activity.get("attachments")
    attachments = attachments if isinstance(attachments, list) else []
    has_html_attachment = False
    has_other_attachment = False
    for att in attachments:
        if not isinstance(att, dict):
            continue
        declared = att.get("contentType")
        content_type = declared.split(";", 1)[0].strip().lower() if isinstance(declared, str) else ""
        if content_type in _HTML_TYPES:
            html = att.get("content")
            has_html_attachment |= isinstance(html, str) and bool(_HTML_ATTACHMENT_RE.search(html))
        elif content_type.startswith("image/"):
            image_atts.append(att)
        elif (
            content_type in (*_GENERIC_FILE_TYPES, _TEAMS_FILE_TYPE, _PDF_MIME)
            or att.get("name")
            or _attachment_download_url(att)[0]
        ):
            file_atts.append(att)
        else:
            has_other_attachment = True

    conversation = activity.get("conversation")
    has_html_attachment = (
        has_html_attachment
        and isinstance(conversation, dict)
        and conversation.get("conversationType") in ("channel", "groupChat")
        and not any(_attachment_download_url(att)[0] for att in file_atts)
    )
    if not (text or image_atts or file_atts or has_html_attachment):
        # Only stripping a bot mention can turn nonblank text into empty text.
        if has_other_attachment or not isinstance(raw_text, str) or not raw_text.strip():
            return None

    return ActivityContent(
        text=text,
        image_attachments=image_atts,
        file_attachments=file_atts,
        mention_ids=_mention_ids(activity),
        has_html_attachment=has_html_attachment,
    )


def _attachment_download_url(att: dict) -> Tuple[Optional[str], bool]:
    """Return the selected HTTPS URL and whether it is already authorized."""
    content = att.get("content")
    preferred = content.get("downloadUrl") if isinstance(content, dict) else None
    for url, preauthorized in ((preferred, True), (att.get("contentUrl"), False)):
        if isinstance(url, str) and url.lower().startswith("https://"):
            try:
                if urlparse(url).hostname:
                    return url, preauthorized
            except ValueError:
                continue
    return None, False


class _AttachmentTooLarge(ValueError):
    pass


# Archives are not readable model inputs; do not lose the accompanying text.
_ARCHIVE_MIME_TYPES = {"application/zip", "application/x-zip-compressed", "application/x-zip"}
_HTML_DOCUMENT_RE = re.compile(rb"(?:\xef\xbb\xbf)?\s*<(?:!doctype\s+html|html|head|body)(?=[\s>])", re.IGNORECASE)


async def _download_attachment(
    url: str,
    config: MSTeamsConfig,
    use_bot_token: bool = False,
    max_file_size: int = 1_073_741_824,
    name: str = "image",
) -> Tuple[Optional[bytes], Optional[str]]:
    if not url.lower().startswith("https://"):
        return None, None

    async def require_https(request: httpx.Request) -> None:
        if request.url.scheme != "https":
            raise httpx.UnsupportedProtocol("Attachment URLs must use HTTPS", request=request)

    headers: Dict[str, str] = {}
    if use_bot_token:
        try:
            token = await _get_bot_token(config)
            if token:
                headers["Authorization"] = f"Bearer {token}"
        except Exception as e:
            log_warning(f"Attachment token failed: {_format_exception(e)}", exc_info=False)

    try:
        with _teams_io():
            async with httpx.AsyncClient(
                timeout=config.request_timeout, event_hooks={"request": [require_https]}
            ) as client:
                async with client.stream("GET", url, headers=headers, follow_redirects=True) as resp:
                    try:
                        resp.raise_for_status()
                    except httpx.HTTPStatusError as e:
                        log_warning(f"Attachment download failed: {_format_exception(e)}", exc_info=False)
                        return None, None
                    mime = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower() or None
                    if mime in _HTML_TYPES:
                        return None, None
                    length = resp.headers.get("content-length", "")
                    if length.isdigit() and int(length) > max_file_size:
                        raise _AttachmentTooLarge
                    content = bytearray()
                    async for chunk in resp.aiter_bytes():
                        if len(content) + len(chunk) > max_file_size:
                            raise _AttachmentTooLarge
                        content.extend(chunk)
                    return bytes(content), mime
    except _AttachmentTooLarge:
        raise
    except Exception as e:
        log_warning(f"Attachment download failed: {_format_exception(e)}", exc_info=False)
        return None, None


async def download_attachments_async(
    parsed: ActivityContent,
    config: MSTeamsConfig,
    service_url: Optional[str] = None,
    max_file_size: int = 1_073_741_824,
) -> Tuple[dict, List[str]]:
    """Returns (run_kwargs, skipped_labels); run_kwargs splats into ``entity.arun``."""
    from agno.media import File, Image

    run_kwargs: dict = {}
    skipped: List[str] = []

    concrete_image_mime = re.compile(r"image/[a-z0-9][a-z0-9!#$%&'+.^_`|~-]*")
    images: List[Image] = []
    for att in parsed.image_attachments:
        url, preauthorized = _attachment_download_url(att)
        if not url:
            skipped.append("image")
            continue
        try:
            use_token = bool(
                service_url and urlparse(url).hostname == urlparse(service_url).hostname and not preauthorized
            )
            content, mime = await _download_attachment(
                url, config, use_bot_token=use_token, max_file_size=max_file_size, name=att.get("name") or "image"
            )
        except _AttachmentTooLarge:
            skipped.append(f"{att.get('name') or 'image'} (too large)")
            continue
        except ValueError:
            skipped.append("image")
            continue
        if not content or mime in _HTML_TYPES or _HTML_DOCUMENT_RE.match(content):
            skipped.append("image")
            continue
        # The activity's own contentType first, not the download's: it is what
        # classified this attachment as an image, while Teams serves its
        # attachment CDN as application/octet-stream, which the model rejects.
        declared = att.get("contentType")
        resolved = declared.split(";", 1)[0].strip().lower() if isinstance(declared, str) else ""
        if not concrete_image_mime.fullmatch(resolved):
            image_type = get_image_type(content)
            resolved = f"image/{image_type}" if image_type else mime or ""
        if not concrete_image_mime.fullmatch(resolved):
            skipped.append("image")
            continue
        images.append(Image(content=content, mime_type=resolved))

    files: List[File] = []
    for att in parsed.file_attachments:
        name = att.get("name")
        name = name if isinstance(name, str) else None
        url, preauthorized = _attachment_download_url(att)
        if not url:
            skipped.append(name or "file")
            continue
        try:
            use_token = bool(
                service_url and urlparse(url).hostname == urlparse(service_url).hostname and not preauthorized
            )
            content, mime = await _download_attachment(
                url, config, use_bot_token=use_token, max_file_size=max_file_size, name=name or "file"
            )
        except _AttachmentTooLarge:
            skipped.append(f"{name or 'file'} (too large)")
            continue
        except ValueError:
            skipped.append(name or "file")
            continue
        if not content or mime in _HTML_TYPES or _HTML_DOCUMENT_RE.match(content):
            skipped.append(name or "file")
            continue
        resolved_mime = mime
        if mime in _GENERIC_FILE_TYPES:
            info = att.get("content")
            file_type = info.get("fileType") if isinstance(info, dict) else None
            if content.startswith(b"%PDF-"):
                resolved_mime = _PDF_MIME
            else:
                resolved_mime = guess_type((name or "").lower())[0]
                if not resolved_mime and isinstance(file_type, str) and re.fullmatch(r"\.?[a-zA-Z0-9]+", file_type):
                    resolved_mime = guess_type("file." + file_type.lower().lstrip("."))[0]
        if resolved_mime == _PDF_MIME:
            if not content.startswith(b"%PDF-"):
                skipped.append(name or "file")
                continue
            if not name or not name.lower().endswith(".pdf") or not re.fullmatch(r"[^/\\:\x00-\x1f\x7f]+", name):
                name = "document.pdf"
        # An image uploaded from the paperclip arrives here rather than above:
        # Teams marks it as a file attachment, and only a pasted image carries an
        # image/* contentType. File's allowlist holds no image types at all, so
        # measuring one against it would drop the photo as unreadable.
        if concrete_image_mime.fullmatch(resolved_mime or ""):
            images.append(Image(content=content, mime_type=resolved_mime))
            continue
        if (
            resolved_mime in _ARCHIVE_MIME_TYPES
            or resolved_mime in _HTML_TYPES
            or resolved_mime not in File.valid_mime_types()
        ):
            skipped.append(name or "file")
            continue
        files.append(File(content=content, mime_type=resolved_mime, filename=name))

    if images:
        run_kwargs["images"] = images
    if files:
        run_kwargs["files"] = files

    return run_kwargs, skipped


_CONVERSATION_REF_KEY = "msteams_conversation_ref"


def build_conversation_ref(service_url: str, conversation_id: str, bot_identity: Optional[dict]) -> dict:
    return {
        "service_url": service_url,
        "conversation_id": conversation_id,
        "bot_identity": bot_identity,
    }


def extract_conversation_ref(session_data: Optional[dict]) -> Optional[dict]:
    if not session_data:
        return None
    ref = session_data.get(_CONVERSATION_REF_KEY)
    if not isinstance(ref, dict):
        return None
    if not ref.get("service_url") or not ref.get("conversation_id"):
        return None
    return ref


def merge_conversation_ref(session_data: Optional[dict], ref: dict) -> dict:
    """Merge the ref into a copy, preserving every other key already stored."""
    merged = dict(session_data) if session_data else {}
    merged[_CONVERSATION_REF_KEY] = ref
    return merged


_ADDRESS_KEY = "msteams_address"


def build_address(user_id: str, service_url: str, bot_identity: dict, tenant_id: str, aad_object_id: str) -> dict:
    """Where a checked sender can be reached in a new personal chat; stored only in a session the sender owns."""
    return {
        "user_id": user_id,
        "tenant_id": tenant_id,
        "aad_object_id": aad_object_id,
        "service_url": service_url,
        "bot_identity": bot_identity,
    }


def extract_address(session_data: Optional[dict]) -> Optional[dict]:
    address = session_data.get(_ADDRESS_KEY) if session_data else None
    if not isinstance(address, dict):
        return None
    if not all(isinstance(address.get(key), str) and address[key] for key in ("user_id", "tenant_id", "aad_object_id")):
        return None
    return address


def _connector_host(url: object) -> Optional[str]:
    """The host of an https URL with no credentials, query or fragment; None for anything else."""
    if not isinstance(url, str):
        return None
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return None
    if parsed.scheme == "https" and parsed.host and not (parsed.userinfo or parsed.query or parsed.fragment):
        return parsed.host
    return None


def is_trusted_destination(record: dict, config: MSTeamsConfig) -> bool:
    """Whether a stored reference or address is this bot's, at an https Bot Connector URL."""
    bot = record.get("bot_identity")
    return bool(
        config.app_id
        and isinstance(bot, dict)
        and bot.get("id") == f"28:{config.app_id}"
        and _connector_host(record.get("service_url"))
    )


def _retry_delay(response: httpx2.Response, attempt: int) -> Optional[float]:
    """Seconds to wait before retrying a throttled request; None when Teams asks for more than 30."""
    retry_after = response.headers.get("Retry-After", "").strip()
    delay: Optional[float] = None
    if retry_after.isascii() and retry_after.isdecimal():
        delay = float(retry_after)
    elif retry_after:
        try:
            date = parsedate_to_datetime(retry_after)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            delay = max(0, date.timestamp() - time.time())
        except (ValueError, OverflowError, OSError):
            pass
    if delay is None:
        return 2**attempt + random.uniform(0, 0.25)
    return None if delay > 30 else delay


class _RetryMiddleware:
    """Retries the given Bot Connector statuses at most three times; a delivered reply never fails on its body."""

    def __init__(self, statuses: Tuple[int, ...]) -> None:
        self._statuses = statuses

    async def send(self, context: MiddlewareContext, next: MiddlewareNext) -> httpx2.Response:
        attempt = 0
        while True:
            try:
                response = await next()
            except httpx2.HTTPStatusError as e:
                if attempt == 3 or e.response.status_code not in self._statuses:
                    raise
                delay = _retry_delay(e.response, attempt)
                if delay is None:
                    raise
                await asyncio.sleep(delay)
                attempt += 1
                continue
            read_json = response.json

            def safe_json(**kwargs: Any) -> Any:
                try:
                    return read_json(**kwargs)
                except (ValueError, RecursionError):
                    return {}

            response.json = safe_json  # type: ignore[method-assign]
            return response


def _sdk_client(config: MSTeamsConfig) -> Client:
    # The cached Agno token, resolved per request; none in the credential-free dev mode, so no Authorization header.
    token = partial(_get_bot_token, config) if config.app_id else None
    return Client(ClientOptions(timeout=config.request_timeout, token=token))


@asynccontextmanager
async def _connector(
    service_url: str, config: MSTeamsConfig, *, retry: bool, proactive: bool = False
) -> AsyncIterator[ApiClient]:
    client = _sdk_client(config)
    statuses = ((429, 412, 502, 504) if proactive else (429, 412)) if retry else ()
    client.use(_RetryMiddleware(statuses))
    try:
        with _teams_io():
            yield ApiClient(service_url, client)
    finally:
        await client.http.aclose()


def _account(identity: Optional[dict]) -> Optional[Account]:
    return Account.model_validate(identity) if identity else None


async def _post_activity(
    service_url: str,
    conversation_id: str,
    activity: Union[MessageActivityInput, TypingActivityInput],
    config: MSTeamsConfig,
    *,
    retry: bool = True,
    proactive: bool = False,
    recipient: Optional[dict] = None,
) -> None:
    try:
        async with _connector(service_url, config, retry=retry, proactive=proactive) as api:
            if recipient is None:
                await api.conversations.create_activity(conversation_id, activity)
            else:
                # A targeted message is shown only to the recipient, in the conversation
                targeted = activity.with_recipient(Account.model_validate(recipient), is_targeted=True)
                await api.conversations.create_targeted_activity(conversation_id, targeted)
    except Exception as e:
        log_error(f"Bot Connector activity post failed: {_format_exception(e)}", exc_info=False)
        raise


async def get_member(
    service_url: str, conversation_id: str, member_id: str, config: MSTeamsConfig
) -> Optional[TeamsChannelAccount]:
    """The sender's roster account from the Bot Connector; None when Teams cannot say."""
    try:
        async with _connector(service_url, config, retry=True) as api:
            return await api.conversations.get_member_by_id(conversation_id, member_id)
    except Exception as e:
        log_warning(f"Teams member lookup failed: {_format_exception(e)}", exc_info=False)
        return None


def validate_member(
    member: Optional[TeamsChannelAccount], from_id: str, activity_oid: object
) -> Optional[Tuple[str, str, TeamsChannelAccount]]:
    """Bind a roster account to the activity's sender: (tenant id, object id, account), or None."""
    if member is None or member.id != from_id:
        return None
    tenant_id = member.tenant_id
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        return None
    # The SDK reads aadObjectId, else objectId; a second, disagreeing one stays in the model's extra fields
    object_ids = [oid for oid in (member.aad_object_id, (member.model_extra or {}).get("objectId")) if oid is not None]
    if any(not isinstance(oid, str) or not oid.strip() for oid in object_ids) or len(set(object_ids)) > 1:
        return None
    roster_oid = object_ids[0] if object_ids else None
    if activity_oid is not None:
        if not isinstance(activity_oid, str) or not activity_oid.strip() or roster_oid not in (None, activity_oid):
            return None
        return tenant_id, activity_oid, member
    return (tenant_id, roster_oid, member) if roster_oid else None


async def create_conversation(address: dict, config: MSTeamsConfig) -> Optional[Tuple[str, str]]:
    """Open (or find) the personal chat with the address's user: its id and service URL; None when Teams refuses."""
    service_url = address["service_url"]
    # isGroup and bot are not SDK fields; the model keeps them as extras on the wire
    params = CreateConversationParams.model_validate(
        {
            "isGroup": False,
            "bot": address["bot_identity"],
            "members": [{"id": address["aad_object_id"]}],
            "channelData": {"tenant": {"id": address["tenant_id"]}},
        }
    )
    try:
        async with _connector(service_url, config, retry=True, proactive=True) as api:
            created = await api.conversations.create(params)
    except httpx2.HTTPStatusError as e:
        if e.response.status_code != 403:
            raise
        log_warning(f"Teams could not open a personal chat: {_format_exception(e)}", exc_info=False)
        return None
    except ValidationError:
        log_warning("Teams opened a personal chat without its id")
        return None
    # A different service URL is used only on the same Bot Connector host
    if created.service_url and _connector_host(created.service_url) == _connector_host(service_url):
        service_url = created.service_url
    return created.id, service_url


async def typing_indicator_async(
    service_url: str,
    conversation_id: str,
    config: MSTeamsConfig,
    reply_to_activity_id: Optional[str] = None,
    bot_identity: Optional[dict] = None,
) -> None:
    try:
        activity = TypingActivityInput(reply_to_id=reply_to_activity_id or None, from_=_account(bot_identity))
        await _post_activity(service_url, conversation_id, activity, config, retry=False)
    except Exception as e:
        log_warning(f"Typing indicator failed (non-fatal): {_format_exception(e)}", exc_info=False)


_MESSAGE_LIMIT_BYTES = 80_000
_LIST_MARKER = r"(?:[-+*]|[0-9]{1,9}[.)])[ \t]+"
_QUOTE_PREFIX = r"(?: {0,3}(?:> {0,3})*>[ \t]?)?"
_CONTAINER_PREFIX = rf"{_QUOTE_PREFIX} {{0,3}}(?:{_LIST_MARKER})?"
_FENCE_LINE = re.compile(
    rf"^(?P<quotes>{_QUOTE_PREFIX})(?P<indent> *)(?P<list>{_LIST_MARKER})?(`{{3,}}|~{{3,}})([^\r\n]*)(?:\r?\n|$)",
    re.MULTILINE,
)
_ATX_HEADING = re.compile(rf"^({_CONTAINER_PREFIX})#{{1,6}}[ \t]+(.*)$")
_INLINE_CODE = re.compile(r"(?<![`\\])(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)
_REASONING_EMPHASIS = re.compile(rf"{_INLINE_CODE.pattern}|\\.|(?P<emphasis>[_*])")
_NON_PROSE_INLINE = re.compile(
    rf"{_INLINE_CODE.pattern}|^ {{0,3}}(?: {{4}}|\t)[^\n]*"
    r"|!?\[[^\[\]\n]*\](?:\((?:[^()\n]|\([^()\n]*\))*\)|\[[^\]\n]*\])?"
    r"|\b(?:[a-z][a-z0-9+.-]*://|www\.|mailto:|[\w.-]+\.[a-z]{2,}/)[^\s<>]+|<[^<>\s]+>"
    r"|(?<![\w@])[\w.!#$%&'*+/=?^_`{|}~-]+@[\w-]+(?:\.[\w-]+)+",
    re.IGNORECASE | re.DOTALL | re.MULTILINE,
)
_TABLE_SEPARATOR = re.compile(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?")
_BLOCK_LINE = re.compile(rf" {{0,3}}(?:>|#{{1,6}}(?:[ \t]|$)|{_LIST_MARKER}|\t)| {{4}}")
_SETEXT_LINE = re.compile(r"[=-]+")


def _markdown_blocks(text: str) -> Iterator[Tuple[str, bool]]:
    """Yield prose and fenced blocks in order, keeping the original text."""
    start = 0
    fence = ""
    quote_depth = max_indent = 0
    for match in _FENCE_LINE.finditer(text):
        quotes, indent, list_marker, marker, rest = match.groups()
        if not fence:
            if (len(indent) > 3 and not text[start : match.start()].strip()) or (marker[0] == "`" and "`" in rest):
                continue
            yield text[start : match.start()], False
            start = match.start()
            fence = marker
            quote_depth = quotes.count(">")
            max_indent = 3 + len(indent) + len(list_marker or "")
        elif (
            quotes.count(">") == quote_depth
            and len(indent) <= max_indent
            and marker.startswith(fence)
            and not list_marker
            and not rest.strip()
        ):
            yield text[start : match.end()], True
            start = match.end()
            fence = ""
    yield text[start:], bool(fence)


def _format_markdown(text: str, *, reasoning: bool, headings: bool = True) -> str:
    chunks = []
    for block, fenced in _markdown_blocks(text):
        if fenced:
            chunks.append(block)
            continue
        lines = block.split("\n")
        code = iter(_INLINE_CODE.finditer(block))
        span = next(code, None)
        table = in_container = blank = False
        offset = 0
        for index, line in enumerate(lines):
            raw = line.removesuffix("\r")
            following = lines[index + 1] if index + 1 < len(lines) else ""
            while span is not None and span.end() <= offset:
                span = next(code, None)
            line_end = offset + len(raw)
            inside_code = span is not None and span.start() < offset
            has_code = span is not None and span.start() < line_end
            while span is not None and span.end() <= line_end:
                span = next(code, None)
            continues_code = span is not None and span.start() < line_end
            offset += len(line) + 1
            table = "|" in raw and (table or bool(_TABLE_SEPARATOR.fullmatch(following.strip())))
            if blank and not raw.startswith(("  ", "\t")):
                in_container = False
            blank = not raw.strip()
            if re.match(rf" {{0,3}}(?:>|{_LIST_MARKER})", raw):
                in_container = True
            heading = _ATX_HEADING.fullmatch(raw)
            if heading and headings and not inside_code:
                prefix, title = heading.groups()
                title = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", title).strip()
                if title and not re.fullmatch(r"(?:\*\*.+\*\*|__.+__)", title):
                    title = f"**{title}**"
                formatted = prefix + title
                if title and not in_container and following.strip() and not _BLOCK_LINE.match(following):
                    formatted += "  "
            elif (
                blank
                or in_container
                or table
                or (has_code and (not reasoning or inside_code or continues_code))
                or _BLOCK_LINE.match(raw)
                or _SETEXT_LINE.fullmatch(raw.strip())
                or _SETEXT_LINE.fullmatch(following.strip())
            ):
                continue
            else:
                formatted = raw
                if reasoning:
                    escaped = _REASONING_EMPHASIS.sub(
                        lambda match: "\\" + match["emphasis"] if match["emphasis"] else match[0], raw.strip()
                    )
                    formatted = f"_{escaped}_"
                # Teams collapses soft newlines in plain paragraphs.
                if (
                    not has_code
                    and following.strip()
                    and not _BLOCK_LINE.match(following)
                    and not raw.endswith(("  ", "\\"))
                ):
                    formatted += "  "
            lines[index] = formatted + line[len(raw) :]
        chunks.append("\n".join(lines))
    return "".join(chunks)


def _render_mentions(text: str, ids: Dict[str, str]) -> Tuple[str, List[Tuple[int, int, dict]]]:
    names = "|".join(re.escape(name) for name in sorted(ids, key=len, reverse=True))
    pattern = re.compile(rf"(?<![\w@\\])@({names})(?![\w@]|[-.'’]\w)")
    chunks = []
    mentions: List[Tuple[int, int, dict]] = []
    offset = 0
    for block, fenced in _markdown_blocks(text):
        if fenced:
            chunks.append(block)
            offset += len(block)
            continue
        spans = iter(_NON_PROSE_INLINE.finditer(block))
        span = next(spans, None)
        start = 0
        for match in pattern.finditer(block):
            while span is not None and span.end() <= match.start():
                span = next(spans, None)
            if span is not None and span.start() < match.end():
                continue
            name = match[1]
            tag = f"<at>{name}</at>"
            if len(tag.encode("utf-16-le", errors="surrogatepass")) > _MESSAGE_LIMIT_BYTES:
                continue
            chunks.extend((block[start : match.start()], tag))
            offset += match.start() - start
            mentions.append(
                (
                    offset,
                    offset + len(tag),
                    {"type": "mention", "text": tag, "mentioned": {"id": ids[name], "name": name}},
                )
            )
            offset += len(tag)
            start = match.end()
        chunks.append(block[start:])
        offset += len(block) - start
    return "".join(chunks), mentions


def _split_message(
    text: str, limit_bytes: int = _MESSAGE_LIMIT_BYTES, *, protected: Sequence[Tuple[int, int]] = ()
) -> List[str]:
    if limit_bytes < 2:
        raise ValueError("limit_bytes must be at least 2")
    parts = []
    spans = iter(protected)
    span = next(spans, None)
    start = 0
    while start < len(text):
        end = start
        size = 0
        while end < len(text):
            char_size = 4 if ord(text[end]) > 0xFFFF else 2
            if size + char_size > limit_bytes:
                break
            size += char_size
            end += 1
        if end == start:
            raise ValueError("limit_bytes is too small for a character")
        if end < len(text):
            newline = text.rfind("\n", start, end)
            if newline >= start:
                end = newline + 1
        while span is not None and span[1] <= end:
            span = next(spans, None)
        if span is not None and span[0] < end:
            end = span[0]
        parts.append(text[start:end])
        start = end
    return parts


# Teams shows inline images up to 1 MB and 1024 px a side (PNG, JPEG, static GIF), ten attachments to a message
_MAX_ACTIVITY_ATTACHMENTS = 10
_MAX_IMAGE_BYTES = 1024 * 1024
_MAX_IMAGE_DIMENSION = 1024
_IMAGE_SKIP_NOTE = "[Some images could not be shown]"


def _fits_image(width: int, height: int) -> bool:
    return 0 < width <= _MAX_IMAGE_DIMENSION and 0 < height <= _MAX_IMAGE_DIMENSION


_PNG_BIT_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}


def _valid_png(data: bytes) -> bool:
    if len(data) < 33 or data[8:16] != b"\x00\x00\x00\x0dIHDR":
        return False
    width, height, depth, color_type, compression, filter_method, interlace = unpack_from(">IIBBBBB", data, 16)
    if (
        not _fits_image(width, height)
        or depth not in _PNG_BIT_DEPTHS.get(color_type, ())
        or compression != 0
        or filter_method != 0
        or interlace not in (0, 1)
    ):
        return False
    pos = 8
    pixels = False
    while pos + 12 <= len(data):
        size, kind = unpack_from(">I4s", data, pos)
        end = pos + 8 + size
        if end + 4 > len(data) or crc32(data[pos + 4 : end]) != unpack_from(">I", data, end)[0]:
            return False
        if kind == b"IDAT" and size:
            pixels = True
        if kind == b"IEND":
            return pixels and size == 0 and end + 4 == len(data)
        pos = end + 4
    return False


_JPEG_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _valid_jpeg(data: bytes) -> bool:
    pos = 2
    frame = False
    scan = False
    in_scan = False
    while pos < len(data):
        marker = data.find(b"\xff", pos) if in_scan else pos
        if marker < 0 or data[marker] != 0xFF:
            return False
        scan = scan or (in_scan and marker > pos)
        pos = marker + 1
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos == len(data):
            return False
        code = data[pos]
        pos += 1
        # Entropy-coded data can contain stuffed FF bytes and restart markers.
        if in_scan and (code == 0 or 0xD0 <= code <= 0xD7):
            scan = scan or code == 0
            continue
        if code == 0xD9:
            return frame and scan and pos == len(data)
        if code in (0, 0xD8) or 0xD0 <= code <= 0xD7 or pos + 2 > len(data):
            return False
        size = unpack_from(">H", data, pos)[0]
        if size < 2 or pos + size > len(data):
            return False
        if code in _JPEG_SOF:
            if size < 11 or size != 8 + 3 * data[pos + 7] or not _fits_image(*unpack_from(">HH", data, pos + 3)):
                return False
            frame = True
        in_scan = code == 0xDA
        if in_scan and (not frame or size < 8 or size != 6 + 2 * data[pos + 2]):
            return False
        pos += size
    return False


def _valid_gif(data: bytes) -> bool:
    """A complete GIF with one frame: Teams shows only static GIFs."""
    if len(data) < 14 or not _fits_image(*unpack_from("<HH", data, 6)):
        return False

    def palette_size(flags: int) -> int:
        return 3 * (2 << (flags & 7)) if flags & 0x80 else 0

    pos = 13 + palette_size(data[10])
    frame = False
    while pos < len(data):
        kind = data[pos]
        if kind == 0x3B:
            return frame and pos == len(data) - 1
        if kind == 0x2C:
            if frame or pos + 10 > len(data) or not _fits_image(*unpack_from("<HH", data, pos + 5)):
                return False
            pos += 10 + palette_size(data[pos + 9])
            if pos + 1 >= len(data) or not 2 <= data[pos] <= 8 or data[pos + 1] == 0:
                return False
            pos += 1  # LZW minimum code size, then length-prefixed data blocks.
            frame = True
        elif kind == 0x21:
            pos += 2  # Extension introducer and label.
        else:
            return False
        while pos < len(data) and data[pos]:
            pos += 1 + data[pos]
        pos += 1  # Sub-block terminator.
    return False


_INLINE_IMAGE_CHECKS = {"png": _valid_png, "jpeg": _valid_jpeg, "gif": _valid_gif}


def _inline_image_type(data: bytes) -> Optional[str]:
    """The MIME type of an image Teams can show inline, None for any other bytes."""
    if len(data) > _MAX_IMAGE_BYTES:
        return None
    image_type = get_image_type(data)
    check = _INLINE_IMAGE_CHECKS.get(image_type or "")
    return f"image/{image_type}" if check is not None and check(data) else None


def _read_image_file(filepath: Union[str, Path]) -> bytes:
    # One byte past the limit is enough to know an image is too large
    with Path(filepath).open("rb") as stream:
        return stream.read(_MAX_IMAGE_BYTES + 1)


def _link_size(url: Optional[str]) -> int:
    """UTF-16 bytes a link adds to a message; inline data URIs do not count against the text limit."""
    if not url or url.startswith("data:"):
        return 0
    return len(url.encode("utf-16-le", errors="surrogatepass"))


async def images_to_attachments(
    images: Optional[Sequence[Image]], exclude_ids: Set[str], *, allow_filepath: bool
) -> Tuple[List[Attachment], int]:
    """Teams attachments for the images a run produced, and how many of them cannot be sent."""
    attachments: List[Attachment] = []
    skipped = 0
    for image in images or ():
        # A workflow's output also lists the images it was given
        if image.id in exclude_ids:
            continue
        if image.url:
            try:
                parsed_url = urlparse(image.url)
            except ValueError:
                skipped += 1
                continue
            if parsed_url.scheme != "https" or not parsed_url.hostname or _link_size(image.url) > _MESSAGE_LIMIT_BYTES:
                skipped += 1
                continue
            mime = image.mime_type or guess_type(parsed_url.path)[0]
            content_type = mime if mime and mime.startswith("image/") else "image/png"
            attachments.append(Attachment(content_type=content_type, content_url=image.url, name="image"))
            continue

        data = image.content
        # Only when the caller knows the path names a file on this machine, not on a remote AgentOS
        if data is None and allow_filepath and image.filepath:
            try:
                data = await asyncio.to_thread(_read_image_file, image.filepath)
            except (OSError, ValueError):
                skipped += 1
                continue
        inline_type = _inline_image_type(data) if data else None
        if inline_type is None or data is None:
            skipped += 1
            continue
        encoded = b64encode(data).decode("ascii")
        attachments.append(
            Attachment(content_type=inline_type, content_url=f"data:{inline_type};base64,{encoded}", name="image")
        )
    return attachments, skipped


def _message_text(message: Any) -> str:
    if message is None or isinstance(message, str):
        return message or ""
    from pydantic import BaseModel

    return message.model_dump_json(indent=2) if isinstance(message, BaseModel) else str(message)


def with_image_skip_note(message: Any) -> str:
    text = _message_text(message)
    return f"{text}\n\n{_IMAGE_SKIP_NOTE}" if text.strip() else _IMAGE_SKIP_NOTE


def plan_activities(text_parts: List[str], attachments: List[Attachment]) -> List[Tuple[str, List[Attachment]]]:
    """Pair message parts with attachments in order: ten per activity, links within the text budget."""
    sized = [(attachment, _link_size(attachment.content_url)) for attachment in attachments]
    if any(size > _MESSAGE_LIMIT_BYTES for _, size in sized):
        last_text = text_parts[-1] if text_parts else ""
        text_parts = text_parts[:-1] + _split_message(with_image_skip_note(last_text))

    activities: List[Tuple[str, List[Attachment]]] = [(part, []) for part in text_parts[:-1]]
    text = text_parts[-1] if text_parts else ""
    text_bytes = len(text.encode("utf-16-le", errors="surrogatepass"))
    batch: List[Attachment] = []
    for attachment, size in sized:
        if size > _MESSAGE_LIMIT_BYTES:
            continue
        if len(batch) == _MAX_ACTIVITY_ATTACHMENTS or text_bytes + size > _MESSAGE_LIMIT_BYTES:
            activities.append((text, batch))
            text, batch, text_bytes = "", [], 0
        batch.append(attachment)
        text_bytes += size
    if text or batch:
        activities.append((text, batch))
    return activities


async def send_teams_message_async(
    service_url: str,
    conversation_id: str,
    message: Any,
    config: MSTeamsConfig,
    reply_to_activity_id: Optional[str] = None,
    italics: bool = False,
    bot_identity: Optional[dict] = None,
    *,
    retry: bool = True,
    proactive: bool = False,
    mention_ids: Optional[Dict[str, str]] = None,
    recipient: Optional[dict] = None,
    attachments: Optional[List[Attachment]] = None,
) -> None:
    """Post a markdown message and its attachments, serialising a pydantic model if given one; with ``recipient``,
    only they see it.

    Empty payloads are skipped: the Bot Connector rejects them. ``bot_identity``
    becomes the outbound ``from``, and omitting it is not a safe degradation --
    the Connector answers a proactive send with no ``from`` as
    ``400 MissingProperty: The 'Activity.From' field is required`` (measured
    against Web Chat). This is why the conversation reference persists it.
    """
    message = _message_text(message)
    if message.strip():
        message = _format_markdown(message, reasoning=italics)
    if not message.strip():
        if not attachments:
            return
        message = ""
    mentions: List[Tuple[int, int, dict]] = []
    if mention_ids and not italics:
        message, mentions = _render_mentions(message, mention_ids)

    sender = _account(bot_identity)
    pending = iter(mentions)
    mention = next(pending, None)
    end = 0
    parts = _split_message(message, protected=[(start, stop) for start, stop, _ in mentions])
    for part, batch in plan_activities(parts, attachments or []):
        end += len(part)
        entities = []
        while mention is not None and mention[1] <= end:
            if mention[2] not in entities:
                entities.append(mention[2])
            mention = next(pending, None)
        activity = MessageActivityInput(
            text=part or None,
            text_format="markdown" if part else None,
            reply_to_id=reply_to_activity_id or None,
            from_=sender,
            entities=[MentionEntity.model_validate(entity) for entity in entities] or None,
            attachments=batch or None,
        )
        await _post_activity(
            service_url, conversation_id, activity, config, retry=retry, proactive=proactive, recipient=recipient
        )
