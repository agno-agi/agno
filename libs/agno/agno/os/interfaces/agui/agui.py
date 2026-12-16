"""Main class for the AG-UI app, used to expose an Agno Agent or Team in an AG-UI compatible format."""

from typing import List, Optional, Union

from fastapi.routing import APIRouter

from agno.agent import Agent
from agno.agent.remote import RemoteAgent
from agno.os.interfaces.agui.router import attach_routes
from agno.os.interfaces.base import BaseInterface
from agno.os.scopes import is_built_in
from agno.team import Team
from agno.team.remote import RemoteTeam


class AGUI(BaseInterface):
    type = "agui"

    agent: Optional[Union[Agent, RemoteAgent]]
    router: APIRouter

    def __init__(
        self,
        agent: Optional[Union[Agent, RemoteAgent]] = None,
        team: Optional[Union[Team, RemoteTeam]] = None,
        prefix: str = "",
        tags: Optional[List[str]] = None,
        emit_messages_snapshot: bool = False,
    ):
        """
        Initialize the AGUI interface.

        Args:
            agent: The agent to expose via AG-UI
            team: The team to expose via AG-UI
            prefix: Custom prefix for the router (e.g., "/agui/v1", "/chat/public")
            tags: Custom tags for the router (e.g., ["AGUI", "Chat"], defaults to ["AGUI"])
            emit_messages_snapshot: Emit persisted session history as one AG-UI MESSAGES_SNAPSHOT before live events
        """
        self.agent = agent
        self.team = team
        self.prefix = prefix
        self.tags = tags or ["AGUI"]
        self.emit_messages_snapshot = emit_messages_snapshot

        if not (self.agent or self.team):
            raise ValueError("AGUI requires an agent or a team")

    def get_router(self) -> APIRouter:
        self.router = APIRouter(prefix=self.prefix, tags=self.tags)  # type: ignore

        self.router = attach_routes(
            router=self.router,
            agent=self.agent,
            team=self.team,
            emit_messages_snapshot=self.emit_messages_snapshot,
        )

        return self.router

    def get_scope_mappings(self) -> dict:
        # Agent-wins precedence must match router dispatch (entity = agent or team)
        family = "agents" if self.agent is not None else "teams"
        entity_id = getattr(self.agent or self.team, "id", None)
        # The route has no id in its path, so a built-in component is asked for by name here:
        # a type-wide run scope does not reach it
        if isinstance(entity_id, str) and is_built_in(family, entity_id):
            return {f"POST {self.prefix}/agui": [f"{family}:{entity_id}:run"]}
        return {f"POST {self.prefix}/agui": [f"{family}:run"]}
