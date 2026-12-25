"""Draft replies from ticket details in a local Claude service without tools."""

from pathlib import Path

import uvicorn
from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    workspace = Path("data/claude/workspace").resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    db = SqliteDb(db_file="data/claude/runs.db")
    agent = ClaudeAgent(
        id="support-agent",
        name="Support Assistant",
        model="claude-sonnet-5-5",
        db=db,
        cwd=str(workspace),
        tools=[],
        setting_sources=[],
        strict_mcp_config=True,
        permission_mode="dontAsk",
    )
    return AgentOS(agents=[agent], db=db).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
