"""Read recent threads of a Slack channel as Source documents, one document per thread."""

import html
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from agno.knowledge.document import Document

DEFAULT_LOOKBACK_HOURS = 24
MAX_LOOKBACK_HOURS = 168
MAX_THREADS = 200
MAX_REPLIES = 200

_CHANNEL_NAME = re.compile(r"#[^\s#@,<>]{1,80}")
_THREAD_TS = re.compile(r"\d{10}\.\d{6}")
_PERMALINK = re.compile(r"https://[^/\s?#]+/archives/[A-Z0-9]+/p(\d{10})(\d{6})")
# Joins, renames, pins and other channel events are not messages a person wrote.
_READ_SUBTYPES = {None, "bot_message", "file_share", "thread_broadcast"}
_CHANNEL_TTL_SECONDS = 300


def validate_slack_source_fields(fields: Dict[str, Any]) -> None:
    """Check a Slack Source: a channel name, no credential, and how many hours back to read."""
    if "reference" in fields:
        reference = fields["reference"]
        if not isinstance(reference, str) or not _CHANNEL_NAME.fullmatch(reference):
            raise ValueError("A Slack Source reference is a channel name such as #bugs")
    if fields.get("credential_ref") is not None:
        raise ValueError("A Slack Source reads with the Slack interface on AgentOS; leave credential_ref out")
    config = fields.get("config")
    if config is not None:
        if not isinstance(config, dict) or set(config) - {"lookback_hours"}:
            raise ValueError("Slack Source config supports lookback_hours only")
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
        self.bot_user_id: Optional[str] = identity.get("user_id")
        self.bot_id: Optional[str] = identity.get("bot_id")
        self.channels: Dict[str, Tuple[str, float]] = {}
        self.names: Dict[str, str] = {}

    def channel_id(self, reference: str) -> str:
        """Find a channel by name among the channels the bot is a member of."""
        name = reference.lstrip("#").lower()
        cached = self.channels.get(name)
        if cached and cached[1] > time.time():
            return cached[0]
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
                if name in (channel.get("name"), channel.get("name_normalized")):
                    self.channels[name] = (channel["id"], time.time() + _CHANNEL_TTL_SECONDS)
                    return channel["id"]
            cursor = (page.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                break
        raise ValueError(f"The Slack bot is not in #{name}. Invite it to the channel, then read again")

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


def _workspace(interfaces: Optional[Sequence[Any]]) -> _Workspace:
    """The workspace of the Slack interface on AgentOS; the token stays in the interface."""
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


def check_slack_channel(reference: str, interfaces: Optional[Sequence[Any]]) -> None:
    """Refuse a channel the Slack bot cannot read: one it is not a member of."""
    _workspace(interfaces).channel_id(reference)


def slack_index(source: Dict[str, Any], interfaces: Optional[Sequence[Any]]) -> List[Dict[str, str]]:
    """List the channel's recent threads, newest first, without their text."""
    workspace = _workspace(interfaces)
    channel_id = workspace.channel_id(source["reference"])
    return [
        {"path": message["ts"], "link": workspace.link(channel_id, message["ts"])}
        for message in _recent_parents(workspace, channel_id, _lookback_hours(source))
    ]


def slack_documents(
    source: Dict[str, Any], interfaces: Optional[Sequence[Any]], paths: Optional[List[str]] = None
) -> List[Document]:
    """Read the selected threads, or every recent thread when none is selected."""
    workspace = _workspace(interfaces)
    channel = source["reference"]
    channel_id = workspace.channel_id(channel)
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


def slack_paths_for_links(links: List[str]) -> List[str]:
    """Turn thread permalinks back into the paths of the threads they open."""
    paths = []
    for link in links:
        match = _PERMALINK.fullmatch(link)
        if match is None:
            raise ValueError("Proposal evidence must link to threads in this Source's channel")
        paths.append(f"{match.group(1)}.{match.group(2)}")
    return paths
