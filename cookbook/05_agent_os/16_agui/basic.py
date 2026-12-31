"""Serve one agent over the default AG-UI event stream."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-basic-db",
        db_file="tmp/agui_basic.db",
    )

    assistant = Agent(
        id="agui-assistant",
        name="AG-UI Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Give a concise explanation in plain language.
Use one concrete example.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="agui-basic-os",
        description="A minimal AgentOS with one AG-UI interface.",
        agents=[assistant],
        interfaces=[AGUI(agent=assistant)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY on the server.")
    uvicorn.run(app(), host="127.0.0.1", port=7777)
