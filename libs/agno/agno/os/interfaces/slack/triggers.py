"""Slack as a source of events for triggers: channel messages, thread replies, mentions, reactions and joins."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from agno.triggers.source import EventField

# A new top-level message in a channel, and a reply in a thread. Slack sends both as "message":
# the reply is told apart by its thread, so "message.reply" is this interface's name, not Slack's.
MESSAGE = "message"
MESSAGE_REPLY = "message.reply"
# Slack's own event types.
APP_MENTION = "app_mention"
REACTION_ADDED = "reaction_added"
MEMBER_JOINED_CHANNEL = "member_joined_channel"
EVENT_KINDS = (MESSAGE, MESSAGE_REPLY, APP_MENTION, REACTION_ADDED, MEMBER_JOINED_CHANNEL)

# Message subtypes that are still a person's message.
_MESSAGE_SUBTYPES = frozenset({None, "file_share", "thread_broadcast"})


@dataclass(frozen=True)
class SlackEvent:
    """One Slack event, reduced to what a trigger acts on. The full payload stays available."""

    event_id: str
    kind: str
    team_id: str
    channel: str
    # Who posted, mentioned, reacted or joined.
    user: str
    # The message's text. For a reaction it is the text of the message reacted to, when it could be read.
    text: str
    # The message the event is about; empty for a join.
    ts: str
    # The thread that message belongs to: its own ts for a top-level message.
    thread_ts: str
    payload: Dict[str, Any]
    # Filled when a trigger filters on a channel's name.
    channel_name: Optional[str] = None
    # The emoji's name, without colons, for a reaction.
    reaction: Optional[str] = None
    # Who wrote the message reacted to.
    item_user: Optional[str] = None

    @property
    def key(self) -> Optional[str]:
        """What groups events into one conversation: the thread. A join belongs to none."""
        return f"{self.team_id}:{self.channel}:{self.thread_ts}" if self.thread_ts else None


def _message(body: Dict[str, Any], event: Dict[str, Any], mention: bool) -> Optional[SlackEvent]:
    if event.get("subtype") not in _MESSAGE_SUBTYPES:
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
    kind = APP_MENTION if mention else MESSAGE if thread_ts == ts else MESSAGE_REPLY
    return SlackEvent(
        event_id=str(body.get("event_id") or f"{kind}:{channel}:{ts}"),
        kind=kind,
        team_id=str(body.get("team_id") or event.get("team") or ""),
        channel=channel,
        user=event["user"],
        text=event.get("text") or "",
        ts=ts,
        thread_ts=thread_ts,
        payload=body,
    )


def _reaction(body: Dict[str, Any], event: Dict[str, Any]) -> Optional[SlackEvent]:
    item = event.get("item") or {}
    # A reaction to a file or a file comment has no message to act on.
    if item.get("type") != "message" or not item.get("channel") or not item.get("ts") or not event.get("user"):
        return None
    return SlackEvent(
        event_id=str(body.get("event_id") or f"reaction:{item['channel']}:{item['ts']}:{event.get('reaction')}"),
        kind=REACTION_ADDED,
        team_id=str(body.get("team_id") or ""),
        channel=item["channel"],
        user=event["user"],
        text="",
        ts=item["ts"],
        # Corrected to the message's thread once the message is read.
        thread_ts=item["ts"],
        payload=body,
        reaction=str(event.get("reaction") or ""),
        item_user=event.get("item_user"),
    )


def _join(body: Dict[str, Any], event: Dict[str, Any]) -> Optional[SlackEvent]:
    if not event.get("channel") or not event.get("user"):
        return None
    return SlackEvent(
        event_id=str(body.get("event_id") or f"join:{event['channel']}:{event['user']}"),
        kind=MEMBER_JOINED_CHANNEL,
        team_id=str(body.get("team_id") or event.get("team") or ""),
        channel=event["channel"],
        user=event["user"],
        text="",
        ts="",
        thread_ts="",
        payload=body,
    )


def parse_event(body: Dict[str, Any]) -> Optional[SlackEvent]:
    """The event a trigger can act on, or None for anything else: edits, bots, direct messages, other types."""
    event = body.get("event") or {}
    event_type = event.get("type")
    if event_type == "message":
        return _message(body, event, mention=False)
    if event_type == APP_MENTION:
        return _message(body, event, mention=True)
    if event_type == REACTION_ADDED:
        return _reaction(body, event)
    if event_type == MEMBER_JOINED_CHANNEL:
        return _join(body, event)
    return None


def refusal(event: SlackEvent, filters: Dict[str, Any]) -> Optional[str]:
    """Why an event does not pass a trigger's filter (its channels, reactions and users), or None when it does."""
    channels = filters.get("channels")
    if channels:
        # A channel written with "#" is a name; anything else is an id.
        names = {channel[1:].lower() for channel in channels if channel.startswith("#")}
        ids = {channel for channel in channels if not channel.startswith("#")}
        if event.channel not in ids and (event.channel_name or "").lower() not in names:
            return f"channel {event.channel_name or event.channel} is not one of {sorted(channels)}"
    reactions = filters.get("reactions")
    if reactions and event.kind == REACTION_ADDED and event.reaction not in reactions:
        return f"the reaction, {event.reaction}, is not one of {sorted(reactions)}"
    users = filters.get("users")
    if users and event.user not in users:
        return f"user {event.user} is not one of {sorted(users)}"
    return None


def describe(event: SlackEvent) -> List[EventField]:
    """The event as a run reads it, with what a reply in its thread needs."""
    fields = [EventField("channel", event.channel)]
    if event.channel_name:
        fields.append(EventField("channel name", event.channel_name))
    if event.kind == MEMBER_JOINED_CHANNEL:
        fields.append(EventField("user who joined", event.user))
        inviter = (event.payload.get("event") or {}).get("inviter")
        if inviter:
            fields.append(EventField("invited by", str(inviter)))
        return fields
    fields.append(EventField("thread_ts", event.thread_ts))
    fields.append(EventField("message_ts", event.ts))
    if event.kind == REACTION_ADDED:
        fields.append(EventField("reaction", event.reaction or ""))
        fields.append(EventField("reacted by", event.user))
        fields.append(EventField("message author", event.item_user or ""))
        fields.append(EventField("message", event.text, block=True))
        return fields
    fields.append(EventField("user", event.user))
    fields.append(EventField("text", event.text, block=True))
    return fields
