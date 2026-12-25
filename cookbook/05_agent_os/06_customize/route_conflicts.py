"""Keep existing FastAPI health and home routes when adding AgentOS."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    base_app = FastAPI(title="Custom Route Owner")

    @base_app.get("/")
    async def custom_home() -> dict[str, str]:
        return {"owner": "base_app", "route": "/"}

    @base_app.get("/health")
    async def custom_health() -> dict[str, str]:
        return {"status": "custom_ok", "owner": "base_app"}

    agent = Agent(
        id="route-conflict-agent",
        name="Route Conflict Agent",
        model="openai:gpt-6.1-terra",
    )
    return AgentOS(
        id="route-conflict-os",
        db=SqliteDb(id="route-conflict-db", db_file="tmp/agent_os_route_conflicts.db"),
        agents=[agent],
        base_app=base_app,
        on_route_conflict="preserve_base_app",
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
