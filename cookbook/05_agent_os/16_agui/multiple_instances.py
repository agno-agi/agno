"""Compare chat and analysis through two independent AG-UI route prefixes."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-multiple-db",
        db_file="tmp/agui_multiple.db",
    )

    chat_agent = Agent(
        id="agui-chat-agent",
        name="AG-UI Chat Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Answer in one or two conversational sentences.
Use everyday language.""",
    )

    analyst_agent = Agent(
        id="agui-analyst-agent",
        name="AG-UI Analyst Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Give three labeled points about the question.
Cover the evidence, a limitation and a next step.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="agui-multiple-os",
        description="Two independently addressable AG-UI interfaces.",
        agents=[chat_agent, analyst_agent],
        interfaces=[
            AGUI(agent=chat_agent, prefix="/chat"),
            AGUI(agent=analyst_agent, prefix="/analyst"),
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY on the server.")
    uvicorn.run(app(), host="127.0.0.1", port=7777)
