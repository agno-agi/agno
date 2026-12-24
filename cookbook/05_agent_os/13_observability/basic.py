"""Record agent and model spans in SQLite and explore them under /traces."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(id="observability-basic-db", db_file="tmp/observability_basic.db")
    assistant = Agent(
        id="traced-assistant",
        name="Traced Assistant",
        model="openai:gpt-6.1-terra",
        instructions="Explain the requested concept in one sentence.",
    )
    agent_os = AgentOS(
        id="observability-basic-os",
        db=db,
        agents=[assistant],
        tracing=True,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
