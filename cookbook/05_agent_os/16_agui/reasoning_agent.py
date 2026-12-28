"""Stream reasoning events and the final answer on /reasoning/agui."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.models.openai import OpenAIResponses
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-reasoning-db",
        db_file="tmp/agui_reasoning.db",
    )

    reasoning_agent = Agent(
        id="agui-reasoning-agent",
        name="AG-UI Reasoning Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        reasoning_model=OpenAIResponses(id="gpt-5.6-sol"),
        instructions="Solve the problem carefully, then give a concise final answer.",
    )

    agent_os = AgentOS(
        id="agui-reasoning-os",
        description="AgentOS translating Agno reasoning events to AG-UI.",
        agents=[reasoning_agent],
        interfaces=[AGUI(agent=reasoning_agent, prefix="/reasoning")],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY on the server.")
    uvicorn.run(app(), host="127.0.0.1", port=7777)
