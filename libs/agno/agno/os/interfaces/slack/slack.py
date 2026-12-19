import re
from dataclasses import asdict, fields, replace
from ssl import SSLContext
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Union

from fastapi.routing import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.agent.protocol import AgentProtocol
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.slack.context import SlackContext, build_context
from agno.os.interfaces.slack.executor import aclose_runs
from agno.os.interfaces.slack.router import attach_routes
from agno.os.interfaces.slack.triggers import (
    APP_MENTION,
    EVENT_KINDS,
    MESSAGE,
    MESSAGE_REPLY,
    REACTION_ADDED,
    SlackEvent,
    describe,
    parse_event,
    refusal,
)
from agno.team import RemoteTeam, Team
from agno.triggers.source import Delivery, EventField
from agno.triggers.trigger import Events, continue_kinds
from agno.utils.log import log_error
from agno.workflow import RemoteWorkflow, Workflow

if TYPE_CHECKING:
    from agno.os.interfaces.slack.background import BackgroundDelivery
    from agno.os.interfaces.slack.company import TaskDelivery
    from agno.os.interfaces.slack.delivery import ReplyDelivery

# SlackContext fields that hold the interface's state rather than a Slack(...) setting
_RUNTIME_FIELDS = {
    "runs",
    "company",
    "lookup_cache",
    "bot_names",
    "dedupe",
    "failing",
    "bot_id",
    "bot_user_id",
    "bolt_app",
    "app",
}


class Slack(BaseInterface):
    """Serve an agent, team or workflow in Slack, and hand channel messages to triggers.

    With no agent, team or workflow, Slack only is a source for triggers:
    ``slack.on("message", channels=["#bugs"])`` names the events a trigger listens for.
    """

    type = "slack"

    # Deliveries go to triggers too, beside the agent the interface serves, if any.
    accepts_triggers = True

    # Verifies the Slack request signature (X-Slack-Signature) in its router, so it is
    # excluded from the central auth layer.
    authenticates_own_requests = True

    router: APIRouter

    def __init__(
        self,
        agent: Optional[Union[Agent, RemoteAgent, AgentProtocol]] = None,
        team: Optional[Union[Team, RemoteTeam]] = None,
        workflow: Optional[Union[Workflow, RemoteWorkflow]] = None,
        prefix: str = "/slack",
        tags: Optional[List[str]] = None,
        reply_to_mentions_only: bool = True,
        token: Optional[str] = None,
        signing_secret: Optional[str] = None,
        streaming: bool = True,
        loading_messages: Optional[List[str]] = None,
        task_display_mode: str = "plan",
        loading_text: str = "Thinking...",
        suggested_prompts: Optional[List[Dict[str, str]]] = None,
        ssl: Optional[SSLContext] = None,
        buffer_size: int = 100,
        max_file_size: int = 1_073_741_824,  # 1GB
        resolve_user_identity: bool = False,
        respond_to_other_apps: bool = False,
        markdown: bool = True,
        unfurl_links: bool = True,
        unfurl_media: bool = True,
        approvers: Optional[List[str]] = None,
        users: Optional[Dict[str, str]] = None,
        default_role: Optional[str] = None,
        authorize_senders: bool = False,
        reply_to_thread_after_mention: bool = False,
        generated_views: bool = True,
    ):
        """
        Initialize the Slack interface.

        Args:
            agent: The agent to expose via Slack (may also be a Claude Code or Codex agent)
            team: The team to expose via Slack
            workflow: The workflow to expose via Slack
            prefix: Custom prefix for the router (e.g., "/slack/v1", defaults to "/slack")
            tags: Custom tags for the router (e.g., ["Slack", "Chat"], defaults to ["Slack"])
            reply_to_mentions_only: In channels, answer only messages that mention the bot; DMs are always answered
            reply_to_thread_after_mention: In channels, follow threads the bot was mentioned or posted in.
                Local agents and teams can call skip_reply in the same run to ignore side conversations.
                Direct mentions and DMs always go straight to the agent.
            token: The Slack bot token (defaults to SLACK_TOKEN)
            signing_secret: The Slack signing secret (defaults to SLACK_SIGNING_SECRET)
            streaming: Stream the reply as it is generated
            loading_messages: Rotating status texts shown while the run works
            task_display_mode: How tool calls show in a streamed reply, "plan" or "timeline"
            loading_text: Status text shown while the run starts, in the assistant view
            suggested_prompts: Prompts for new threads and the Messages tab (defaults to one "Get started" prompt)
            ssl: SSL context for Slack API calls and file downloads
            buffer_size: Characters buffered before a streamed update is flushed
            max_file_size: Largest attached file downloaded, in bytes
            resolve_user_identity: Use the sender's confirmed Slack email as the run's user_id
            respond_to_other_apps: Answer messages posted by other bots
            markdown: Format replies as Slack mrkdwn
            generated_views: Allow marked replies with native charts, metrics, tables and confirmed choices
            unfurl_links: Let Slack expand link previews in replies
            unfurl_media: Let Slack expand media previews in replies
            approvers: Slack member IDs (e.g., "U0123ABC") who may decide on or stop anyone's run; the owner always can
            users: Slack member ID to AgentOS principal; unmapped users are refused unless default_role covers them
            default_role: Managed role a user not in users gets, under authorization; the user still acts as themselves
            authorize_senders: Run each message as its sender's own user in the user directory. The user is
                created on their first message, as on a first sign-in, and their role and disabled switch are
                read on every message. With resolve_user_identity the user is the sender's confirmed email,
                so one person is one user in Slack and on the web. A sender whose role does not cover the
                agent, team or workflow gets a private reply. Under it, default_role is the role of a
                sender who holds none.
        """
        self.agent = agent
        self.team = team
        self.workflow = workflow
        self.prefix = prefix
        self.tags = tags or ["Slack"]
        self.reply_to_mentions_only = reply_to_mentions_only
        self.reply_to_thread_after_mention = reply_to_thread_after_mention
        self.token = token
        self.signing_secret = signing_secret
        self.streaming = streaming
        self.generated_views = generated_views
        self.loading_messages = loading_messages
        self.task_display_mode = task_display_mode
        self.loading_text = loading_text
        self.suggested_prompts = suggested_prompts
        self.ssl = ssl
        self.buffer_size = buffer_size
        self.max_file_size = max_file_size
        self.resolve_user_identity = resolve_user_identity
        self.respond_to_other_apps = respond_to_other_apps
        self.markdown = markdown
        self.unfurl_links = unfurl_links
        self.unfurl_media = unfurl_media
        self.approvers = approvers
        self.users = users
        self.default_role = default_role
        self.authorize_senders = authorize_senders

        # Set by AgentOS: the triggers that listen to this interface, and the event kinds they name.
        self.triggers: Optional[Any] = None
        self.events: set = set()
        # Whether a trigger filters on a channel's name, which takes a lookup for each new channel.
        self._names_channels = False
        self._channel_names: Dict[str, str] = {}

        self.ctx: SlackContext = self._build_context()
        self._background_delivery: Optional["BackgroundDelivery"] = None
        self._task_delivery: Optional["TaskDelivery"] = None
        self._reply_delivery: Optional["ReplyDelivery"] = None

    @property
    def company(self) -> Any:
        return self.ctx.company

    @company.setter
    def company(self, company: Any) -> None:
        self.ctx.company = company

    def _build_context(self) -> SlackContext:
        return build_context(
            agent=self.agent,
            team=self.team,
            workflow=self.workflow,
            token=self.token,
            signing_secret=self.signing_secret,
            reply_to_mentions_only=self.reply_to_mentions_only,
            reply_to_thread_after_mention=self.reply_to_thread_after_mention,
            streaming=self.streaming,
            generated_views=self.generated_views,
            loading_messages=self.loading_messages,
            task_display_mode=self.task_display_mode,
            loading_text=self.loading_text,
            suggested_prompts=self.suggested_prompts,
            ssl=self.ssl,
            buffer_size=self.buffer_size,
            max_file_size=self.max_file_size,
            resolve_user_identity=self.resolve_user_identity,
            respond_to_other_apps=self.respond_to_other_apps,
            markdown=self.markdown,
            unfurl_links=self.unfurl_links,
            unfurl_media=self.unfurl_media,
            approvers=self.approvers,
            users=self.users,
            default_role=self.default_role,
            authorize_senders=self.authorize_senders,
            source_only=not (self.agent or self.team or self.workflow),
        )

    @property
    def id(self) -> str:
        """The source id triggers point at: "slack", or "slack/<prefix>" for one mounted elsewhere."""
        name = self.prefix.strip("/")
        return "slack" if name == "slack" else f"slack/{name}"

    def on(
        self,
        *events: str,
        continue_on: Optional[Union[str, Sequence[str]]] = None,
        channels: Optional[Union[str, Sequence[str]]] = None,
        reactions: Optional[Union[str, Sequence[str]]] = None,
        users: Optional[Union[str, Sequence[str]]] = None,
    ) -> Events:
        """The events a trigger listens for, e.g. ``Trigger(on=slack.on("message", channels=["#bugs"]), ...)``.

        Args:
            events: Any of the following. All are Slack's own event types except "message.reply", which
                Slack sends as a "message" inside a thread.
                - "message": a person posts a new top-level message in a channel the bot is in.
                - "message.reply": a person replies in a thread.
                - "app_mention": a person mentions the bot. When this interface also serves an agent,
                  team or workflow, that one answers mentions and they are not events.
                - "reaction_added": a person adds an emoji reaction to a message. The run is given the
                  message reacted to.
                - "member_joined_channel": a person joins a channel the bot is in.
                Messages from apps, edits and direct messages are never events.
            continue_on: Events that only continue a conversation the trigger already started, e.g.
                "message.reply". A reply in a thread the trigger handled is a new turn in the same
                session, and a reply in any other thread starts nothing.
                The filters below apply to them too.
            channels: Only events in these channels, by id ("C0123ABC") or by name with its "#" ("#bugs").
            reactions: Only these emoji for "reaction_added", by name, e.g. "rotating_light".
            users: Only events from these people, by member id ("U0123ABC"): who posted, mentioned, reacted
                or joined. Left out, anyone in the channel starts a run, including guests and people from
                another organization in a shared channel.
        """
        if not events:
            raise ValueError('on() takes event kinds, e.g. slack.on("message")')
        continued = continue_kinds(continue_on)
        self.check_kinds((*events, *continued))
        if isinstance(channels, str):
            channels = [channels]
        if isinstance(reactions, str):
            reactions = [reactions]
        if isinstance(users, str):
            users = [users]
        for name, values in (("channels", channels), ("reactions", reactions), ("users", users)):
            if values and not all(isinstance(value, str) and value.strip() for value in values):
                raise ValueError(f"{name}= has an empty value, which matches nothing; leave {name} out to take all")
        if users and not all(re.fullmatch(r"[UW][A-Z0-9]+", user) for user in users):
            raise ValueError('users= takes Slack member ids, e.g. "U0123ABC", not names or emails')
        if reactions and REACTION_ADDED not in (*events, *continued):
            raise ValueError('reactions= filters the "reaction_added" event; add it to on()')
        filters: Dict[str, Any] = {}
        if channels:
            filters["channels"] = list(channels)
            # A name takes one lookup for each channel an event arrives in; an id takes none.
            self._names_channels = self._names_channels or any(channel.startswith("#") for channel in channels)
        if reactions:
            filters["reactions"] = [reaction.strip(":") for reaction in reactions]
        if users:
            filters["users"] = list(users)
        return Events(source_id=self.id, kinds=tuple(events), filters=filters, continue_on=continued, source=self)

    # -- What the trigger runtime asks of a source --

    def check_kinds(self, kinds: Sequence[str]) -> None:
        """Refuse event kinds this interface does not hand to triggers."""
        unknown = [kind for kind in kinds if kind not in EVENT_KINDS]
        if unknown:
            raise ValueError(f"Slack has no trigger event {unknown}; it takes event kinds from {list(EVENT_KINDS)}")

    def check(self, event: SlackEvent, filters: Dict[str, Any]) -> Optional[str]:
        """Why an event does not pass a trigger's filter (its channels, reactions and users), or None."""
        return refusal(event, filters)

    def made_at(self, event: SlackEvent) -> Optional[float]:
        """None: what the bot posts is dropped before it reaches a trigger."""
        return None

    async def amade_by_agent_account(self, event: SlackEvent) -> bool:
        return False

    def describe(self, event: SlackEvent) -> List[EventField]:
        """The message as a run reads it."""
        return describe(event)

    def run_metadata(self, event: SlackEvent) -> Dict[str, Any]:
        metadata = {"channel_id": event.channel}
        if event.ts:
            metadata.update(thread_id=event.thread_ts, message_ts=event.ts)
        return metadata

    def dump(self, event: SlackEvent) -> Dict[str, Any]:
        stored = asdict(event)
        # Slack's legacy verification token comes with every event. It is a secret of the app, and
        # a stored event can be read through the API.
        stored["payload"].pop("token", None)
        return stored

    def load(self, stored: Dict[str, Any]) -> SlackEvent:
        return SlackEvent(**stored)

    async def _channel_name(self, channel: str, client: Any) -> Optional[str]:
        if channel not in self._channel_names:
            try:
                info = await client.conversations_info(channel=channel)
                self._channel_names[channel] = str((info.get("channel") or {}).get("name") or "")
            except Exception as exc:
                # Not cached: the next message asks again. A filter on the channel's id still works.
                log_error(f"Slack channel {channel} could not be read for its name: {type(exc).__name__}: {exc}")
                return None
        return self._channel_names[channel] or None

    async def _reacted_message(self, event: SlackEvent, client: Any) -> SlackEvent:
        """A reaction with the message it was added to: its text and the thread it belongs to."""
        try:
            found = await client.conversations_replies(channel=event.channel, ts=event.ts, limit=1, inclusive=True)
            message = next(iter(found.get("messages") or []), None) or {}
        except Exception as exc:
            # The reaction still fires; the run is told which message it was, without its text.
            log_error(f"Slack message {event.channel}:{event.ts} could not be read: {type(exc).__name__}: {exc}")
            return event
        return replace(event, text=message.get("text") or "", thread_ts=message.get("thread_ts") or event.ts)

    async def _deliver(self, body: Dict[str, Any], client: Any) -> None:
        """Hand a verified Slack event to the triggers declared on AgentOS."""
        event = parse_event(body)
        if event is None or self.triggers is None or event.kind not in self.events:
            return
        # The bot's own messages, reactions and joins are not events.
        if self.ctx.bot_user_id and event.user == self.ctx.bot_user_id:
            return
        mentions_bot = bool(self.ctx.bot_user_id and f"<@{self.ctx.bot_user_id}>" in event.text)
        if event.kind in (MESSAGE, MESSAGE_REPLY, APP_MENTION):
            if self.ctx.entity is not None and (mentions_bot or not self.ctx.reply_to_mentions_only):
                # The agent this interface serves answers the message itself.
                return
            if event.kind != APP_MENTION and mentions_bot and APP_MENTION in self.events:
                # Slack sends a mention twice, as a message and as an app_mention: the mention is the event.
                return
        if self._names_channels:
            name = await self._channel_name(event.channel, client)
            if name:
                event = replace(event, channel_name=name)
        if event.kind == REACTION_ADDED:
            event = await self._reacted_message(event, client)
        try:
            await self.triggers.areceive(
                self,
                Delivery(source_id=self.id, delivery_id=event.event_id, kind=event.kind, key=event.key, event=event),
            )
        except Exception as exc:
            # Slack was already answered: the failure is logged, and the runs that did start stand.
            log_error(f"Slack {event.kind} {event.event_id} did not start its trigger runs: {exc}")

    def get_router(self, use_async: bool = True, **kwargs) -> APIRouter:
        if self.ctx.entity is None and self.triggers is None:
            raise ValueError(
                "Slack requires an agent, team, or workflow, or a trigger that listens to it: "
                'Trigger(on=slack.on("message"), ...)'
            )
        # Settings are read when the router is built; the runs, caches and Bolt app are kept
        settings = self._build_context()
        # Bolt and the bot ids were built from the old credentials, so attach_routes rebuilds them
        if any(getattr(settings, name) != getattr(self.ctx, name) for name in ("token", "signing_secret", "ssl")):
            self.ctx.bolt_app = self.ctx.bot_id = self.ctx.bot_user_id = None
        for setting in fields(SlackContext):
            if setting.name not in _RUNTIME_FIELDS:
                setattr(self.ctx, setting.name, getattr(settings, setting.name))
        self.router = attach_routes(
            router=APIRouter(prefix=self.prefix, tags=self.tags),  # type: ignore
            context=self.ctx,
            deliver=self._deliver if self.triggers is not None else None,
        )
        # Without AgentOS nothing else closes the interface
        self.router.add_event_handler("shutdown", self.aclose)

        return self.router

    async def astart(self) -> None:
        if self.ctx.company is None or not self.ctx.company.deliver or self._task_delivery is not None:
            return
        from agno.os.interfaces.slack.background import BackgroundDelivery
        from agno.os.interfaces.slack.company import TaskDelivery
        from agno.os.interfaces.slack.delivery import ReplyDelivery

        agent_os = getattr(self.ctx.company, "agent_os", None)
        if getattr(self.ctx.company, "report_background_runs", False):
            self._background_delivery = BackgroundDelivery(self.ctx)
            await self._background_delivery.start()
        self._task_delivery = TaskDelivery(self.ctx)
        await self._task_delivery.start()
        # Only a durable queue runs a turn past the process that accepted it
        queue = getattr(agent_os, "queue", None)
        if getattr(queue, "durable", False):
            self._reply_delivery = ReplyDelivery(self.ctx)
            await self._reply_delivery.start()

    async def aclose(self) -> None:
        for delivery in (self._task_delivery, self._reply_delivery, self._background_delivery):
            if delivery is not None:
                await delivery.stop()
        self._task_delivery = self._reply_delivery = self._background_delivery = None
        await aclose_runs(self.ctx)
