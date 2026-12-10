import asyncio
import json
from typing import Dict, List, Optional, Tuple, Union, cast

import httpx2
from fastapi.routing import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.db.base import AsyncBaseDb, BaseDb
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.msteams.helpers import (
    MSTeamsConfig,
    _format_exception,
    build_conversation_ref,
    create_conversation,
    extract_address,
    extract_conversation_ref,
    is_trusted_destination,
    merge_conversation_ref,
    send_teams_message_async,
)
from agno.os.interfaces.msteams.router import _SESSION_DISPATCH, attach_routes
from agno.team import RemoteTeam, Team
from agno.utils.log import log_info, log_warning
from agno.workflow import RemoteWorkflow, Workflow

_ALERT_PAGE_SIZE = 50
_ALERT_MAX_PAGES = 5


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
        """Send to a saved personal chat among the 250 newest sessions; reject blank text.

        With ``create_chat``, a user with no saved chat whose messages this bot checked gets a new one, opened from
        the address their own session keeps. A missing chat returns False. Logs distinguish no sessions (wrong ID or
        no history) from no reference found.
        """
        if not text.strip():
            raise ValueError("text must not be blank")
        entity, entity_type = self._resolve_entity()
        db = getattr(entity, "db", None)
        if not isinstance(db, (BaseDb, AsyncBaseDb)):
            log_warning("MSTeams.asend_alert: entity has no DB configured; cannot resolve user's conversation")
            return False

        entity_id = getattr(entity, "id", None) or getattr(entity, "name", None) or entity_type
        session_type = _SESSION_DISPATCH[entity_type][0]
        # Only this bot's saved chats and addresses are used, at an https Bot Connector URL
        config = self._get_config()

        session_filter = dict(
            session_type=session_type,
            user_id=user_id,
            component_id=entity_id,
            limit=_ALERT_PAGE_SIZE,
            deserialize=False,
            # created_at, not updated_at: upsert rewrites updated_at on every save,
            # which lets a write to an older session float it above the current one.
            sort_by="created_at",
            sort_order="desc",
        )
        ref = None
        address: Optional[Tuple[dict, str]] = None
        saw_sessions = False
        try:
            for page in range(1, _ALERT_MAX_PAGES + 1):
                if isinstance(db, AsyncBaseDb):
                    result = await db.get_sessions(**session_filter, page=page)  # type: ignore[arg-type]
                else:
                    result = await asyncio.to_thread(db.get_sessions, **session_filter, page=page)  # type: ignore[arg-type]
                sessions, total = result if isinstance(result, tuple) else (result, len(result))
                saw_sessions |= bool(sessions)
                for session in cast(List[dict], sessions)[:_ALERT_PAGE_SIZE]:
                    data = session.get("session_data")
                    if isinstance(data, str):
                        data = json.loads(data)
                    found = extract_conversation_ref(data)
                    if found and is_trusted_destination(found, config):
                        ref = found
                        break
                    found = extract_address(data)
                    if (
                        address is None
                        and found
                        and found["user_id"] == user_id
                        and is_trusted_destination(found, config)
                    ):
                        address = found, session["session_id"]
                if ref or not sessions or page * _ALERT_PAGE_SIZE >= total:
                    break
        except Exception as e:
            log_warning(f"MSTeams.asend_alert: session lookup failed: {_format_exception(e)}", exc_info=False)
            return False
        if ref:
            await send_teams_message_async(
                service_url=ref["service_url"],
                conversation_id=ref["conversation_id"],
                message=text,
                config=config,
                bot_identity=ref.get("bot_identity"),
                proactive=True,
            )
            return True
        if not create_chat or address is None:
            log_info(
                "MSTeams.asend_alert: Sessions found but no personal-chat reference in lookup"
                if saw_sessions
                else "MSTeams.asend_alert: No sessions for this user"
            )
            return False

        found_address, session_id = address
        created = await create_conversation(found_address, config)
        if created is None:
            return False
        conversation_id, service_url = created
        bot_identity = found_address["bot_identity"]
        try:
            await send_teams_message_async(
                service_url=service_url,
                conversation_id=conversation_id,
                message=text,
                config=config,
                bot_identity=bot_identity,
                proactive=True,
            )
        except httpx2.HTTPStatusError as e:
            # Teams refused delivery to the new chat: nothing is saved, so the next alert opens it again
            if e.response.status_code in (403, 404):
                return False
            raise
        try:
            if isinstance(db, AsyncBaseDb):
                owned = await db.get_session(session_id, session_type=session_type, user_id=user_id)
            else:
                owned = await asyncio.to_thread(db.get_session, session_id, session_type=session_type, user_id=user_id)
            if owned is not None and not isinstance(owned, dict):
                ref = build_conversation_ref(service_url, conversation_id, bot_identity)
                owned.session_data = merge_conversation_ref(owned.session_data, ref)
                if isinstance(db, AsyncBaseDb):
                    await db.upsert_session(owned)
                else:
                    await asyncio.to_thread(db.upsert_session, owned)
        except Exception as e:
            log_warning(f"MSTeams.asend_alert: could not save the new chat: {_format_exception(e)}", exc_info=False)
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
