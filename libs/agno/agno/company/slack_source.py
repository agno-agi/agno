"""Read recent threads of a Slack channel as Source documents, one document per thread."""

import html
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set

from agno.knowledge.document import Document

DEFAULT_LOOKBACK_HOURS = 24
MAX_LOOKBACK_HOURS = 168
MAX_THREADS = 200
MAX_REPLIES = 200

_CHANNEL_NAME = re.compile(r"#[^\s#@,<>]{1,80}")
_CHANNEL_ID = re.compile(r"[CG][A-Z0-9]{5,}")
_TEAM_ID = re.compile(r"[TE][A-Z0-9]{5,}")
_THREAD_TS = re.compile(r"\d{10}\.\d{6}")
_PERMALINK = re.compile(r"https://[^/\s?#]+/archives/([A-Z0-9]+)/p(\d{10})(\d{6})")
# Joins, renames, pins and other channel events are not messages a person wrote.
_READ_SUBTYPES = {None, "bot_message", "file_share", "thread_broadcast"}
_CHANNEL_TTL_SECONDS = 300


@dataclass
class SlackAccess:
    """What Slack Sources may read: the interfaces holding the token, the approved channels, the channels never read."""

    interfaces: Optional[Sequence[Any]] = None
    channels: Sequence[str] = ()
    excluded: Sequence[str] = ()


def slack_access(agent_os: Any, interfaces: Optional[Sequence[Any]] = None) -> SlackAccess:
    """What Slack Sources may read on this AgentOS."""
    company = getattr(agent_os, "company", None)
    manager = getattr(agent_os, "_manager", None)
    # The channel Super Agent's scheduled checks post to is never a Source.
    reporting = getattr(getattr(getattr(manager, "config", None), "proactive", None), "channel", None)
    channels = getattr(company, "slack_source_channels", None)
    return SlackAccess(
        interfaces=interfaces if interfaces is not None else getattr(agent_os, "interfaces", None),
        channels=channels if channels is not None else (),
        excluded=(reporting,) if reporting else (),
    )


def validate_slack_channels(channels: Any) -> List[str]:
    """Check the channels an operator approves as Sources: each a name such as #bugs, or a channel ID."""
    if channels is None:
        return []
    if isinstance(channels, str) or not isinstance(channels, (list, tuple)):
        raise TypeError("slack_source_channels must be a list of channel names or IDs")
    approved = []
    for channel in channels:
        if not isinstance(channel, str):
            raise TypeError("slack_source_channels must be a list of channel names or IDs")
        channel = channel.strip()
        # An empty entry, as from an environment variable that is not set, is no channel.
        if not channel:
            continue
        if not (_CHANNEL_NAME.fullmatch(channel) or _CHANNEL_ID.fullmatch(channel)):
            raise ValueError(
                f"slack_source_channels takes a channel name such as #bugs or a channel ID, got {channel!r}"
            )
        approved.append(channel)
    return approved


def validate_slack_source_fields(fields: Dict[str, Any]) -> None:
    """Check a Slack Source: a channel name, no credential, the hours to read back, and the channel it is bound to."""
    if "reference" in fields:
        reference = fields["reference"]
        if not isinstance(reference, str) or not _CHANNEL_NAME.fullmatch(reference):
            raise ValueError("A Slack Source reference is a channel name such as #bugs")
    if fields.get("credential_ref") is not None:
        raise ValueError("A Slack Source reads with the Slack interface on AgentOS; leave credential_ref out")
    config = fields.get("config")
    if config is not None:
        if not isinstance(config, dict) or set(config) - {"lookback_hours", "channel_id", "team_id"}:
            raise ValueError("Slack Source config supports lookback_hours only")
        for key, pattern in (("channel_id", _CHANNEL_ID), ("team_id", _TEAM_ID)):
            if key in config and not (isinstance(config[key], str) and pattern.fullmatch(config[key])):
                raise ValueError(f"Slack Source {key} must be a Slack ID")
        hours = config.get("lookback_hours", DEFAULT_LOOKBACK_HOURS)
        if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= MAX_LOOKBACK_HOURS:
            raise ValueError(f"lookback_hours must be a whole number from 1 to {MAX_LOOKBACK_HOURS}")


def _call(method: Any, **kwargs: Any) -> Any:
    """Call Slack and turn its refusals into a sentence a person can act on."""
    from slack_sdk.errors import SlackApiError

    try:
        return method(**kwargs)
    except SlackApiError as exc:
        error = exc.response.get("error") or "unknown_error"
        if error == "missing_scope":
            needed = exc.response.get("needed") or "a channel history or channel list"
            raise ValueError(
                f"The Slack app lacks the {needed} permission. Add it to the app, then reinstall the app to the workspace"
            ) from exc
        if error == "not_in_channel":
            raise ValueError("The Slack bot is not in this channel. Invite it to the channel, then read again") from exc
        if error == "thread_not_found":
            raise ValueError("Slack thread not found in this Source's channel") from exc
        raise ValueError(f"Slack read failed: {error}") from exc


class _Workspace:
    """One bot token's client, identity and lookups, kept between reads."""

    def __init__(self, client: Any):
        self.client = client
        identity = _call(client.auth_test)
        self.url: str = identity["url"].rstrip("/")
        self.team_id: Optional[str] = identity.get("team_id")
        self.bot_user_id: Optional[str] = identity.get("user_id")
        self.bot_id: Optional[str] = identity.get("bot_id")
        self.channels: Dict[str, str] = {}
        self.channels_expire = 0.0
        self.names: Dict[str, str] = {}

    def _member_channels(self, refresh: bool = False) -> Dict[str, str]:
        """The channels the bot is a member of, as name to ID."""
        if refresh or self.channels_expire <= time.time():
            channels: Dict[str, str] = {}
            cursor = None
            while True:
                page = _call(
                    self.client.users_conversations,
                    types="public_channel,private_channel",
                    exclude_archived=True,
                    limit=200,
                    cursor=cursor,
                )
                for channel in page.get("channels") or []:
                    for name in (channel.get("name"), channel.get("name_normalized")):
                        if name:
                            channels[name] = channel["id"]
                cursor = (page.get("response_metadata") or {}).get("next_cursor")
                if not cursor:
                    break
            self.channels, self.channels_expire = channels, time.time() + _CHANNEL_TTL_SECONDS
        return self.channels

    def channel_id(self, reference: str) -> str:
        """Find a channel by name among the channels the bot is a member of."""
        name = reference.lstrip("#").lower()
        # A bot invited a moment ago is found by listing again.
        channel_id = self._member_channels().get(name) or self._member_channels(refresh=True).get(name)
        if channel_id is None:
            raise ValueError(f"The Slack bot is not in #{name}. Invite it to the channel, then read again")
        return channel_id

    def channel_ids(self, channels: Sequence[str]) -> Set[str]:
        """The IDs of channels given by name or ID; a name the bot does not see is no channel."""
        names = [item for item in channels if not _CHANNEL_ID.fullmatch(item)]
        members = self._member_channels() if names else {}
        found = {members.get(name.lstrip("#").lower()) for name in names}
        return {channel_id for channel_id in found | (set(channels) - set(names)) if channel_id}

    def own(self, message: Dict[str, Any]) -> bool:
        """Whether this bot posted the message."""
        return bool(
            (self.bot_id and message.get("bot_id") == self.bot_id)
            or (self.bot_user_id and message.get("user") == self.bot_user_id)
        )

    def sender(self, message: Dict[str, Any]) -> str:
        """The display name of who posted a message, or their ID when Slack does not give a name."""
        from slack_sdk.errors import SlackApiError

        user = message.get("user")
        if not user:
            return message.get("username") or (message.get("bot_profile") or {}).get("name") or "app"
        if user not in self.names:
            try:
                profile = self.client.users_info(user=user).get("user") or {}
            except SlackApiError:
                profile = {}
            self.names[user] = (
                (profile.get("profile") or {}).get("display_name")
                or profile.get("real_name")
                or profile.get("name")
                or user
            )
        return self.names[user]

    def link(self, channel_id: str, ts: str) -> str:
        """The permalink of a top-level message, which opens its thread."""
        return f"{self.url}/archives/{channel_id}/p{ts.replace('.', '')}"


_workspaces: Dict[str, _Workspace] = {}


def _workspace(access: Optional[SlackAccess]) -> _Workspace:
    """The workspace of the Slack interface on AgentOS; the token stays in the interface."""
    interfaces = access.interfaces if access is not None else None
    interface = next((item for item in interfaces or [] if getattr(item, "type", None) == "slack"), None)
    if interface is None:
        raise ValueError("A Slack Source needs a Slack interface on AgentOS")
    token = getattr(interface, "token", None) or os.getenv("SLACK_TOKEN")
    if not token:
        raise ValueError("Slack interface token is not configured")
    if token not in _workspaces:
        from slack_sdk import WebClient
        from slack_sdk.http_retry.builtin_handlers import RateLimitErrorRetryHandler

        client = WebClient(token=token, ssl=getattr(interface, "ssl", None))
        client.retry_handlers.append(RateLimitErrorRetryHandler(max_retry_count=2))
        _workspaces[token] = _Workspace(client)
    return _workspaces[token]


def _channel(workspace: _Workspace, access: Optional[SlackAccess], reference: str, config: Dict[str, Any]) -> str:
    """The ID of the channel a Source reads, once an operator has approved that channel."""
    team_id = config.get("team_id")
    if team_id and workspace.team_id and team_id != workspace.team_id:
        raise ValueError(f"This Source reads {reference} in another Slack workspace than the Slack interface is in")
    # A Source bound to a channel ID keeps reading that channel when the channel is renamed.
    channel_id = config.get("channel_id") or workspace.channel_id(reference)
    if access is not None and channel_id in workspace.channel_ids(access.excluded):
        raise ValueError(f"{reference} is the channel Super Agent posts its own reports to, so it cannot be a Source")
    if access is None or channel_id not in workspace.channel_ids(access.channels):
        # Being in a channel is not consent to its text reaching the Company board.
        raise ValueError(
            f"{reference} is not approved as a Source. Whoever runs this AgentOS approves a channel "
            f"by adding it to slack_source_channels in CompanyConfig"
        )
    return channel_id


def _readable(workspace: _Workspace, message: Dict[str, Any]) -> bool:
    """Whether a message is one a person or another app wrote."""
    return message.get("subtype") in _READ_SUBTYPES and not workspace.own(message)


def _text(message: Dict[str, Any]) -> str:
    """A message's text, with the text of its attachments when it has none and the names of its files."""
    text = message.get("text") or ""
    if not text.strip():
        attachments = message.get("attachments") or []
        text = "\n".join(item.get("text") or item.get("fallback") or "" for item in attachments)
    files = [item.get("name") or item.get("title") or "file" for item in message.get("files") or []]
    return "\n".join([html.unescape(text).strip(), *(f"[file: {name}]" for name in files)]).strip()


def _recent_parents(workspace: _Workspace, channel_id: str, hours: int) -> List[Dict[str, Any]]:
    """Top-level messages posted within the window, newest first."""
    oldest = f"{time.time() - hours * 3600:.6f}"
    parents: List[Dict[str, Any]] = []
    cursor = None
    while len(parents) < MAX_THREADS:
        page = _call(
            workspace.client.conversations_history, channel=channel_id, oldest=oldest, limit=200, cursor=cursor
        )
        for message in page.get("messages") or []:
            # A reply also sent to the channel belongs to its thread.
            if _readable(workspace, message) and message.get("thread_ts") in (None, message.get("ts")):
                parents.append(message)
        cursor = (page.get("response_metadata") or {}).get("next_cursor")
        if not page.get("has_more") or not cursor:
            break
    return parents[:MAX_THREADS]


def _thread(
    workspace: _Workspace, channel: str, channel_id: str, ts: str, parent: Optional[Dict[str, Any]] = None
) -> Optional[Document]:
    """One thread as a document, or None when the bot started it or it has no text."""
    more = False
    if parent is not None and not parent.get("reply_count"):
        messages = [parent]
    else:
        page = _call(workspace.client.conversations_replies, channel=channel_id, ts=ts, limit=MAX_REPLIES)
        messages = page.get("messages") or []
        more = bool(page.get("has_more"))
    if not messages or messages[0].get("ts") != ts or not _readable(workspace, messages[0]):
        return None
    lines = []
    for message in messages:
        text = _text(message)
        if text and _readable(workspace, message):
            posted = datetime.fromtimestamp(float(message["ts"]), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            lines.append(f"[{posted}] {workspace.sender(message)}: {text}")
    if not lines:
        return None
    if more:
        lines.append("(Later replies are not shown.)")
    content = "\n".join([f"Slack thread in {channel}", *lines])
    return Document(name=ts, content=content, meta_data={"url": workspace.link(channel_id, ts)})


def _lookback_hours(source: Dict[str, Any]) -> int:
    return (source.get("config") or {}).get("lookback_hours", DEFAULT_LOOKBACK_HOURS)


def bind_slack_channel(
    reference: str, config: Optional[Dict[str, Any]], access: Optional[SlackAccess]
) -> Dict[str, Any]:
    """A new Source's config, bound to the workspace and channel its name stands for today."""
    workspace = _workspace(access)
    kept = {key: value for key, value in (config or {}).items() if key not in ("channel_id", "team_id")}
    channel_id = _channel(workspace, access, reference, {})
    return {**kept, "channel_id": channel_id, **({"team_id": workspace.team_id} if workspace.team_id else {})}


def slack_index(source: Dict[str, Any], access: Optional[SlackAccess]) -> List[Dict[str, str]]:
    """List the channel's recent threads, newest first, without their text."""
    workspace = _workspace(access)
    channel_id = _channel(workspace, access, source["reference"], source.get("config") or {})
    return [
        {"path": message["ts"], "link": workspace.link(channel_id, message["ts"])}
        for message in _recent_parents(workspace, channel_id, _lookback_hours(source))
    ]


def slack_index_note(source: Dict[str, Any], entries: List[Dict[str, str]]) -> Dict[str, str]:
    """What an empty index means: the channel was read and nobody posted, not that the read failed."""
    if entries:
        return {}
    hours = _lookback_hours(source)
    return {"note": f"{source['reference']} was read: no thread was started in the last {hours} hours."}


def slack_documents(
    source: Dict[str, Any], access: Optional[SlackAccess], paths: Optional[List[str]] = None
) -> List[Document]:
    """Read the selected threads, or every recent thread when none is selected."""
    workspace = _workspace(access)
    channel = source["reference"]
    channel_id = _channel(workspace, access, channel, source.get("config") or {})
    if paths is None:
        parents = _recent_parents(workspace, channel_id, _lookback_hours(source))
        threads = [_thread(workspace, channel, channel_id, parent["ts"], parent) for parent in parents]
        return [document for document in threads if document is not None]
    if not paths:
        raise ValueError("Source selection cannot be empty")
    documents = []
    for ts in paths:
        if not _THREAD_TS.fullmatch(ts):
            raise ValueError("Select a Slack thread by the path the Source index gives")
        document = _thread(workspace, channel, channel_id, ts)
        if document is None:
            raise ValueError("This Slack thread cannot be read as evidence: the bot started it or it has no text")
        documents.append(document)
    return documents


def _threads(links: List[str]) -> List[str]:
    """The channel ID and thread of each permalink, as CHANNEL/thread."""
    threads = []
    for link in links:
        match = _PERMALINK.fullmatch(link)
        if match is None:
            raise ValueError("Proposal evidence must link to threads in this Source's channel")
        threads.append(f"{match.group(1)}/{match.group(2)}.{match.group(3)}")
    return threads


def slack_paths_for_links(links: List[str]) -> List[str]:
    """Turn thread permalinks back into the paths of the threads they open."""
    return [thread.split("/")[1] for thread in _threads(links)]


def slack_proposal_key(links: List[str]) -> str:
    """The identity of a proposal across scans: the earliest thread it cites, not a key the model chose."""
    return "slack:" + min(_threads(links), key=lambda thread: thread.split("/")[1])
