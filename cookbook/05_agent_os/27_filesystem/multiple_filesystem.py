"""
Share a Local Store Across Agents
================================

Three agents share a local directory and namespace. A fourth keeps its
own records in a managed database store.

Prerequisites: OPENAI_API_KEY is needed only for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/27_filesystem/multiple_filesystem.py
Try: Connect Agno OS to http://localhost:7777 and open File System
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
        name="Researcher",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=fs,
        instructions="Save research notes in the shared store.",
    )
    filesystem_agent_2 = Agent(
        id="filesystem-agent-2",
        name="Research Editor",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=fs,
        instructions="Edit shared research notes for clarity.",
    )
    filesystem_agent_3 = Agent(
        id="filesystem-agent-3",
        name="Research Reviewer",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=fs,
        instructions="Record open questions beside the shared research notes.",
    )
    custom_filesystem_agent = Agent(
        id="custom-filesystem-agent",
        name="Custom File System Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=True,
        instructions="Keep durable working notes in your custom filesystem.",
    )
    agent_os = AgentOS(
        id="filesystem-os",
        description="A shared local store and a separate managed store.",
        db=db,
        agents=[
            filesystem_agent,
            filesystem_agent_2,
            filesystem_agent_3,
            custom_filesystem_agent,
        ],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
