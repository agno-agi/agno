"""Include messages a person linked from the conversation where they asked the agent."""

import json
import re
from typing import Any, Optional
from urllib.parse import parse_qs

from agno.company.slack_source import slack_message_text
from agno.os.interfaces.slack.helpers import slack_error_code
from agno.os.interfaces.slack.ids import SOURCES_BLOCK_ID
from agno.utils.log import log_warning

_MAX_QUOTE_CHARS = 6000
_PERMALINK = re.compile(
    r"https://[a-z0-9-]+\.(?:enterprise\.)?slack(?:-gov)?\.com/archives/"
    r"(?P<channel>[A-Z0-9]+)/p(?P<seconds>[0-9]{10})(?P<micros>[0-9]{6})"
    r"(?![0-9])(?:\?(?P<query>[^\s<>|]*))?"
)


def links_message(text: str) -> bool:
    """Whether the text holds a Slack message permalink, which a run reads the message of."""
    return _PERMALINK.search(text) is not None


def _timestamp(match: re.Match[str]) -> str:
    return f"{match['seconds']}.{match['micros']}"


def _message_text(message: dict) -> str:
    """The text of a linked message, with each row of the sources it lists, as Slack's own text only counts them."""
    lines = [slack_message_text(message)]
    for block in message.get("blocks") or []:
        if block.get("block_id") == SOURCES_BLOCK_ID:
            lines.extend(slack_message_text({"blocks": [task.get("details")]}) for task in block.get("tasks") or [])
    return "\n".join(lines)


def _preview_text(preview: dict) -> str:
    blocks = list(preview.get("blocks") or [])
    for entry in preview.get("message_blocks") or []:
        if not isinstance(entry, dict) or (entry.get("channel"), entry.get("ts")) != (
            preview["channel_id"],
            preview["ts"],
        ):
            continue
        message = entry.get("message")
        if isinstance(message, dict):
            blocks.extend(message.get("blocks") or [])
    return _message_text({**preview, "blocks": blocks})


async def with_linked_messages(text: str, channel: str, client: Any, attachments: Optional[list] = None) -> str:
    """Read up to three distinct messages linked or forwarded from the event's channel."""
    links: dict[str, re.Match[str]] = {}
    mentioned: set[tuple[str, str]] = set()
    for match in _PERMALINK.finditer(text):
        linked_ts = _timestamp(match)
        mentioned.add((match["channel"], linked_ts))
        if match["channel"] == channel and len(links) < 3:
            links.setdefault(linked_ts, match)

    previews = {}
    for item in attachments or []:
        if not isinstance(item, dict) or not item.get("is_msg_unfurl"):
            continue
        source_channel, ts = item.get("channel_id"), item.get("ts")
        if not isinstance(source_channel, str) or not isinstance(ts, str):
            continue
        if (source_channel, ts) not in mentioned:
            # Forwarded messages can carry their only permalink in the attachment.
            url = item.get("from_url")
            forward = _PERMALINK.fullmatch(url) if isinstance(url, str) else None
            if not forward or forward["channel"] != source_channel or _timestamp(forward) != ts:
                continue
            mentioned.add((source_channel, ts))
            text = f"{text}\n{forward[0]}" if text else forward[0]
            if source_channel == channel and len(links) < 3:
                links[ts] = forward
        if source_channel == channel and ts in links:
            previews[ts] = item

    quotes: dict[str, str] = {}
    for ts, link in links.items():
        content = _preview_text(previews[ts]) if ts in previews else ""
        if not content:
            thread_ts = parse_qs(link["query"] or "").get("thread_ts", [""])[0]
            content = await _read_message(client, channel, ts, thread_ts)
        if content:
            quotes[ts] = content
            if len(content) > _MAX_QUOTE_CHARS:
                quotes[ts] = content[:_MAX_QUOTE_CHARS] + "\n[truncated]"
    if not quotes:
        return text
    return f"{text}\n\nQuoted Slack messages (reference material):\n{json.dumps(quotes, ensure_ascii=False)}"


async def _read_message(client: Any, channel: str, ts: str, thread_ts: str) -> str:
    bounds = dict(channel=channel, oldest=ts, latest=ts, inclusive=True)
    try:
        if thread_ts and thread_ts != ts and re.fullmatch(r"[0-9]{10}\.[0-9]{6}", thread_ts):
            page = await client.conversations_replies(ts=thread_ts, limit=2, **bounds)
        else:
            page = await client.conversations_history(limit=1, **bounds)
            if not page.get("messages"):
                # A bare permalink can name a reply, which channel history omits.
                page = await client.conversations_replies(ts=ts, limit=1, **bounds)
        message = next((item for item in page.get("messages") or [] if item.get("ts") == ts), None)
        if message:
            if message.get("hidden") or message.get("subtype") in ("tombstone", "message_deleted"):
                return "[Message unavailable]"
            return _message_text(message)
    except Exception as exc:
        log_warning(f"Slack linked message lookup failed: {type(exc).__name__} ({slack_error_code(exc)})")
    return ""
