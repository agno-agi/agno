import asyncio
import os
import random
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from json import JSONDecodeError, loads
from mimetypes import guess_type
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

import httpx

from agno.utils.log import log_error, log_info, log_warning
from agno.utils.media import get_image_type

_LOGIN_BASE = "https://login.microsoftonline.com"
_BOT_SCOPE = "https://api.botframework.com/.default"

_TOKEN_EXPIRY_SKEW_SECONDS = 60
_MISSING_BOT_TOKEN = "Bot Framework token response missing access_token"


def _format_exception(error: Exception, *, body: Optional[bytes] = None) -> str:
    kind = type(error).__name__
    if isinstance(error, (httpx.HTTPStatusError, httpx.RequestError)):
        try:
            request = error.request
        except RuntimeError:
            request = None
        details = f"{kind}: {request.method} host={request.url.host}" if request is not None else kind
        if isinstance(error, httpx.HTTPStatusError):
            code = None
            try:
                payload = error.response.json() if body is None else loads(body)
                body_error = payload.get("error") if isinstance(payload, dict) else None
                code = body_error.get("code") if isinstance(body_error, dict) else None
            except (ValueError, httpx.ResponseNotRead, RecursionError):
                pass
            safe_code = code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code) else "unknown"
            details += f" status={error.response.status_code}, code={safe_code}"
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
    if recipient.get("id"):
        for entity in entities:
            if not isinstance(entity, dict):
                continue
            mention = entity.get("text")
            if (
                entity.get("type") == "mention"
                and isinstance(entity.get("mentioned"), dict)
                and entity["mentioned"].get("id") == recipient["id"]
                and isinstance(mention, str)
                and _MENTION_TAG_RE.fullmatch(mention)
            ):
                # Start at the first whitespace character to avoid rescanning long runs of whitespace.
                text = re.sub(rf"(?:(?<!\s)\s+)?{re.escape(mention)}\s*", " ", text)
    return _MENTION_TAG_RE.sub(r"@\1", text).strip()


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
    if not text and isinstance(raw_text, str) and raw_text.strip():
        # Teams can attach an HTML copy of a bare channel mention.
        attachments = [att for att in attachments if not isinstance(att, dict) or att.get("contentType") != "text/html"]
    for att in attachments:
        if not isinstance(att, dict):
            continue
        content_type = att.get("contentType")
        content_type = content_type.lower() if isinstance(content_type, str) else ""
        # Teams sends inline images as image/* attachments; files come through
        # as 'application/vnd.microsoft.teams.file.download.info' or similar
        if content_type.startswith("image/"):
            image_atts.append(att)
        # Ask the same resolver the download will use. Gating on contentUrl alone
        # would drop an attachment carrying only content.downloadUrl before
        # anything could report it -- and that field is the one Teams prefers.
        elif _attachment_download_url(att):
            file_atts.append(att)

    if not (text or image_atts or file_atts):
        # Only stripping a bot mention can turn nonblank text into empty text.
        if attachments or not isinstance(raw_text, str) or not raw_text.strip():
            return None

    return ActivityContent(
        text=text, image_attachments=image_atts, file_attachments=file_atts, mention_ids=_mention_ids(activity)
    )


def _attachment_download_url(att: dict) -> Optional[str]:
    """Prefer ``content.downloadUrl``: ``contentUrl`` points at SharePoint, which
    wants user credentials and answers the bot token with a login page."""
    content = att.get("content")
    if isinstance(content, dict) and isinstance(content.get("downloadUrl"), str) and content["downloadUrl"]:
        return content["downloadUrl"]
    url = att.get("contentUrl")
    return url if isinstance(url, str) else None


class _AttachmentTooLarge(ValueError):
    pass


# Archives are not readable model inputs; do not lose the accompanying text.
_ARCHIVE_MIME_TYPES = {"application/zip", "application/x-zip-compressed", "application/x-zip"}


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
                    body = None
                    if not resp.is_stream_consumed and "json" in resp.headers.get("content-type", "").lower():
                        # Inspect small error bodies without buffering an untrusted download.
                        try:
                            async for sample in resp.aiter_raw(8193):
                                if len(sample) <= 8192:
                                    body = sample
                                break
                        except httpx.RequestError:
                            pass
                    log_warning(f"Attachment download failed: {_format_exception(e, body=body)}", exc_info=False)
                    return None, None
                length = resp.headers.get("content-length", "")
                if length.isdigit() and int(length) > max_file_size:
                    raise _AttachmentTooLarge
                content = bytearray()
                async for chunk in resp.aiter_bytes():
                    if len(content) + len(chunk) > max_file_size:
                        raise _AttachmentTooLarge
                    content.extend(chunk)
                mime = resp.headers.get("content-type", "").split(";")[0].strip().lower() or None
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
        url = _attachment_download_url(att)
        if not url:
            # Reported, not dropped: to the user an attachment with no url is the
            # same loss as one whose download failed, which is already reported.
            skipped.append("image")
            continue
        content_info = att.get("content")
        preauthorized = isinstance(content_info, dict) and bool(content_info.get("downloadUrl"))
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
        if not content:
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
        url = _attachment_download_url(att)
        if not url:
            skipped.append(name or "file")
            continue
        content_info = att.get("content")
        preauthorized = isinstance(content_info, dict) and bool(content_info.get("downloadUrl"))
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
        if not content:
            skipped.append(name or "file")
            continue
        # Resolve the type the way the model would, then decide. Forwarding an
        # unsupported file with mime_type=None does not hide it -- the model falls
        # back to guessing from the filename and the provider rejects the run,
        # costing the user their message text as well as the attachment.
        resolved_mime = guess_type(name or "")[0] if not mime or mime == "application/octet-stream" else mime
        # An image uploaded from the paperclip arrives here rather than above:
        # Teams marks it as a file attachment, and only a pasted image carries an
        # image/* contentType. File's allowlist holds no image types at all, so
        # measuring one against it would drop the photo as unreadable.
        if concrete_image_mime.fullmatch(resolved_mime or ""):
            images.append(Image(content=content, mime_type=resolved_mime))
            continue
        if resolved_mime in _ARCHIVE_MIME_TYPES or resolved_mime not in File.valid_mime_types():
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


def _reply_endpoint(service_url: str, conversation_id: str, activity_id: Optional[str] = None) -> str:
    base = service_url.rstrip("/")
    if activity_id:
        return f"{base}/v3/conversations/{conversation_id}/activities/{activity_id}"
    return f"{base}/v3/conversations/{conversation_id}/activities"


async def _send_with_retry(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], activity: dict, *, retry: bool
) -> httpx.Response:
    attempt = 0
    while True:
        response = await client.post(url, headers=headers, json=activity)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError:
            if not retry or attempt == 3 or response.status_code not in (429, 412):
                raise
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
                raise
            await asyncio.sleep(delay if delay is not None else 2**attempt + random.uniform(0, 0.25))
            attempt += 1
        else:
            return response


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
    try:
        if config.app_id:
            token = await _get_bot_token(config)
            headers["Authorization"] = f"Bearer {token}"
        async with httpx.AsyncClient(timeout=config.request_timeout) as client:
            resp = await _send_with_retry(
                client,
                _reply_endpoint(service_url, conversation_id, reply_to_activity_id),
                headers,
                activity,
                retry=retry,
            )
            try:
                return resp.json()
            except (ValueError, RecursionError):
                return None
    except Exception as e:
        log_error(f"Bot Connector activity post failed: {_format_exception(e)}", exc_info=False)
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
_FENCE_LINE = re.compile(r"^ {0,3}(?:> ?)*(`{3,}|~{3,})([^\r\n]*)(?:\r?\n|$)", re.MULTILINE)
_INLINE_CODE = re.compile(r"(?<![`\\])(`+)(?!`).*?(?<!`)\1(?!`)|^ {0,3}(?: {4}|\t)[^\n]*", re.DOTALL | re.MULTILINE)
_TABLE_SEPARATOR = re.compile(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?")
_BLOCK_LINE = re.compile(r" {0,3}(?:#{1,6}(?:\s|$)|[-+*]\s|[0-9]{1,9}[.)]\s|\t)| {4}")
_SETEXT_LINE = re.compile(r"[=-]+")


def _markdown_blocks(text: str) -> Iterator[Tuple[str, bool]]:
    """Yield prose and fenced blocks in order, keeping the original text."""
    start = 0
    fence = ""
    for match in _FENCE_LINE.finditer(text):
        marker, rest = match.groups()
        if not fence:
            if marker[0] == "`" and "`" in rest:
                continue
            yield text[start : match.start()], False
            start = match.start()
            fence = marker
        elif marker.startswith(fence) and not rest.strip():
            yield text[start : match.end()], True
            start = match.end()
            fence = ""
    yield text[start:], bool(fence)


def _with_hard_breaks(text: str, *, reasoning: bool) -> str:
    chunks = []
    for block, fenced in ((text, False),) if reasoning else _markdown_blocks(text):
        if fenced:
            chunks.append(block)
            continue
        lines = block.split("\n")
        table = False
        for index in range(len(lines) - 1):
            line, following = lines[index], lines[index + 1]
            raw = line.removesuffix("\r") if not reasoning else line
            if not reasoning:
                table = "|" in raw and (table or bool(_TABLE_SEPARATOR.fullmatch(following.strip())))
                if (
                    not raw.strip()
                    or (not following.strip() and index + 2 < len(lines))
                    or raw.endswith(("  ", "\\"))
                    or table
                    or _BLOCK_LINE.match(raw)
                    or _SETEXT_LINE.fullmatch(raw.strip())
                    or _SETEXT_LINE.fullmatch(following.strip())
                ):
                    continue
            lines[index] = raw + "  " + line[len(raw) :]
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
        spans = iter(_INLINE_CODE.finditer(block))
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

    if italics:
        lines = []
        for line in message.split("\n"):
            heading = re.match(r"#{1,6} +(\S.*)", line)
            if heading:
                lines.append(f"**{heading[1].rstrip()}**")
            else:
                lines.append(f"_{line}_" if line.strip() else "")
        message = "\n".join(lines)

    # Teams collapses soft newlines in markdown prose.
    message = _with_hard_breaks(message, reasoning=italics)
    mentions: List[Tuple[int, int, dict]] = []
    if mention_ids and not italics:
        message, mentions = _render_mentions(message, mention_ids)

    pending = iter(mentions)
    mention = next(pending, None)
    end = 0
    for part in _split_message(message, protected=[(start, stop) for start, stop, _ in mentions]):
        activity: dict = {
            "type": "message",
            "text": part,
            "textFormat": "markdown",
        }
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
