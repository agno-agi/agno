"""Read the threads started recently in a Slack channel as Source documents, one document per thread."""

import html
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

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
_PREVIEW_CHARS = 160
# Where Super Agent's scheduled checks post when their setting names no channel.
_REPORTING_CHANNEL_ENV = "AGENTOS_PROACTIVE_CHANNEL"


@dataclass
class SlackAccess:
    """How Slack Sources read: the interfaces holding the bot token, and the channels never read.

    A channel the bot is a member of can be a Source. reporter is the Slack interface Super Agent's
    reports are posted through. With it, the excluded channels are excluded in that interface's
    workspace; without it, in every workspace.
    """

    interfaces: Optional[Sequence[Any]] = None
    excluded: Sequence[str] = ()
    reporter: Any = None


def slack_access(agent_os: Any, interfaces: Optional[Sequence[Any]] = None) -> SlackAccess:
    """How Slack Sources read on this AgentOS, as it is configured right now."""
    manager = getattr(agent_os, "_manager", None)
    excluded: List[str] = []
    reporter = None
    # The channel Super Agent's scheduled checks post to is never a Source.
    reports = getattr(getattr(manager, "config", None), "proactive", None)
    if reports:
        resolved = getattr(agent_os, "_proactive_destination", None)
        named = getattr(reports, "channel", None) or (os.getenv(_REPORTING_CHANNEL_ENV) or "").strip()
        # The channel ID Slack resolved for the reports holds when the channel is renamed.
        excluded = [channel for channel in (named, getattr(resolved, "channel_id", None)) if channel]
        reporter = getattr(resolved, "interface", None)
    return SlackAccess(
        interfaces=interfaces if interfaces is not None else getattr(agent_os, "interfaces", None),
        excluded=excluded,
        reporter=reporter,
    )


def _current(access: Any) -> Optional[SlackAccess]:
    """The access itself, or what a long-lived holder's callable gives now."""
    return access() if callable(access) else access


def is_slack_channel(reference: str) -> bool:
    """Whether a reference is a channel name such as #bugs, or a channel ID."""
    return bool(_CHANNEL_NAME.fullmatch(reference) or _CHANNEL_ID.fullmatch(reference))


def validate_slack_source_fields(fields: Dict[str, Any]) -> None:
    """Check a Slack Source: a channel, no credential, the hours to read back, and the channel it is bound to."""
    if "reference" in fields:
        reference = fields["reference"]
        if not isinstance(reference, str) or not is_slack_channel(reference):
            raise ValueError("A Slack Source reference is a channel name such as #bugs, or a channel ID")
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


class _NotJoined(ValueError):
    """The bot is not a member of the channel a Source names."""

    def __init__(self, channel: str):
        super().__init__(f"The Slack bot is not in {channel}. Invite it to the channel, then read again")
        self.channel = channel


class NothingToRead(ValueError):
    """A thread holds nothing a person wrote: the bot started it, or it has no text."""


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
        """Find a channel by name or ID among the channels the bot is a member of."""
        if _CHANNEL_ID.fullmatch(reference):
            # A bot invited a moment ago is found by listing again.
            if reference in self._member_channels().values() or reference in self._member_channels(True).values():
                return reference
            raise _NotJoined("that channel")
        name = reference.lstrip("#").lower()
        channel_id = self._member_channels().get(name) or self._member_channels(refresh=True).get(name)
        if channel_id is None:
            raise _NotJoined(f"#{name}")
        return channel_id

    def channel_name(self, channel_id: str) -> str:
        """The #name of a channel the bot is a member of; the ID itself for any other."""
        names = [name for name, found in self._member_channels().items() if found == channel_id]
        return "#" + names[0] if names else channel_id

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


def _token(interface: Any) -> Optional[str]:
    return getattr(interface, "token", None) or os.getenv("SLACK_TOKEN")


def _bot(interface: Any) -> _Workspace:
    """The workspace one Slack interface's bot token reads in; the token stays in the interface."""
    token = _token(interface)
    if not token:
        raise ValueError("Slack interface token is not configured")
    if token not in _workspaces:
        from slack_sdk import WebClient
        from slack_sdk.http_retry.builtin_handlers import RateLimitErrorRetryHandler

        client = WebClient(token=token, ssl=getattr(interface, "ssl", None))
        client.retry_handlers.append(RateLimitErrorRetryHandler(max_retry_count=2))
        _workspaces[token] = _Workspace(client)
    return _workspaces[token]


def _workspace(access: Optional[SlackAccess], reference: str, team_id: Optional[str]) -> _Workspace:
    """The one workspace a Source reads in. With several Slack bots attached, the Source says which."""
    interfaces = access.interfaces if access is not None else None
    slack = [item for item in interfaces or [] if getattr(item, "type", None) == "slack"]
    if not slack:
        raise ValueError("A Slack Source needs a Slack interface on AgentOS")
    # Interfaces that share a bot token are one bot.
    bots = list({_token(interface): interface for interface in slack}.values())
    if len(bots) == 1:
        return _bot(bots[0])
    if not team_id:
        raise ValueError(
            f"Several Slack bots are attached to this AgentOS, so the workspace of {reference} is not known. "
            f"Declare the Source in code with its workspace: config={{'team_id': ...}}"
        )
    matching = [workspace for workspace in map(_bot, bots) if workspace.team_id == team_id]
    if len(matching) != 1:
        found = "none" if not matching else "more than one"
        raise ValueError(
            f"This Source reads {reference} in the Slack workspace {team_id}, and {found} of the Slack bots "
            f"attached to this AgentOS is in it. A Slack Source needs exactly one"
        )
    return matching[0]


def _never_read(workspace: _Workspace, access: SlackAccess) -> Set[str]:
    """The IDs of the channels Super Agent reports to in this workspace."""
    if not access.excluded:
        return set()
    if access.reporter is not None and _token(access.reporter) and _bot(access.reporter).team_id != workspace.team_id:
        return set()
    return workspace.channel_ids(access.excluded)


def _channel(workspace: _Workspace, access: Optional[SlackAccess], reference: str, config: Dict[str, Any]) -> str:
    """The ID of the channel a Source reads: one the bot is a member of, and not the one it reports to."""
    team_id = config.get("team_id")
    if team_id and workspace.team_id and team_id != workspace.team_id:
        raise ValueError(f"This Source reads {reference} in another Slack workspace than the Slack interface is in")
    # A Source bound to a channel ID keeps reading that channel when the channel is renamed.
    channel_id = config.get("channel_id") or workspace.channel_id(reference)
    if access is not None and channel_id in _never_read(workspace, access):
        # A channel given by its ID is named in the refusal.
        name = workspace.channel_name(channel_id) if _CHANNEL_ID.fullmatch(reference) else reference
        raise ValueError(f"{name} is the channel Super Agent posts its own reports to, so it cannot be a Source")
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
            if not _readable(workspace, message) or message.get("thread_ts") not in (None, message.get("ts")):
                continue
            # A post with no text and no replies has nothing to read.
            if _text(message) or message.get("reply_count"):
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
    first = messages[0] if messages else {}
    # Slack answers for a reply's timestamp too; only a thread's first message opens a document.
    if first.get("ts") != ts or first.get("thread_ts") not in (None, ts) or not _readable(workspace, first):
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
    reference: str,
    config: Optional[Dict[str, Any]],
    access: Optional[SlackAccess],
    conversation_team_id: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """A new Source's #name and config, bound to the workspace and channel its name or ID stands for today.

    conversation_team_id is the workspace of the Slack conversation that asked. It picks the bot when
    several are attached, and is not checked against a single bot's own workspace.
    """
    access = _current(access)
    team_id = (config or {}).get("team_id")
    workspace = _workspace(access, reference, team_id or conversation_team_id)
    # The binding is kept, so it is made from the names the channels have now.
    workspace._member_channels(refresh=True)
    try:
        # A workspace the request names must be the one the bot is in.
        channel_id = _channel(workspace, access, reference, {"team_id": team_id} if team_id else {})
    except _NotJoined as exc:
        raise ValueError(f"Invite me to {exc.channel}, then ask me again.") from None
    bound = {"channel_id": channel_id, **({"team_id": workspace.team_id} if workspace.team_id else {})}
    return workspace.channel_name(channel_id), {**unbound_slack_config(config), **bound}


def slack_source_for_channel(
    rows: List[Dict[str, Any]], reference: str, config: Dict[str, Any], access: Optional[SlackAccess]
) -> Optional[Dict[str, Any]]:
    """The Goal's Slack Source that already reads the channel a new one is bound to, when it reads the same window."""
    access = _current(access)
    for row in rows:
        stored = row.get("config") or {}
        if row.get("type") != "slack" or stored.get("team_id") not in (None, config.get("team_id")):
            continue
        channel_id = stored.get("channel_id")
        if channel_id is None:
            try:
                # A Source declared in code is found by its name.
                channel_id = _workspace(access, row["reference"], stored.get("team_id")).channel_id(row["reference"])
            except ValueError:
                continue
        if channel_id != config["channel_id"]:
            continue
        hours = _lookback_hours(row)
        if hours != _lookback_hours({"config": config}):
            raise ValueError(
                f"Source {row['id']} already reads {reference} on this Goal, with lookback_hours {hours}. "
                f"A Goal reads a channel through one Source"
            )
        return row
    return None


def unbound_slack_config(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A Slack Source's config as a declaration in code stores it: without the channel and workspace."""
    return {key: value for key, value in (config or {}).items() if key not in ("channel_id", "team_id")}


def slack_index(source: Dict[str, Any], access: Optional[SlackAccess]) -> List[Dict[str, Any]]:
    """List the threads started in the channel within the window, newest first, each with how it starts."""
    access = _current(access)
    config = source.get("config") or {}
    workspace = _workspace(access, source["reference"], config.get("team_id"))
    channel_id = _channel(workspace, access, source["reference"], config)
    return [
        {
            "path": message["ts"],
            "link": workspace.link(channel_id, message["ts"]),
            # Enough to tell a report from chatter without reading the thread.
            "preview": " ".join(_text(message).split())[:_PREVIEW_CHARS],
            "replies": int(message.get("reply_count") or 0),
        }
        for message in _recent_parents(workspace, channel_id, _lookback_hours(source))
    ]


def describe(source: Dict[str, Any]) -> str:
    """What a read of this Source covers, in words a person can be told."""
    return (
        f"Only threads started in {source['reference']} in the last {_lookback_hours(source)} hours, each with "
        f"the replies it has when it is read. A new reply to a thread started earlier is not seen."
    )


def slack_index_note(source: Dict[str, Any], entries: List[Dict[str, Any]]) -> Dict[str, str]:
    """What the index means: how to use the previews, or that an empty one was read and nobody posted."""
    if entries:
        return {
            "note": "Each preview is the start of a thread's first message. A thread that is plainly not a "
            "report needs no read. Read a thread before proposing work from it. Each read is one tool call."
        }
    hours = _lookback_hours(source)
    return {"note": f"{source['reference']} was read: no thread was started in the last {hours} hours."}


def slack_documents(
    source: Dict[str, Any], access: Optional[SlackAccess], paths: Optional[List[str]] = None
) -> List[Document]:
    """Read the selected threads, or every thread started within the window when none is selected."""
    access = _current(access)
    channel, config = source["reference"], source.get("config") or {}
    workspace = _workspace(access, channel, config.get("team_id"))
    channel_id = _channel(workspace, access, channel, config)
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
            raise NothingToRead("This Slack thread cannot be read as evidence: the bot started it or it has no text")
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
