"""Include messages a person linked from the conversation where they asked the agent."""

import json
import re
from typing import Any, Optional
from urllib.parse import parse_qs

from agno.company.slack_source import slack_message_text
from agno.os.interfaces.slack.helpers import slack_error_code
from agno.utils.log import log_warning

_PERMALINK = re.compile(
    r"https://[a-z0-9-]+\.slack\.com/archives/(?P<channel>[A-Z0-9]+)/p(?P<seconds>[0-9]{10})(?P<micros>[0-9]{6})"
    r"(?![0-9])(?:\?(?P<query>[^\s<>|]*))?"
)


async def with_linked_messages(text: str, channel: str, client: Any, attachments: Optional[list] = None) -> str:
    """Read exact timestamps in the event's channel. Bound both Slack calls and added input."""
    quotes: dict[str, str] = {}
    for match in _PERMALINK.finditer(text):
        if match["channel"] != channel:
            continue
        ts = f"{match['seconds']}.{match['micros']}"
        if ts in quotes:
            continue
        thread_ts = parse_qs(match["query"] or "").get("thread_ts", [""])[0]
        # Slack can deliver the referenced post as a message unfurl. It already contains the text the sender saw.
        preview = next(
            (
                item
                for item in attachments or []
                if isinstance(item, dict)
                and item.get("is_msg_unfurl")
                and item.get("channel_id") == channel
                and item.get("ts") == ts
            ),
            None,
        )
        content = slack_message_text(preview) if preview else ""
        if not content:
            content = await _read_message(client, channel, ts, thread_ts)
        quotes[ts] = content[:6000] if content else "[Message unavailable]"
        if len(quotes) == 3:
            break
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
        if message and not message.get("hidden") and message.get("subtype") != "tombstone":
            return slack_message_text(message)
    except Exception as exc:
        log_warning(f"Slack linked message lookup failed: {type(exc).__name__} ({slack_error_code(exc)})")
    return ""
