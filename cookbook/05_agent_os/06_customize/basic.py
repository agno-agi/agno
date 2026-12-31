"""Add a support agent to a FastAPI app with two existing routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.runtime_status = "ready"
    try:
        yield
    finally:
        app.state.runtime_status = "stopped"


def app() -> FastAPI:
    base_app = FastAPI(title="Company API")

    @base_app.get("/customers")
    async def get_customers() -> list[dict[str, object]]:
        return [{"id": 1, "name": "Ada"}, {"id": 2, "name": "Grace"}]

    @base_app.get("/account/{account_id}")
    async def get_account(account_id: str) -> dict[str, str]:
        return {"account_id": account_id, "status": "active"}

    db = SqliteDb(id="custom-base-app-db", db_file="tmp/agent_os_custom_base_app.db")
    support_agent = Agent(
        id="custom-base-app-agent",
        name="Custom Base App Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Explain a general troubleshooting step for the reported issue.
Ask for missing details. You cannot look up accounts or customer records.
""",
    )
    return AgentOS(
        id="custom-base-app-os",
        db=db,
        agents=[support_agent],
        base_app=base_app,
        lifespan=lifespan,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
