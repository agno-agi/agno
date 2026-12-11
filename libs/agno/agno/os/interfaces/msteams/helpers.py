import asyncio
import inspect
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
from collections import OrderedDict
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from functools import partial
from typing import Any, AsyncIterator, Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import urlparse

import httpx

try:
    import httpx2
    from microsoft_teams.api import Account, ApiClient
    from microsoft_teams.api.activities import MessageActivityInput, TypingActivityInput
    from microsoft_teams.api.models import MentionEntity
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

from agno.utils.log import log_error, log_warning
from agno.utils.media import get_image_type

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


_CONVERSATION_REF_KEY = "msteams_conversation_ref"


_SESSION_PAGE_SIZE = 50


def _lookup_options(db: Any, session_prefix: str) -> Dict[str, Any]:
    """`get_sessions` options for a lookup that reads session ids only, where the store takes them.

    MySQL, Mongo and SingleStore raise TypeError on `include_runs`; a store without `filter_expr` pages through all of
    the user's sessions instead of only the ones starting with `session_prefix` (case-insensitive).
    """
    parameters = inspect.signature(getattr(type(db), "get_sessions", db.get_sessions)).parameters
    options: Dict[str, Any] = {"include_runs": False} if "include_runs" in parameters else {}
    if "filter_expr" in parameters:
        options["filter_expr"] = {"op": "STARTSWITH", "key": "session_id", "value": session_prefix}
    return options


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
# Inline code, an escape, balanced emphasis at word boundaries (its marker kept out of the body), or a stray marker
_REASONING_EMPHASIS = re.compile(
    rf"{_INLINE_CODE.pattern}|\\."
    r"|(?<![\w\\*_])(?P<marker>\*\*|\*|__|_)(?![\s*_])(?P<body>(?:(?!(?P=marker)).)+?)(?<![\s\\*_])(?P=marker)(?![\w*_])"
    r"|(?P<stray>[_*])"
)


def _escape_reasoning(text: str) -> str:
    """Escape stray Markdown markers in a reasoning line, keeping inline code and the model's own emphasis."""

    def replace(match: "re.Match[str]") -> str:
        if match["stray"]:
            return "\\" + match["stray"]
        marker = match["marker"]
        if marker is None:
            return match[0]
        body = _escape_reasoning(match["body"])
        if marker == "__" and re.fullmatch(r"\w+", match["body"]):
            # A bare name between double underscores is a name such as __init__, not bold text
            return f"\\_\\_{body}\\_\\_"
        # Written with `*` so a kept marker never merges with the `_` the whole line is wrapped in
        return "*" * len(marker) + body + "*" * len(marker)

    return _REASONING_EMPHASIS.sub(replace, text)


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
            next_heading = _ATX_HEADING.fullmatch(following.removesuffix("\r")) if headings else None
            # A heading sent as bold text no longer starts its own block, so the line above it needs a hard break too
            breaks_before_next = bool(following.strip()) and (
                not _BLOCK_LINE.match(following) or (next_heading is not None and not next_heading[1].strip())
            )
            if heading and headings and not inside_code:
                prefix, title = heading.groups()
                title = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", title).strip()
                if title and not re.fullmatch(r"(?:\*\*.+\*\*|__.+__)", title):
                    title = f"**{title}**"
                formatted = prefix + title
                if title and not in_container and breaks_before_next:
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
                    formatted = f"_{_escape_reasoning(raw.strip())}_"
                # Teams collapses soft newlines in plain paragraphs.
                if not has_code and breaks_before_next and not raw.endswith(("  ", "\\")):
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
) -> None:
    """Post a markdown message, serialising a pydantic model if given one.

    Empty payloads are skipped: the Bot Connector rejects them. ``bot_identity``
    becomes the outbound ``from``, and omitting it is not a safe degradation --
    the Connector answers a proactive send with no ``from`` as
    ``400 MissingProperty: The 'Activity.From' field is required`` (measured
    against Web Chat). This is why the conversation reference persists it.
    """
    if message is not None and not isinstance(message, str):
        from pydantic import BaseModel

        message = message.model_dump_json(indent=2) if isinstance(message, BaseModel) else str(message)
    if not message or not message.strip():
        return

    message = _format_markdown(message, reasoning=italics)
    if not message.strip():
        return
    mentions: List[Tuple[int, int, dict]] = []
    if mention_ids and not italics:
        message, mentions = _render_mentions(message, mention_ids)

    sender = _account(bot_identity)
    pending = iter(mentions)
    mention = next(pending, None)
    end = 0
    for part in _split_message(message, protected=[(start, stop) for start, stop, _ in mentions]):
        end += len(part)
        entities = []
        while mention is not None and mention[1] <= end:
            if mention[2] not in entities:
                entities.append(mention[2])
            mention = next(pending, None)
        activity = MessageActivityInput(
            text=part,
            text_format="markdown",
            reply_to_id=reply_to_activity_id or None,
            from_=sender,
            entities=[MentionEntity.model_validate(entity) for entity in entities] or None,
        )
        await _post_activity(service_url, conversation_id, activity, config, retry=retry, proactive=proactive)
