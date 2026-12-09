import asyncio
from typing import Dict, List, Optional, Union

from fastapi.routing import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.db.base import AsyncBaseDb, BaseDb
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.msteams.helpers import (
    MSTeamsConfig,
    _ActivityPostRejected,
    _format_exception,
    build_conversation_ref,
    create_conversation_async,
    find_destinations,
    save_conversation_ref,
    send_teams_message_async,
)
from agno.os.interfaces.msteams.router import _SESSION_DISPATCH, attach_routes
from agno.team import RemoteTeam, Team
from agno.utils.log import log_warning
from agno.workflow import RemoteWorkflow, Workflow


class MSTeams(BaseInterface):
    """Microsoft Teams interface with conversation-scoped sessions and personal-chat alerts."""

    type = "msteams"

    # JWT validation happens inside the webhook — the base AgentOS auth
    # layer must NOT re-validate the request.
    authenticates_own_requests = True

    agent: Optional[Union[Agent, RemoteAgent]]
    router: APIRouter

    def __init__(
        self,
        agent: Optional[Union[Agent, RemoteAgent]] = None,
        team: Optional[Union[Team, RemoteTeam]] = None,
        workflow: Optional[Union[Workflow, RemoteWorkflow]] = None,
        prefix: str = "/msteams",
        tags: Optional[List[str]] = None,
        show_reasoning: bool = False,
        send_user_id_to_context: bool = False,
        streaming: bool = True,
        app_id: Optional[str] = None,
        app_password: Optional[str] = None,
        tenant_id: Optional[str] = None,
        request_timeout: int = 30,
        max_file_size: int = 1_073_741_824,
        authorize_senders: bool = True,
        default_role: Optional[str] = None,
        users: Optional[Dict[str, str]] = None,
        resolve_user_identity: bool = False,
        reply_to_thread_after_mention: bool = False,
    ):
        self.agent = agent
        self.team = team
        self.workflow = workflow
        self.prefix = prefix
        self.tags = tags or ["Microsoft Teams"]
        self.show_reasoning = show_reasoning
        self.send_user_id_to_context = send_user_id_to_context
        self.streaming = streaming
        self.app_id = app_id
        self.app_password = app_password
        self.tenant_id = tenant_id
        self.request_timeout = request_timeout
        self.max_file_size = max_file_size
        self.authorize_senders = authorize_senders
        self.default_role = default_role
        self.users = users
        self.resolve_user_identity = resolve_user_identity
        self.reply_to_thread_after_mention = reply_to_thread_after_mention
        # Built once and shared with the router: the cached bot access token
        # lives on it, so a per-call config would re-authenticate every time.
        self._config: Optional[MSTeamsConfig] = None

        if not (self.agent or self.team or self.workflow):
            raise ValueError("MSTeams requires an agent, team, or workflow")

    def _get_config(self) -> MSTeamsConfig:
        if self._config is None:
            self._config = MSTeamsConfig.init(
                app_id=self.app_id,
                app_password=self.app_password,
                tenant_id=self.tenant_id,
                request_timeout=self.request_timeout,
            )
        return self._config

    def get_router(self) -> APIRouter:
        self.router = APIRouter(prefix=self.prefix, tags=self.tags)  # type: ignore

        self.router = attach_routes(
            router=self.router,
            agent=self.agent,
            team=self.team,
            workflow=self.workflow,
            show_reasoning=self.show_reasoning,
            send_user_id_to_context=self.send_user_id_to_context,
            streaming=self.streaming,
            config=self._get_config(),
            max_file_size=self.max_file_size,
            authorize_senders=self.authorize_senders,
            default_role=self.default_role,
            users=self.users,
            resolve_user_identity=self.resolve_user_identity,
            reply_to_thread_after_mention=self.reply_to_thread_after_mention,
        )

        return self.router

    async def asend_alert(self, user_id: str, text: str, create_chat: bool = False) -> bool:
        """Send a personal alert, optionally opening a chat for a previously checked sender."""
        if not text.strip():
            raise ValueError("text must not be blank")
        entity, entity_type = self._resolve_entity()
        db = getattr(entity, "db", None)
        if not isinstance(db, (BaseDb, AsyncBaseDb)):
            log_warning("MSTeams.asend_alert: entity has no DB configured; cannot resolve user's conversation")
            return False

        entity_id = getattr(entity, "id", None) or getattr(entity, "name", None) or entity_type

        session_type = _SESSION_DISPATCH[entity_type][0]
        app_id = self._config.app_id if self._config is not None else MSTeamsConfig._resolve_app_id(self.app_id)
        try:
            ref, address, source_id = await find_destinations(db, session_type, entity_id, user_id, app_id)
        except Exception as e:
            log_warning(f"MSTeams.asend_alert: session lookup failed: {_format_exception(e)}", exc_info=False)
            return False
        if ref is not None:
            config = self._get_config()
            if config.app_id != app_id:
                return False
            await send_teams_message_async(
                service_url=ref["service_url"],
                conversation_id=ref["conversation_id"],
                message=text,
                config=config,
                bot_identity=ref["bot_identity"],
            )
            return True
        if not create_chat or address is None or not source_id:
            return False
        config = self._get_config()
        created = await create_conversation_async(address, config)
        if created is None:
            return False
        conversation_id, service_url = created
        bot = address["bot_identity"]
        try:
            await send_teams_message_async(
                service_url=service_url, conversation_id=conversation_id, message=text, config=config, bot_identity=bot
            )
        except _ActivityPostRejected:
            return False

        recipient = {key: address[key] for key in ("tenant_id", "aad_object_id")}
        ref = build_conversation_ref(service_url, conversation_id, bot, recipient)
        await save_conversation_ref(db, session_type, source_id, user_id, ref)
        return True

    def send_alert(self, user_id: str, text: str, create_chat: bool = False) -> bool:
        """Blocking twin of :meth:`asend_alert`, for scripts and schedulers."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.asend_alert(user_id, text, create_chat=create_chat))
        raise RuntimeError("send_alert cannot be called from a running event loop; await asend_alert instead")

    def _resolve_entity(self):
        if self.agent is not None:
            return self.agent, "agent"
        if self.team is not None:
            return self.team, "team"
        return self.workflow, "workflow"
