"""Measure how long AgentOS takes to start each response."""

from time import perf_counter

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI, Request, Response
from starlette.middleware.base import RequestResponseEndpoint


def app() -> FastAPI:
    agent = Agent(id="editor", model="openai:gpt-6.1-terra")
    api = AgentOS(agents=[agent], telemetry=False).get_app()

    @api.middleware("http")
    async def measure(request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = perf_counter()
        response = await call_next(request)
        elapsed_ms = (perf_counter() - start) * 1000
        response.headers["Server-Timing"] = f"app;dur={elapsed_ms:.1f}"
        return response

    return api


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
