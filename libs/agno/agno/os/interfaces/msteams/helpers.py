import asyncio
import json
import logging
import mimetypes
import os
import random
import re
import sys
import threading
import time
import traceback
import warnings
import weakref
from base64 import b64encode
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from functools import partial
from pathlib import Path
from struct import unpack_from
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncIterator,
    Callable,
    Dict,
    Iterator,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)
from urllib.parse import urlparse
from zlib import crc32

import httpx

try:
    import httpx2
    from microsoft_teams.api import Account, ApiClient
    from microsoft_teams.api.activities import MessageActivityInput, TypingActivityInput
    from microsoft_teams.api.models import Attachment, MentionEntity, TeamsChannelAccount
    from microsoft_teams.common import Client, ClientOptions, ExperimentalWarning
    from microsoft_teams.common.http import MiddlewareContext, MiddlewareNext

    with warnings.catch_warnings():
        # The SDK builds a preview HTML-widget default at import time; Agno uses no preview API
        warnings.filterwarnings(
            "ignore", category=ExperimentalWarning, module=r"microsoft_teams\.apps\.utils\.html_widget"
        )
        # The stream's own SDK types, imported here so a partial install reports the same message
        from microsoft_teams.apps import HttpStream, TerminalStreamError  # noqa: F401
except ImportError as e:
    if sys.version_info < (3, 11):
        raise ImportError("The Microsoft Teams interface requires Python 3.11 or newer.") from e
    raise ImportError("`microsoft-teams-apps` not installed. Please install using `pip install 'agno[msteams]'`") from e

from agno.os.interfaces.msteams.formatting import (
    _MESSAGE_LIMIT_BYTES,
    _format_markdown,
    _render_mentions,
    _split_message,
)
from agno.utils.log import log_error, log_warning
from agno.utils.media import get_image_type

if TYPE_CHECKING:
    from agno.media import Image

_LOGIN_BASE = "https://login.microsoftonline.com"
_BOT_SCOPE = "https://api.botframework.com/.default"

_EXPIRY_MARGIN = 60


def dev_bypass_enabled() -> bool:
    """Allow credential-free local development only when explicitly enabled."""
    return os.getenv("MICROSOFT_APP_SKIP_JWT_VALIDATION", "").lower() == "true"


class _MissingBotToken(RuntimeError):
    """The token endpoint answered without an access token; its fixed message is safe to log."""

    def __init__(self) -> None:
        super().__init__("Bot Framework token response missing access_token")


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


_filters_installed = False


@contextmanager
def _teams_io() -> Iterator[None]:
    global _filters_installed
    if not _filters_installed:
        # Installed by the first Teams call rather than the import, and scoped to Agno's Teams calls: model providers
        # log through httpx and httpx2 in the same process
        for name in _QUIET_LOGGERS:
            _quiet_logger(name, lambda record: _TEAMS_IO.get())
        _filters_installed = True
    token = _TEAMS_IO.set(True)
    try:
        yield
    finally:
        _TEAMS_IO.reset(token)


def _plain_code(value: Any) -> str:
    """`value` when it is a plain code such as `BadArgument`; other text can carry ids or URLs."""
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value) else "unknown"


def _error_code(response: Union[httpx.Response, httpx2.Response]) -> str:
    """The error code from a Teams JSON error body."""
    try:
        body = response.json()
    except (ValueError, RecursionError, httpx.ResponseNotRead, httpx2.ResponseNotRead):
        return "unknown"
    error = body.get("error") if isinstance(body, dict) else None
    return _plain_code(error.get("code") if isinstance(error, dict) else None)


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
            details += f" status={error.response.status_code}, code={_error_code(error.response)}"
        return details
    # URL-free exception text can still carry a token, user ID or model input.
    if isinstance(error, _MissingBotToken):
        return str(error)
    if isinstance(error, json.JSONDecodeError):
        return f"{kind}: invalid JSON at line {error.lineno}, column {error.colno}"
    # Where an unexpected error was raised, never its message
    frames = traceback.extract_tb(error.__traceback__)
    return f"{kind} at {os.path.basename(frames[-1].filename)}:{frames[-1].lineno}" if frames else kind


@dataclass
class MSTeamsConfig:
    app_id: str
    app_password: str = field(repr=False)
    tenant_id: str
    request_timeout: int = 30

    _cached_token: Optional[str] = field(default=None, repr=False)
    _token_expires_at: float = field(default=0.0, repr=False)
    # One token request at a time per event loop: an asyncio lock belongs to one loop, and send_alert runs each call in
    # its own
    _token_locks: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = field(
        default_factory=weakref.WeakKeyDictionary, repr=False, compare=False
    )
    _token_locks_guard: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def _token_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        with self._token_locks_guard:
            # A lock holds its loop, so a closed loop's entry is never collected on its own
            for closed in [known for known in list(self._token_locks) if known.is_closed()]:
                self._token_locks.pop(closed, None)
            return self._token_locks.setdefault(loop, asyncio.Lock())

    @classmethod
    def init(
        cls,
        app_id: Optional[str] = None,
        app_password: Optional[str] = None,
        tenant_id: Optional[str] = None,
        request_timeout: int = 30,
    ) -> "MSTeamsConfig":
        """Resolve and validate credentials from args, then MICROSOFT_APP_* env vars."""
        aid = (app_id or os.getenv("MICROSOFT_APP_ID") or "").strip()
        secret = (app_password or os.getenv("MICROSOFT_APP_PASSWORD") or "").strip()
        tid = (tenant_id or os.getenv("MICROSOFT_APP_TENANT_ID") or "").strip()

        # Both must be missing, not either: half-configured would leave app_id
        # empty, which the validator reads as "no credentials" and waves past.
        if dev_bypass_enabled() and not aid and not secret:
            log_warning("MSTeams: MICROSOFT_APP_SKIP_JWT_VALIDATION=true — Bot Framework JWT check disabled")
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
    if config._cached_token and config._token_expires_at - _EXPIRY_MARGIN > time.time():
        return config._cached_token
    async with config._token_lock():
        # A request that waited on the lock uses the token the one before it fetched
        now = time.time()
        if config._cached_token and config._token_expires_at - _EXPIRY_MARGIN > now:
            return config._cached_token
        return await _fetch_bot_token(config, now)


async def _fetch_bot_token(config: MSTeamsConfig, now: float) -> str:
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
        raise _MissingBotToken()

    config._cached_token = token
    config._token_expires_at = now + int(payload.get("expires_in", 3600))
    return token


@dataclass
class ActivityContent:
    text: str

    image_attachments: List[dict] = field(default_factory=list)
    file_attachments: List[dict] = field(default_factory=list)
    mention_ids: Dict[str, str] = field(default_factory=dict, repr=False)


_HTML_TYPES = {"text/html", "application/xhtml+xml"}
_GENERIC_FILE_TYPES = {None, "application/octet-stream", "binary/octet-stream"}
_PDF_TYPE = "application/pdf"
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

    # As in Slack, a mention that opens or closes the message only addresses the bot and is removed; one inside a
    # sentence keeps the bot's name, so the sentence still reads right
    remove.sort()
    gaps = [text[a:b] for a, b in zip([0, *(r for _, r in remove)], [*(left for left, _ in remove), len(text)])]
    blank = re.compile(rf"{space}*", re.IGNORECASE)
    leading = next((index for index, gap in enumerate(gaps[:-1]) if not blank.fullmatch(gap)), len(remove))
    trailing = 0
    if leading < len(remove) and re.fullmatch(rf"{space}*[.!?]*{space}*", gaps[-1], re.IGNORECASE):
        trailing = 1
        while leading < len(remove) - trailing and blank.fullmatch(gaps[-1 - trailing]):
            trailing += 1
    parts = []
    for index, gap in enumerate(gaps):
        gap = re.sub(rf"^{space}+|{space}+$", "", gap, flags=re.IGNORECASE)
        if leading and index == leading:
            # The comma after an address goes with it
            gap = gap.removeprefix(",").removeprefix(":").lstrip()
        if trailing and index == len(remove) - trailing:
            gap = gap.rstrip(",:").rstrip()
        parts.append(gap)
        if leading <= index < len(remove) - trailing:
            left, right = remove[index]
            name = " ".join(_MENTION_TAG_RE.findall(text[left:right]))
            parts.append(" ".join(re.sub("&nbsp;", " ", name, flags=re.IGNORECASE).split()))
    cleaned = " ".join(part for part in parts if part)
    if trailing:
        # A closing mention's sentence punctuation stays on the sentence
        cleaned = re.sub(r" ([.!?]+)$", r"\1", cleaned)
    return _MENTION_TAG_RE.sub(r"@\1", cleaned).strip()


def _mention_ids(activity: dict) -> Dict[str, str]:
    recipient = activity.get("recipient")
    bot_id = recipient.get("id") if isinstance(recipient, dict) else None
    people = [activity.get("from")]
    entities = activity.get("entities")
    if isinstance(entities, list):
        people.extend(e.get("mentioned") for e in entities if isinstance(e, dict) and e.get("type") == "mention")

    ids_by_name: Dict[str, Set[str]] = {}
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
    """Parse a message activity: no content when it has nothing to read; bot-only mentions stay as empty text."""
    raw_text = activity.get("text")
    text = _clean_mention_text(raw_text, activity.get("recipient"), activity.get("entities"))

    image_atts: List[dict] = []
    file_atts: List[dict] = []
    attachments = activity.get("attachments")
    attachments = attachments if isinstance(attachments, list) else []
    has_other_attachment = False
    for att in attachments:
        if not isinstance(att, dict):
            continue
        declared = att.get("contentType")
        content_type = declared.split(";", 1)[0].strip().lower() if isinstance(declared, str) else ""
        if content_type in _HTML_TYPES:
            # Teams' HTML copy of the message text
            continue
        if content_type.startswith("image/"):
            image_atts.append(att)
        elif (
            content_type in (*_GENERIC_FILE_TYPES, _TEAMS_FILE_TYPE, _PDF_TYPE)
            or att.get("name")
            or _attachment_download_url(att)[0]
        ):
            file_atts.append(att)
        else:
            has_other_attachment = True

    if not (text or image_atts or file_atts):
        # Only stripping a bot mention can turn nonblank text into empty text.
        if has_other_attachment or not isinstance(raw_text, str) or not raw_text.strip():
            return None

    return ActivityContent(
        text=text,
        image_attachments=image_atts,
        file_attachments=file_atts,
        mention_ids=_mention_ids(activity),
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
_ARCHIVE_TYPES = {"application/zip", "application/x-zip-compressed", "application/x-zip"}
_HTML_DOCUMENT_RE = re.compile(rb"(?:\xef\xbb\xbf)?\s*<(?:!doctype\s+html|html|head|body)(?=[\s>])", re.IGNORECASE)


def _resolved_path(path: str) -> str:
    # Dot segments, percent-encoded ones included, are resolved so a path cannot climb out of the service URL's path
    segments: List[str] = []
    for segment in path.lstrip("/").split("/"):
        folded = segment.lower()
        if folded in (".", "%2e"):
            continue
        if folded in ("..", ".%2e", "%2e.", "%2e%2e"):
            if segments:
                segments.pop()
            continue
        segments.append(segment)
    # Escapes mean the same in either case
    return re.sub(r"%[0-9A-Fa-f]{2}", lambda escape: escape[0].upper(), "/" + "/".join(segments))


def _under_service_url(url: str, service_url: Optional[str]) -> bool:
    """Whether the bot token may go to `url`, as the Teams SDK decides (`is_under_service_url` in
    microsoft_teams.apps.files.download, which the package does not export): https, the service URL's scheme, host and
    port, and a path under the service URL's path."""
    if not service_url:
        return False
    try:
        target, base = urlparse(url), urlparse(service_url)
        same_origin = (target.scheme.lower(), target.hostname, target.port) == (
            base.scheme.lower(),
            base.hostname,
            base.port,
        )
    except ValueError:
        return False
    if base.scheme.lower() != "https" or not same_origin:
        return False
    # One trailing slash, so `/amer` does not match `/americas`
    return _resolved_path(target.path).startswith(_resolved_path(base.path).rstrip("/") + "/")


async def _download_attachment(
    url: str,
    config: MSTeamsConfig,
    use_bot_token: bool = False,
    max_file_size: int = 1_073_741_824,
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
            log_warning(f"MSTeams: attachment token failed: {_format_exception(e)}", exc_info=False)

    try:
        with _teams_io():
            async with httpx.AsyncClient(
                timeout=config.request_timeout, event_hooks={"request": [require_https]}
            ) as client:
                async with client.stream("GET", url, headers=headers, follow_redirects=True) as resp:
                    try:
                        resp.raise_for_status()
                    except httpx.HTTPStatusError as e:
                        log_warning(f"MSTeams: attachment download failed: {_format_exception(e)}", exc_info=False)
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
        log_warning(f"MSTeams: attachment download failed: {_format_exception(e)}", exc_info=False)
        return None, None


async def download_attachments_async(
    parsed: ActivityContent,
    config: MSTeamsConfig,
    service_url: Optional[str] = None,
    max_file_size: int = 1_073_741_824,
) -> Tuple[dict, List[str], List[str]]:
    """Returns (run_kwargs, skipped_labels, too_large_labels); run_kwargs splats into ``entity.arun``.

    Every skipped attachment has a label; the ones over ``max_file_size`` are also in ``too_large_labels``.
    """
    from agno.media import File, Image

    run_kwargs: dict = {}
    skipped: List[str] = []
    too_large: List[str] = []

    concrete_image_mime = re.compile(r"image/[a-z0-9][a-z0-9!#$%&'+.^_`|~-]*")
    images: List[Image] = []
    for att in parsed.image_attachments:
        url, preauthorized = _attachment_download_url(att)
        if not url:
            skipped.append("image")
            continue
        try:
            use_token = not preauthorized and _under_service_url(url, service_url)
            content, mime = await _download_attachment(
                url, config, use_bot_token=use_token, max_file_size=max_file_size
            )
        except _AttachmentTooLarge:
            too_large.append(f"{att.get('name') or 'image'} (too large)")
            skipped.append(too_large[-1])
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
            use_token = not preauthorized and _under_service_url(url, service_url)
            content, mime = await _download_attachment(
                url, config, use_bot_token=use_token, max_file_size=max_file_size
            )
        except _AttachmentTooLarge:
            too_large.append(f"{name or 'file'} (too large)")
            skipped.append(too_large[-1])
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
                resolved_mime = _PDF_TYPE
            else:
                resolved_mime = mimetypes.guess_type((name or "").lower())[0]
                if not resolved_mime and isinstance(file_type, str) and re.fullmatch(r"\.?[a-zA-Z0-9]+", file_type):
                    resolved_mime = mimetypes.guess_type("file." + file_type.lower().lstrip("."))[0]
        if resolved_mime == _PDF_TYPE:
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
            resolved_mime in _ARCHIVE_TYPES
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

    return run_kwargs, skipped, too_large


# A throttled request, or one whose precondition changed, is sent again at most this many times
_MAX_RETRIES = 3
# A longer Retry-After stops the retries instead of holding the reply back
_MAX_RETRY_AFTER_SECONDS = 30
_RETRY_STATUSES = (429, 412)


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
    return None if delay > _MAX_RETRY_AFTER_SECONDS else delay


# Raised before a request reaches Teams (the bot-token fetch uses httpx), so sending it again never posts twice
_NEVER_SENT = (
    httpx2.ConnectError,
    httpx2.ConnectTimeout,
    httpx2.PoolTimeout,
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
)
_RECONNECT_DELAY_SECONDS = 0.5


def _maybe_delivered(error: BaseException) -> bool:
    """Whether a failed post may still have reached Teams: it was sent, and the answer was lost or a server error.

    Teams documents no way to read a sent activity back, so such a post is neither repeated nor reported as lost.
    """
    if isinstance(error, httpx2.HTTPStatusError):
        return error.response.status_code >= 500
    return isinstance(error, httpx2.TransportError) and not isinstance(error, _NEVER_SENT)


class _RetryMiddleware:
    """Retries the given Bot Connector statuses at most three times, and a request that never left once.

    A delivered reply never fails on its body.
    """

    def __init__(self, statuses: Tuple[int, ...]) -> None:
        self._statuses = statuses

    async def send(self, context: MiddlewareContext, next: MiddlewareNext) -> httpx2.Response:
        attempt = 0
        reconnected = False
        while True:
            try:
                response = await next()
            except _NEVER_SENT:
                if reconnected:
                    raise
                reconnected = True
                await asyncio.sleep(_RECONNECT_DELAY_SECONDS)
                continue
            except httpx2.HTTPStatusError as e:
                if attempt == _MAX_RETRIES or e.response.status_code not in self._statuses:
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
    statuses = ((*_RETRY_STATUSES, 502, 504) if proactive else _RETRY_STATUSES) if retry else ()
    # Even without status retries, a request that never left is sent again once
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
) -> None:
    try:
        async with _connector(service_url, config, retry=retry, proactive=proactive) as api:
            await api.conversations.create_activity(conversation_id, activity)
    except Exception as e:
        log_error(f"MSTeams: activity post failed: {_format_exception(e)}", exc_info=False)
        raise


async def get_member(
    service_url: str, conversation_id: str, member_id: str, config: MSTeamsConfig
) -> Optional[TeamsChannelAccount]:
    """The sender's roster account from the Bot Connector; None when Teams cannot say."""
    try:
        async with _connector(service_url, config, retry=True) as api:
            return await api.conversations.get_member_by_id(conversation_id, member_id)
    except Exception as e:
        log_warning(f"MSTeams: member lookup failed: {_format_exception(e)}", exc_info=False)
        return None


async def typing_indicator_async(
    service_url: str,
    conversation_id: str,
    config: MSTeamsConfig,
    reply_to_activity_id: Optional[str] = None,
    bot_identity: Optional[dict] = None,
) -> None:
    try:
        activity = TypingActivityInput(reply_to_id=reply_to_activity_id or None, from_=_account(bot_identity))
        # Not through _post_activity, which logs a failure as an error before this warning would log it again
        async with _connector(service_url, config, retry=False) as api:
            await api.conversations.create_activity(conversation_id, activity)
    except Exception as e:
        log_warning(f"MSTeams: typing indicator failed (non-fatal): {_format_exception(e)}", exc_info=False)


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
    images: Optional[Sequence["Image"]], exclude_ids: Set[str], *, allow_filepath: bool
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
            mime = image.mime_type or mimetypes.guess_type(parsed_url.path)[0]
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
    # images_to_attachments leaves out links longer than the budget, so every attachment fits a message
    sized = [(attachment, _link_size(attachment.content_url)) for attachment in attachments]
    activities: List[Tuple[str, List[Attachment]]] = [(part, []) for part in text_parts[:-1]]
    text = text_parts[-1] if text_parts else ""
    text_bytes = len(text.encode("utf-16-le", errors="surrogatepass"))
    batch: List[Attachment] = []
    for attachment, size in sized:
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
    attachments: Optional[List[Attachment]] = None,
) -> None:
    """Post a markdown message and its attachments, serialising a pydantic model if given one.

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
            # A message of images only has no text
            text=part or None,
            text_format="markdown" if part else None,
            reply_to_id=reply_to_activity_id or None,
            from_=sender,
            entities=[MentionEntity.model_validate(entity) for entity in entities] or None,
            attachments=batch or None,
        )
        await _post_activity(service_url, conversation_id, activity, config, retry=retry, proactive=proactive)
