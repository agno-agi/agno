import asyncio
import json
import os
import random
import re
import time
from base64 import b64encode
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from json import JSONDecodeError
from mimetypes import guess_type
from pathlib import Path
from struct import unpack_from
from typing import Any, Awaitable, Callable, Dict, Iterator, List, Literal, Optional, Sequence, Set, Tuple, Union
from urllib.parse import quote, urlparse
from zlib import crc32

import httpx

from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.media import Image
from agno.utils.log import log_error, log_info, log_warning
from agno.utils.media import get_image_type

_LOGIN_BASE = "https://login.microsoftonline.com"
_BOT_SCOPE = "https://api.botframework.com/.default"

_TOKEN_EXPIRY_SKEW_SECONDS = 60
_MISSING_BOT_TOKEN = "Bot Framework token response missing access_token"


def _format_exception(error: Exception) -> str:
    kind = type(error).__name__
    if isinstance(error, (httpx.HTTPStatusError, httpx.RequestError)):
        try:
            request = error.request
        except RuntimeError:
            request = None
        details = f"{kind}: {request.method}" if request is not None and request.method in ("GET", "POST") else kind
        if isinstance(error, httpx.HTTPStatusError):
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


_MemberKey = Tuple[str, str, str]  # service URL, conversation ID, sender ID
_ValidatedMember = Tuple[str, str, dict]  # tenant ID, object ID, roster record


class _MemberCache:
    """Bounded roster cache; bind each hit to the current activity again."""

    TTL_SECONDS = 600
    MAX_ENTRIES = 4096

    def __init__(self) -> None:
        self._entries: OrderedDict[_MemberKey, Tuple[float, dict]] = OrderedDict()

    def get(self, key: _MemberKey) -> Optional[dict]:
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, member = entry
        if time.monotonic() >= expires_at:
            del self._entries[key]
            return None
        return member

    def set(self, key: _MemberKey, member: Optional[_ValidatedMember]) -> None:
        if member is None or member[2].get("id") != key[2]:
            return
        # An OID supplied by one activity is not roster data for later activities.
        self._entries[key] = (time.monotonic() + self.TTL_SECONDS, member[2])
        self._entries.move_to_end(key)
        if len(self._entries) > self.MAX_ENTRIES:
            self._entries.popitem(last=False)


@dataclass
class MSTeamsConfig:
    app_id: str
    app_password: str
    tenant_id: str
    request_timeout: int = 30

    _cached_token: Optional[str] = field(default=None, repr=False)
    _token_expires_at: float = field(default=0.0, repr=False)

    @staticmethod
    def _resolve_app_id(app_id: Optional[str]) -> str:
        return (app_id or os.getenv("MICROSOFT_APP_ID") or "").strip()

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

        aid = cls._resolve_app_id(app_id)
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


def _matches_mention(entity: object, bot_id: str) -> bool:
    return (
        isinstance(entity, dict)
        and entity.get("type") == "mention"
        and isinstance(entity.get("mentioned"), dict)
        and entity["mentioned"].get("id") == bot_id
    )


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
    from agno.media import File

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
_ADDRESS_KEY = "msteams_address"


def build_conversation_ref(
    service_url: str, conversation_id: str, bot_identity: Optional[dict], recipient: Optional[dict] = None
) -> dict:
    return {
        "service_url": service_url,
        "conversation_id": conversation_id,
        "bot_identity": bot_identity,
        "recipient": recipient,
    }


def _session_record(session_data: object, key: str) -> Optional[dict]:
    if isinstance(session_data, str):
        try:
            session_data = json.loads(session_data)
        except ValueError:
            return None
    record = session_data.get(key) if isinstance(session_data, dict) else None
    return record if isinstance(record, dict) else None


def extract_conversation_ref(session_data: object) -> Optional[dict]:
    ref = _session_record(session_data, _CONVERSATION_REF_KEY)
    if ref and all(isinstance(ref.get(key), str) and ref[key] for key in ("service_url", "conversation_id")):
        return ref
    return None


def build_address(service_url: str, bot_identity: dict, tenant_id: str, aad_object_id: str) -> dict:
    return dict(service_url=service_url, bot_identity=bot_identity, tenant_id=tenant_id, aad_object_id=aad_object_id)


def extract_address(session_data: object) -> Optional[dict]:
    address = _session_record(session_data, _ADDRESS_KEY)
    if address and all(isinstance(address.get(key), str) and address[key] for key in ("tenant_id", "aad_object_id")):
        return address
    return None


def _connector_host(url: object) -> Optional[str]:
    if not isinstance(url, str):
        return None
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return None
    if parsed.scheme == "https" and parsed.host and not (parsed.userinfo or parsed.query or parsed.fragment):
        return parsed.host
    return None


def is_trusted_destination(record: dict, config: Union[MSTeamsConfig, str]) -> bool:
    app_id = config.app_id if isinstance(config, MSTeamsConfig) else config
    bot = record.get("bot_identity")
    return bool(
        app_id
        and isinstance(bot, dict)
        and bot.get("id") == f"28:{app_id}"
        and _connector_host(record.get("service_url"))
    )


async def find_destinations(
    db: Union[BaseDb, AsyncBaseDb],
    session_type: SessionType,
    entity_id: str,
    principal: str,
    config: Union[MSTeamsConfig, str],
    *,
    recipient: Optional[dict] = None,
) -> Tuple[Optional[dict], Optional[dict], Optional[str]]:
    filters: Dict[str, Any] = dict(
        session_type=session_type,
        component_id=entity_id,
        user_id=principal,
        limit=50,
        deserialize=False,
        sort_by="created_at",
        sort_order="desc",
    )
    address = None
    source_id = None
    page = 1
    while True:
        if isinstance(db, AsyncBaseDb):
            result = await db.get_sessions(page=page, **filters)
        else:
            result = await asyncio.to_thread(db.get_sessions, page=page, **filters)
        rows, total = result if isinstance(result, tuple) else (result, len(result))
        for row in rows:
            if not isinstance(row, dict):
                continue
            data = row.get("session_data")
            ref = extract_conversation_ref(data)
            if ref and is_trusted_destination(ref, config) and (recipient is None or ref.get("recipient") == recipient):
                return ref, None, None
            if address is None:
                candidate = extract_address(data)
                if (
                    candidate
                    and is_trusted_destination(candidate, config)
                    and (recipient is None or all(candidate.get(key) == value for key, value in recipient.items()))
                ):
                    address, source_id = candidate, row.get("session_id")
        if not rows or page * 50 >= total:
            return None, address, source_id
        page += 1


async def save_conversation_ref(
    db: Union[BaseDb, AsyncBaseDb], session_type: SessionType, session_id: str, principal: str, ref: dict
) -> None:
    try:
        if isinstance(db, AsyncBaseDb):
            session = await db.get_session(session_id, session_type=session_type, user_id=principal)
        else:
            session = await asyncio.to_thread(db.get_session, session_id, session_type=session_type, user_id=principal)
        if session is None or isinstance(session, dict):
            return
        session.session_data = merge_conversation_ref(session.session_data, ref)
        if isinstance(db, AsyncBaseDb):
            await db.upsert_session(session)
        else:
            await asyncio.to_thread(db.upsert_session, session)
    except Exception as e:
        log_warning(f"Teams could not save personal chat reference: {_format_exception(e)}")


def merge_conversation_ref(session_data: Optional[dict], ref: dict) -> dict:
    """Merge the ref into a copy, preserving every other key already stored."""
    merged = dict(session_data) if session_data else {}
    merged[_CONVERSATION_REF_KEY] = ref
    return merged


def _reply_endpoint(service_url: str, conversation_id: str, activity_id: Optional[str] = None) -> str:
    base = service_url.rstrip("/")
    if activity_id:
        return f"{base}/v3/conversations/{conversation_id}/activities/{activity_id}"
    return f"{base}/v3/conversations/{conversation_id}/activities"


async def _send_with_retry(
    client: httpx.AsyncClient, method: Literal["GET", "POST"], url: str, *, retry: bool = True, **kw: Any
) -> httpx.Response:
    """Retry 429 and 412 only: both reject the request, so a retry cannot post it twice."""
    methods: Dict[str, Callable[..., Awaitable[httpx.Response]]] = {"GET": client.get, "POST": client.post}
    send = methods[method]
    attempt = 0
    while True:
        response = await send(url, **kw)
        if not retry or attempt == 3 or response.status_code not in (429, 412):
            return response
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
        if delay is not None and delay > 30:
            return response
        await asyncio.sleep(delay if delay is not None else 2**attempt + random.uniform(0, 0.25))
        attempt += 1


def _roster_identity(member: dict, from_id: str) -> Optional[Tuple[str, Optional[str]]]:
    tenant_id = member.get("tenantId")
    if not from_id or member.get("id") != from_id or not isinstance(tenant_id, str) or not tenant_id.strip():
        return None

    aad_oid = member.get("aadObjectId")
    object_id = member.get("objectId")
    if any(value is not None and (not isinstance(value, str) or not value.strip()) for value in (aad_oid, object_id)):
        return None
    if aad_oid and object_id and aad_oid != object_id:
        return None
    return tenant_id, aad_oid or object_id


def validate_member(member: object, from_id: str, activity_oid: object) -> Optional[_ValidatedMember]:
    """Bind a roster account to the activity sender and resolve its tenant and OID."""
    if not isinstance(member, dict):
        return None
    identity = _roster_identity(member, from_id)
    if identity is None:
        return None
    tenant_id, roster_oid = identity
    if activity_oid is not None:
        if not isinstance(activity_oid, str) or not activity_oid.strip():
            return None
        if roster_oid is not None and activity_oid != roster_oid:
            return None
        return tenant_id, activity_oid, member
    return (tenant_id, roster_oid, member) if roster_oid is not None else None


async def get_member_async(
    service_url: str, conversation_id: str, member_id: str, config: MSTeamsConfig
) -> Optional[dict]:
    """Look up a roster account at the verified Connector URL before binding it to an activity."""
    if not service_url.lower().startswith("https://") or any(
        part in ("", ".", "..") for part in (conversation_id, member_id)
    ):
        return None
    try:
        token = await _get_bot_token(config)
    except Exception as e:
        log_warning(f"Teams member token failed: {_format_exception(e)}", exc_info=False)
        return None

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        conversation = quote(conversation_id, safe="")
        sender = quote(member_id, safe="")
        url = f"{service_url.rstrip('/')}/v3/conversations/{conversation}/members/{sender}"
        async with httpx.AsyncClient(timeout=config.request_timeout) as client:
            response = await _send_with_retry(client, "GET", url, headers=headers)
            response.raise_for_status()
        member = response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:
        log_warning(f"Teams member lookup failed: {_format_exception(e)}", exc_info=False)
        return None

    if isinstance(member, dict) and _roster_identity(member, member_id) is not None:
        return member
    log_warning("Teams member lookup returned an invalid account")
    return None


async def create_conversation_async(address: dict, config: MSTeamsConfig) -> Optional[Tuple[str, str]]:
    if not is_trusted_destination(address, config):
        return None
    service_url = address["service_url"]
    payload = {
        "isGroup": False,
        "bot": address["bot_identity"],
        "members": [{"id": address["aad_object_id"]}],
        "channelData": {"tenant": {"id": address["tenant_id"]}},
    }
    token = await _get_bot_token(config)
    async with httpx.AsyncClient(timeout=config.request_timeout) as client:
        response = await _send_with_retry(
            client,
            "POST",
            f"{service_url.rstrip('/')}/v3/conversations",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
        )
        if response.status_code == 403:
            return None
        response.raise_for_status()
    try:
        data = response.json()
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not data["id"]:
        return None
    returned = data.get("serviceUrl")
    if isinstance(returned, str) and _connector_host(returned) == _connector_host(service_url):
        service_url = returned
    return data["id"], service_url


class _ActivityPostRejected(httpx.HTTPStatusError):
    """The Connector rejected delivery to the conversation with a 403 or 404."""


async def _post_activity(
    service_url: str,
    conversation_id: str,
    activity: dict,
    config: MSTeamsConfig,
    reply_to_activity_id: Optional[str] = None,
    *,
    retry: bool = True,
) -> Optional[dict]:
    headers = {"Content-Type": "application/json"}
    resp = None
    try:
        if config.app_id:
            token = await _get_bot_token(config)
            headers["Authorization"] = f"Bearer {token}"
        async with httpx.AsyncClient(timeout=config.request_timeout) as client:
            resp = await _send_with_retry(
                client,
                "POST",
                _reply_endpoint(service_url, conversation_id, reply_to_activity_id),
                retry=retry,
                headers=headers,
                json=activity,
            )
            resp.raise_for_status()
            try:
                return resp.json()
            except (ValueError, RecursionError):
                return None
    except Exception as e:
        log_error(f"Bot Connector activity post failed: {_format_exception(e)}", exc_info=False)
        # Only the activity POST's own 403/404 means the conversation refused delivery; a token failure does not.
        if isinstance(e, httpx.HTTPStatusError) and e.response is resp and e.response.status_code in (403, 404):
            raise _ActivityPostRejected(str(e), request=e.request, response=e.response) from e
        raise


async def typing_indicator_async(
    service_url: str,
    conversation_id: str,
    config: MSTeamsConfig,
    reply_to_activity_id: Optional[str] = None,
    bot_identity: Optional[dict] = None,
) -> None:
    activity: dict = {"type": "typing"}
    if reply_to_activity_id:
        activity["replyToId"] = reply_to_activity_id
    if bot_identity:
        activity["from"] = bot_identity
    try:
        await _post_activity(service_url, conversation_id, activity, config, reply_to_activity_id, retry=False)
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
            inside_code = span is not None and span.start() < offset
            has_code = span is not None and span.start() < offset + len(raw)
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
                or has_code
                or _BLOCK_LINE.match(raw)
                or _SETEXT_LINE.fullmatch(raw.strip())
                or _SETEXT_LINE.fullmatch(following.strip())
            ):
                continue
            else:
                formatted = raw
                if reasoning:
                    formatted = "_" + re.sub(r"(?<!\\)_", r"\\_", raw.strip()) + "_"
                # Teams collapses soft newlines in plain paragraphs.
                if following.strip() and not _BLOCK_LINE.match(following) and not raw.endswith(("  ", "\\")):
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


def _inline_image_type(data: bytes) -> Optional[str]:
    if len(data) > _MAX_IMAGE_BYTES:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n") and _valid_png(data):
        return "image/png"
    if data.startswith(b"\xff\xd8") and _valid_jpeg(data):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")) and _valid_gif(data):
        return "image/gif"
    return None


def _read_image_file(filepath: Union[str, Path]) -> bytes:
    with Path(filepath).open("rb") as stream:
        return stream.read(_MAX_IMAGE_BYTES + 1)


def _link_size(url: str) -> int:
    return 0 if url.startswith("data:") else len(url.encode("utf-16-le", errors="surrogatepass"))


async def images_to_attachments(
    images: Optional[Sequence[Image]], exclude_ids: Set[str], *, allow_filepath: bool
) -> Tuple[List[dict], int]:
    """Return Teams attachments and the number of produced images we cannot send."""
    attachments: List[dict] = []
    skipped = 0
    for image in images or ():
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
            attachments.append({"name": "image", "contentType": content_type, "contentUrl": image.url})
            continue

        data = image.content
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
            {"name": "image", "contentType": inline_type, "contentUrl": f"data:{inline_type};base64,{encoded}"}
        )
    return attachments, skipped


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


def _message_text(message: Any) -> str:
    if message is None or isinstance(message, str):
        return message or ""
    from pydantic import BaseModel

    return message.model_dump_json(indent=2) if isinstance(message, BaseModel) else str(message)


def _with_image_skip_note(message: Any) -> str:
    text = _message_text(message)
    return f"{text}\n\n{_IMAGE_SKIP_NOTE}" if text else _IMAGE_SKIP_NOTE


def plan_activities(text_parts: List[str], attachments: List[dict]) -> List[Tuple[str, List[dict]]]:
    """Keep attachments in order, starting at the final text part if they fit."""
    sized = [(attachment, _link_size(attachment["contentUrl"])) for attachment in attachments]
    if any(size > _MESSAGE_LIMIT_BYTES for _, size in sized):
        last_text = text_parts[-1] if text_parts else ""
        text_parts = text_parts[:-1] + _split_message(_with_image_skip_note(last_text))

    activities: List[Tuple[str, List[dict]]] = [(part, []) for part in text_parts[:-1]]
    text = text_parts[-1] if text_parts else ""
    text_bytes = len(text.encode("utf-16-le", errors="surrogatepass"))
    batch: List[dict] = []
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
    attachments: Optional[List[dict]] = None,
    retry: bool = True,
    mention_ids: Optional[Dict[str, str]] = None,
) -> None:
    """Post markdown and/or attachments, serialising a pydantic model if given one.

    Empty payloads are skipped: the Bot Connector rejects them. ``bot_identity``
    becomes the outbound ``from``, and omitting it is not a safe degradation --
    the Connector answers a proactive send with no ``from`` as
    ``400 MissingProperty: The 'Activity.From' field is required`` (measured
    against Web Chat). This is why the conversation reference persists it.
    """
    text = _message_text(message)
    if not text.strip():
        text = ""

    text = _format_markdown(text, reasoning=italics) if text else text
    mentions: List[Tuple[int, int, dict]] = []
    if mention_ids and not italics:
        text, mentions = _render_mentions(text, mention_ids)

    parts = _split_message(text, protected=[(start, stop) for start, stop, _ in mentions])
    pending = iter(mentions)
    mention = next(pending, None)
    end = 0
    for part, batch in plan_activities(parts, attachments or []):
        activity: dict = {"type": "message"}
        if part:
            activity.update(text=part, textFormat="markdown")
        if batch:
            activity["attachments"] = batch
        end += len(part)
        entities = []
        while mention is not None and mention[1] <= end:
            if mention[2] not in entities:
                entities.append(mention[2])
            mention = next(pending, None)
        if entities:
            activity["entities"] = entities
        if reply_to_activity_id:
            activity["replyToId"] = reply_to_activity_id
        if bot_identity:
            activity["from"] = bot_identity
        await _post_activity(service_url, conversation_id, activity, config, reply_to_activity_id, retry=retry)
