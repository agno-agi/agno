import asyncio
import json
from typing import List, Optional, Union, cast

from fastapi.routing import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.db.base import AsyncBaseDb, BaseDb
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.msteams.helpers import (
    _SESSION_PAGE_SIZE,
    MSTeamsConfig,
    _format_exception,
    _format_markdown,
    _lookup_options,
    _maybe_delivered,
    _split_message,
    extract_conversation_ref,
    send_teams_message_async,
)
from agno.os.interfaces.msteams.router import _SESSION_DISPATCH, _entity_id, attach_routes
from agno.team import RemoteTeam, Team
from agno.utils.log import log_info, log_warning
from agno.workflow import RemoteWorkflow, Workflow

_ALERT_MAX_PAGES = 5


class MSTeamsAlertError(Exception):
    """A proactive alert that failed; the cause is chained.

    `maybe_delivered` is True when the alert may still have reached Teams (a timeout or a server error after it was
    sent), so it must not be sent again; False when it surely did not arrive and sending again is safe.
    """

    def __init__(self, message: str, *, maybe_delivered: bool) -> None:
        super().__init__(message)
        self.maybe_delivered = maybe_delivered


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
        streaming: bool = True,
        app_id: Optional[str] = None,
        app_password: Optional[str] = None,
        tenant_id: Optional[str] = None,
        request_timeout: int = 30,
        max_file_size: int = 1_073_741_824,
    ):
        self.agent = agent
        self.team = team
        self.workflow = workflow
        self.prefix = prefix
        self.tags = tags or ["Microsoft Teams"]
        self.show_reasoning = show_reasoning
        self.streaming = streaming
        self.app_id = app_id
        self.app_password = app_password
        self.tenant_id = tenant_id
        self.request_timeout = request_timeout
        self.max_file_size = max_file_size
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
            streaming=self.streaming,
            config=self._get_config(),
            max_file_size=self.max_file_size,
        )

        return self.router

    async def asend_alert(self, user_id: str, text: str) -> bool:
        """Send to a saved personal chat among the user's 250 newest Teams sessions; reject blank text.

        On a store whose `get_sessions` has no `filter_expr`, the 250 newest sessions of any kind are searched instead.

        Returns False when no saved chat is found: logs distinguish no sessions (wrong ID or no history) from sessions
        without a reference. Any other failure raises `MSTeamsAlertError`; send again only when its `maybe_delivered` is
        False, since Teams cannot say whether an alert that timed out or met a server error arrived. An alert long
        enough to be sent in parts reports any failure as maybe delivered, as an earlier part may be in the chat.
        """
        if not text.strip():
            raise ValueError("text must not be blank")
        entity, entity_type = self._resolve_entity()
        db = getattr(entity, "db", None)
        if not isinstance(db, (BaseDb, AsyncBaseDb)):
            log_warning("MSTeams: alert lookup needs an entity DB; none is configured")
            return False

        entity_id = _entity_id(entity, entity_type)

        session_filter = dict(
            session_type=_SESSION_DISPATCH[entity_type][0],
            user_id=user_id,
            component_id=entity_id,
            limit=_SESSION_PAGE_SIZE,
            deserialize=False,
            # created_at, not updated_at: upsert rewrites updated_at on every save,
            # which lets a write to an older session float it above the current one.
            sort_by="created_at",
            sort_order="desc",
            # Only this interface's sessions can hold a chat reference, so API runs and others are skipped
            **_lookup_options(db, f"msteams:{entity_id}:"),
        )
        ref = None
        saw_sessions = False
        try:
            for page in range(1, _ALERT_MAX_PAGES + 1):
                if isinstance(db, AsyncBaseDb):
                    result = await db.get_sessions(**session_filter, page=page)  # type: ignore[arg-type]
                else:
                    result = await asyncio.to_thread(db.get_sessions, **session_filter, page=page)  # type: ignore[arg-type]
                sessions, total = result if isinstance(result, tuple) else (result, len(result))
                saw_sessions |= bool(sessions)
                for session in cast(List[dict], sessions)[:_SESSION_PAGE_SIZE]:
                    data = session.get("session_data")
                    if isinstance(data, str):
                        data = json.loads(data)
                    ref = extract_conversation_ref(data)
                    if ref:
                        break
                if ref or not sessions or page * _SESSION_PAGE_SIZE >= total:
                    break
        except Exception as e:
            log_warning(f"MSTeams: alert session lookup failed: {_format_exception(e)}", exc_info=False)
            raise MSTeamsAlertError("Teams alert not sent: the session lookup failed", maybe_delivered=False) from e
        if not ref:
            log_info(
                "MSTeams: alert lookup found sessions but no personal-chat reference"
                if saw_sessions
                else "MSTeams: alert lookup found no sessions for this user"
            )
            return False

        try:
            await send_teams_message_async(
                service_url=ref["service_url"],
                conversation_id=ref["conversation_id"],
                message=text,
                config=self._get_config(),
                bot_identity=ref.get("bot_identity"),
                proactive=True,
            )
        except Exception as e:
            # An alert long enough to go out in parts may have some of them in the chat whichever part failed
            if _maybe_delivered(e) or len(_split_message(_format_markdown(text, reasoning=False))) > 1:
                raise MSTeamsAlertError("Teams alert may have been delivered", maybe_delivered=True) from e
            raise MSTeamsAlertError("Teams alert not delivered", maybe_delivered=False) from e
        return True

    def send_alert(self, user_id: str, text: str) -> bool:
        """Blocking twin of :meth:`asend_alert`, for scripts and schedulers."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.asend_alert(user_id, text))
        raise RuntimeError("send_alert cannot be called from a running event loop; await asend_alert instead")

    def _resolve_entity(self):
        if self.agent is not None:
            return self.agent, "agent"
        if self.team is not None:
            return self.team, "team"
        return self.workflow, "workflow"
