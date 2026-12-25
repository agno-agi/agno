"""
AgentOS PostgreSQL File System
=============================

Supply a configured ``FileSystem`` backed by PostgreSQL with an explicit namespace.

Prerequisites: PostgreSQL (./cookbook/scripts/run_pgvector.sh), psycopg
Environment: OPENAI_API_KEY is needed only for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/27_filesystem/postgres_filesystem.py
Try: Connect Agno OS to http://localhost:7777 and open File System
"""

from agno.agent import Agent
from agno.fs import FileSystem
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.db.postgres import PostgresDb

    db = PostgresDb(
        id="filesystem-db",
        db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
    )

    filesystem_agent = Agent(
        id="filesystem-agent",
        name="File System Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=FileSystem(db, namespace="agents/research-agent"),
        instructions="Keep durable working notes in your filesystem.",
    )

    agent_os = AgentOS(
        id="filesystem-os",
        description="AgentOS with a durable PostgreSQL filesystem.",
        db=db,
        agents=[filesystem_agent],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
