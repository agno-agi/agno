"""
AgentOS File System
===================

Enable a durable filesystem with ``filesystem=True``. By default files
are scoped to the agent. AgentOS adds user scope only when user isolation is on.

Prerequisites: a local PostgreSQL instance, OPENAI_API_KEY for runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/27_filesystem/basic.py
Try: Connect Agno OS to http://localhost:7777 and open File System
"""

from os import getenv

from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.db.postgres import PostgresDb

    db = PostgresDb(
        id="agentos-knowledge-postgres",
        db_url=getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
    )

    filesystem_agent = Agent(
        id="filesystem-agent",
        name="File System Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=True,
        instructions="Keep durable working notes in your filesystem.",
    )

    agent_os = AgentOS(
        id="filesystem-os",
        description="AgentOS with a durable per-agent filesystem.",
        db=db,
        agents=[filesystem_agent],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
