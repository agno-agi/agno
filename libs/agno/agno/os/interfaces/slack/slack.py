import asyncio
from dataclasses import fields
from os import getenv
from ssl import SSLContext
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Union

from fastapi import FastAPI
from fastapi.routing import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.agent.protocol import AgentProtocol
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.slack.context import SlackContext, build_context
from agno.os.interfaces.slack.executor import aclose_runs
from agno.os.interfaces.slack.router import attach_routes
from agno.team import RemoteTeam, Team
from agno.workflow import RemoteWorkflow, Workflow

if TYPE_CHECKING:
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
    type = "slack"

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
            reply_to_thread_after_mention: Answer untagged human replies in mention-only mode once this bot has
                been mentioned in the thread or has posted in it. Invite the bot to the conversation and add the
                bot event and scope for its type: message.channels with channels:history, message.groups with
                groups:history, or message.mpim with mpim:history. A thread with no cached answer is read with
                conversations.replies; a thread found without the bot is read again after a minute.
            token: The Slack bot token (defaults to SLACK_TOKEN)
            signing_secret: The Slack signing secret for HTTP routes (defaults to SLACK_SIGNING_SECRET)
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

        if not (self.agent or self.team or self.workflow):
            raise ValueError("Slack requires an agent, team, or workflow")

        self.ctx: SlackContext = self._build_context()
        self._task_delivery: Optional["TaskDelivery"] = None
        self._reply_delivery: Optional["ReplyDelivery"] = None
        self._socket_mode_task: Optional[asyncio.Task[Any]] = None
        self._socket_mode_closing = False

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
        )

    def _sync_context(self, settings: SlackContext) -> None:
        # Settings are read when the router is built; the runs, caches and Bolt app are kept
        # Bolt and the bot ids were built from the old credentials, so attach_routes rebuilds them
        if any(getattr(settings, name) != getattr(self.ctx, name) for name in ("token", "signing_secret", "ssl")):
            self.ctx.bolt_app = self.ctx.bot_id = self.ctx.bot_user_id = None
        for setting in fields(SlackContext):
            if setting.name not in _RUNTIME_FIELDS:
                setattr(self.ctx, setting.name, getattr(settings, setting.name))

    def get_router(self, use_async: bool = True, **kwargs) -> APIRouter:
        self._sync_context(self._build_context())
        self.router = attach_routes(
            router=APIRouter(prefix=self.prefix, tags=self.tags),  # type: ignore
            context=self.ctx,
        )
        # Without AgentOS nothing else closes the interface
        self.router.add_event_handler("shutdown", self.aclose)

        return self.router

    async def astart_socket_mode(self, app_token: Optional[str] = None, *, app: Optional[FastAPI] = None) -> None:
        """Run standalone Socket Mode until cancelled or closed with ``aclose``.

        ``app_token`` takes precedence over ``SLACK_APP_TOKEN`` (an empty argument falls
        back to the environment). The bot token and settings come from this interface.
        No signing secret or HTTP server is required. Supply ``app`` when using a host's
        authorization/user directory; a configured Company's app is used otherwise.
        Shutdown uses the same bounded drain as the HTTP interface.
        """
        if self._socket_mode_task is not None:
            raise RuntimeError("Slack Socket Mode is already running on this interface")
        app_token = app_token or getenv("SLACK_APP_TOKEN")
        if not app_token:
            raise ValueError("Slack Socket Mode requires app_token or SLACK_APP_TOKEN")
        host = app if app is not None else getattr(self.ctx.company, "app", None)
        if host is None and (self.authorize_senders or self.ctx.company is not None):
            raise ValueError("Slack Socket Mode requires app= for the configured host authorization")

        from agno.os.interfaces.slack.socket_mode import run_socket_mode

        previous_app = self.ctx.app
        self._socket_mode_task = asyncio.current_task()
        try:
            # Reading a remote entity's name can synchronously refresh its configuration.
            settings = await asyncio.to_thread(self._build_context)
            self._sync_context(settings)
            self.ctx.app = host
            auth = await self.ctx.web().auth_test()
            self.ctx.bot_id, self.ctx.bot_user_id = auth.get("bot_id"), auth.get("user_id")
            await self.astart()
            await run_socket_mode(app_token, self.ctx)
        finally:
            self._socket_mode_closing = True
            try:
                await self.aclose()
            finally:
                self.ctx.app = previous_app
                self._socket_mode_task = None
                self._socket_mode_closing = False

    def start_socket_mode(self, app_token: Optional[str] = None, *, app: Optional[FastAPI] = None) -> None:
        """Blocking Socket Mode startup for scripts without a running event loop."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("start_socket_mode() cannot run in an event loop; await astart_socket_mode() instead")
        asyncio.run(self.astart_socket_mode(app_token, app=app))

    async def astart(self) -> None:
        if self.ctx.company is None or not self.ctx.company.deliver or self._task_delivery is not None:
            return
        from agno.os.interfaces.slack.company import TaskDelivery
        from agno.os.interfaces.slack.delivery import ReplyDelivery

        self._task_delivery = TaskDelivery(self.ctx)
        await self._task_delivery.start()
        # Only a durable queue runs a turn past the process that accepted it
        queue = getattr(getattr(self.ctx.company, "agent_os", None), "queue", None)
        if getattr(queue, "durable", False):
            self._reply_delivery = ReplyDelivery(self.ctx)
            await self._reply_delivery.start()

    async def aclose(self) -> None:
        socket_task = self._socket_mode_task
        if socket_task is not None and socket_task is not asyncio.current_task():
            if not self._socket_mode_closing:
                self._socket_mode_closing = True
                socket_task.cancel()
            try:
                await asyncio.shield(socket_task)
            except asyncio.CancelledError:
                if not socket_task.done():
                    raise
            return
        for delivery in (self._task_delivery, self._reply_delivery):
            if delivery is not None:
                await delivery.stop()
        self._task_delivery = self._reply_delivery = None
        await aclose_runs(self.ctx)
