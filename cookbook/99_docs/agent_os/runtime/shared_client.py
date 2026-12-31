"""Share an HTTP client across requests and close it when AgentOS stops."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI, Request


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        app.state.http = client
        yield
    print("HTTP client closed:", client.is_closed)


def app() -> FastAPI:
    agent = Agent(id="support", model="openai:gpt-6.1-terra")
    api = AgentOS(agents=[agent], lifespan=lifespan, telemetry=False).get_app()

    @api.get("/client-status")
    async def client_status(request: Request) -> dict[str, bool]:
        return {"open": not request.app.state.http.is_closed}

    return api


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
