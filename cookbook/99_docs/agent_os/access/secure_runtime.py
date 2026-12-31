"""Require a verified JWT and the config:read permission for runtime discovery."""

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    research = Agent(id="research", model="openai:gpt-6.1-terra")
    return AgentOS(
        id="my-agent-os",
        agents=[research],
        authorization=True,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
