"""
AgentOS Local File System
=========================

Supply a ``LocalFileSystem`` backend when durable agent files should live under
a real local directory instead of the AgentOS database.

Prerequisites: OPENAI_API_KEY is needed only for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/29_filesystem/local_filesystem.py
Try: Open http://127.0.0.1:7777/filesystem/namespaces
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.fs.local import LocalFileSystem
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(
        id="filesystem-db",
        db_file="tmp/filesystem.db",
    )

    fs = FileSystem(
        backend=LocalFileSystem(root="./tmp/agent-files"),
        namespace="research",
    )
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
