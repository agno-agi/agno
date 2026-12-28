"""
AgentOS Custom File System
==========================

Supply a configured ``FileSystem`` when the application needs an explicit
namespace or custom limits instead of the managed ``filesystem=True`` defaults.

Prerequisites: OPENAI_API_KEY is needed only for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/custom_filesystem.py
Try: Connect Agno OS to http://localhost:7777 and open File System
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(
        id="filesystem-db",
        db_file="tmp/filesystem.db",
    )
    fs = FileSystem(db, namespace="agents/research-agent")
    filesystem_agent = Agent(
        id="filesystem-agent",
        name="File System Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=fs,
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
