"""Slack as a source of events for triggers: a message posted in a channel, or a reply in its thread."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from agno.triggers.source import EventField

# A new top-level message in a channel, and a reply in a thread.
MESSAGE = "message"
MESSAGE_REPLY = "message.reply"
EVENT_KINDS = (MESSAGE, MESSAGE_REPLY)

# Message subtypes that are still a person's message.
_MESSAGE_SUBTYPES = frozenset({None, "file_share", "thread_broadcast"})


@dataclass(frozen=True)
class SlackEvent:
    """One Slack message, reduced to what a trigger acts on. The full payload stays available."""

    event_id: str
    kind: str
    team_id: str
    channel: str
    user: str
    text: str
    ts: str
    # The thread the message belongs to: its own ts for a top-level message.
    thread_ts: str
    payload: Dict[str, Any]
    # Filled when a trigger filters on a channel's name.
    channel_name: Optional[str] = None

    @property
    def key(self) -> str:
        """What groups events into one conversation: the thread."""
        return f"{self.team_id}:{self.channel}:{self.thread_ts}"


def parse_message(body: Dict[str, Any]) -> Optional[SlackEvent]:
    """The message a trigger can act on, or None for anything else: edits, joins, bots and direct messages."""
    event = body.get("event") or {}
    if event.get("type") != "message" or event.get("subtype") not in _MESSAGE_SUBTYPES:
        return None
    # Another app's message, or this app's own reply: an agent that answers in the thread starts no run.
    if event.get("bot_id") or not event.get("user"):
        return None
    # A direct message is a conversation with the bot, not an event in a channel.
    if event.get("channel_type") in ("im", "mpim"):
        return None
    channel, ts = event.get("channel"), event.get("ts")
    if not channel or not ts:
        return None
    thread_ts = event.get("thread_ts") or ts
    return SlackEvent(
        event_id=str(body.get("event_id") or f"{channel}:{ts}"),
        kind=MESSAGE if thread_ts == ts else MESSAGE_REPLY,
        team_id=str(body.get("team_id") or event.get("team") or ""),
        channel=channel,
        user=event["user"],
        text=event.get("text") or "",
        ts=ts,
        thread_ts=thread_ts,
        payload=body,
    )


def channel_refusal(event: SlackEvent, channels: Optional[List[str]]) -> Optional[str]:
    """Why a message is not in one of a trigger's channels, or None when it is."""
    if not channels:
        return None
    # A channel written with "#" is a name; anything else is an id.
    names = {channel[1:].lower() for channel in channels if channel.startswith("#")}
    ids = {channel for channel in channels if not channel.startswith("#")}
    if event.channel in ids or (event.channel_name or "").lower() in names:
        return None
    return f"channel {event.channel_name or event.channel} is not one of {sorted(channels)}"


def describe(event: SlackEvent) -> List[EventField]:
    """The message as a run reads it, with what a reply in its thread needs."""
    fields = [EventField("channel", event.channel)]
    if event.channel_name:
        fields.append(EventField("channel name", event.channel_name))
    fields.append(EventField("thread_ts", event.thread_ts))
    fields.append(EventField("message_ts", event.ts))
    fields.append(EventField("user", event.user))
    fields.append(EventField("text", event.text, block=True))
    return fields
