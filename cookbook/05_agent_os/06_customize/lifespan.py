"""Add a second agent at startup and refresh the AgentOS discovery document."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI, agent_os: AgentOS) -> AsyncIterator[None]:
    """AgentOS injects its instance into the parameter named agent_os."""
    if agent_os.agents is None:
        agent_os.agents = []
    if not any(agent.id == "startup-agent" for agent in agent_os.agents):
        agent_os.agents.append(
            Agent(
                id="startup-agent",
                name="Startup Agent",
                model="openai:gpt-6.1-terra",
                db=agent_os.db,
            )
        )
        agent_os.resync(app=app)

    app.state.lifespan_ready = True
    print("Startup complete. Check /config for startup-agent.")
    try:
        yield
    finally:
        app.state.lifespan_ready = False
        print("Lifespan shutdown complete.")


def app() -> FastAPI:
    db = SqliteDb(id="custom-lifespan-db", db_file="tmp/agent_os_custom_lifespan.db")
    initial_agent = Agent(
        id="initial-agent",
        name="Initial Agent",
        model="openai:gpt-6.1-terra",
        db=db,
    )
    return AgentOS(
        id="custom-lifespan-os",
        db=db,
        agents=[initial_agent],
        lifespan=lifespan,
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app(), host="127.0.0.1", port=7777)
