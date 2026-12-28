"""Authenticated WebRTC signaling for local agents and teams."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from agno.agent import Agent
from agno.db.base import SessionType
from agno.os.auth import INTERNAL_SCHEDULER_USER_ID
from agno.os.middleware.user_scope import assert_session_writable, get_scoped_user_id, sync_directory_from_request
from agno.os.utils import resolve_agent, resolve_team
from agno.run.background import turn_from_run_route
from agno.team import Team

if TYPE_CHECKING:
    from agno.os import AgentOS
    from agno.registry import Registry


class VoiceOffer(BaseModel):
    session_id: str = Field(min_length=1, max_length=256)
    sdp: str = Field(min_length=1, max_length=65536)


async def connect_voice(
    os: AgentOS, registry: Optional[Registry], request: Request, offer: VoiceOffer, component_id: str, kind: SessionType
) -> dict[str, str]:
    user_id = get_scoped_user_id(request) or getattr(request.state, "user_id", None)
    if not user_id or user_id == INTERNAL_SCHEDULER_USER_ID:
        raise HTTPException(401, "Voice requires an authenticated user")
    session_id = offer.session_id
    if getattr(request.state, "session_id", None) not in (None, session_id):
        raise HTTPException(403, "Session mismatch")
    sync_directory_from_request(request, user_id)
    turn_from_run_route.set(True)
    component: Agent | Team
    if kind == SessionType.TEAM:
        team = await resolve_team(
            component_id, os.teams, os.db, registry, request=request, user_id=user_id, session_id=session_id
        )
        if not isinstance(team, Team):
            raise HTTPException(404, "Voice unavailable")
        component = team
        owner_field = "team_id"
    else:
        agent = await resolve_agent(
            component_id, os.agents, os.db, registry, request=request, user_id=user_id, session_id=session_id
        )
        if not isinstance(agent, Agent):
            raise HTTPException(404, "Voice unavailable")
        component = agent
        owner_field = "agent_id"
    if component.voice is None or component.db is None:
        raise HTTPException(404, "Voice unavailable")
    await assert_session_writable(component.db, session_id, user_id, session_type=kind)
    session = await component.aget_session(session_id=session_id, user_id=user_id)
    if not session or session.user_id != user_id or getattr(session, owner_field, None) != component_id:
        raise HTTPException(404, "Conversation not found")
    if isinstance(component, Team):
        component.store_member_responses = True
    if not hasattr(request.app.state, "active_voice"):
        request.app.state.active_voice = set()
    active = request.app.state.active_voice
    if len(active) >= 8 or session_id in active:
        raise HTTPException(409, "Voice session busy")
    try:
        from agno.voice.webrtc import _answer
    except ImportError as exc:
        raise HTTPException(503, "Install agno[voice] on the server") from exc
    context = {
        key: getattr(request.state, key)
        for key in ("dependencies", "metadata", "session_state")
        if getattr(request.state, key, None) is not None
    }
    active.add(session_id)
    try:
        return await _answer(offer.sdp, component, session_id, user_id, context, active)
    except BaseException:
        active.discard(session_id)
        raise
