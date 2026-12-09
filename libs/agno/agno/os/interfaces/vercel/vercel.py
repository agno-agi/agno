"""Expose an Agno Agent or Team through the Vercel AI SDK UI stream protocol."""

from typing import List, Optional, Union

from fastapi import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.vercel.router import attach_routes
from agno.os.scopes import is_built_in
from agno.team import RemoteTeam, Team


class VercelAISDK(BaseInterface):
    type = "vercel"

    agent: Optional[Union[Agent, RemoteAgent]]

    def __init__(
        self,
        agent: Optional[Union[Agent, RemoteAgent]] = None,
        team: Optional[Union[Team, RemoteTeam]] = None,
        prefix: str = "",
        tags: Optional[List[str]] = None,
    ):
        """Configure the entity, route prefix and OpenAPI tags for this interface."""
        self.agent = agent
        self.team = team
        self.prefix = prefix
        self.tags = tags or ["Vercel AI SDK"]
        if not (self.agent or self.team):
            raise ValueError("VercelAISDK requires an agent or a team")

    def get_router(self) -> APIRouter:
        self.router = APIRouter(prefix=self.prefix, tags=[tag for tag in self.tags])
        return attach_routes(router=self.router, agent=self.agent, team=self.team)

    def get_scope_mappings(self) -> dict:
        # Agent precedence matches router dispatch when both entities are supplied.
        family = "agents" if self.agent is not None else "teams"
        entity_id = getattr(self.agent or self.team, "id", None)
        if isinstance(entity_id, str) and is_built_in(family, entity_id):
            return {f"POST {self.prefix}/chat": [f"{family}:{entity_id}:run"]}
        return {f"POST {self.prefix}/chat": [f"{family}:run"]}
