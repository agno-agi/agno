"""Translate a support ticket into a draft reply and a run ID."""

from typing import Any

import uvicorn
from agno.agent import Agent
from agno.exceptions import RunStatusError
from agno.os import AgentOS
from agno.os.interfaces.base import BaseInterface
from fastapi import APIRouter, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field


class Ticket(BaseModel):
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


class SupportInterface(BaseInterface):
    agent: Agent
    type = "support"
    prefix = "/support"
    tags = ["Support"]

    def __init__(self, agent: Agent):
        self.agent = agent

    def get_router(self, use_async: bool = True, **kwargs: Any) -> APIRouter:
        self.router = APIRouter(prefix=self.prefix, tags=[*self.tags])

        @self.router.post("/draft")
        async def draft(ticket: Ticket, request: Request) -> dict[str, str]:
            result = await self.agent.arun(
                f"Subject: {ticket.subject}\n\n{ticket.body}",
                user_id=getattr(request.state, "user_id", None),
            )
            try:
                result.raise_for_status()
            except RunStatusError as error:
                raise HTTPException(
                    status_code=502, detail="Could not draft a reply"
                ) from error
            if not result.content or not result.run_id:
                raise HTTPException(status_code=502, detail="No draft returned")
            return {"draft": result.content, "run_id": result.run_id}

        return self.router

    def get_scope_mappings(self) -> dict[str, list[str]]:
        return {f"POST {self.prefix}/draft": ["agents:support:run"]}


def app() -> FastAPI:
    agent = Agent(
        id="support",
        model="openai:gpt-6.1-terra",
        instructions="""\
Draft a short support reply for a person to review.
Ask for missing details and never claim to have taken action.
""",
    )
    return AgentOS(agents=[agent], interfaces=[SupportInterface(agent)]).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
