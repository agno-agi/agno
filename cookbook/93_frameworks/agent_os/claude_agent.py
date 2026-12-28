"""Serve a Claude Code reviewer with only the Read tool."""

import uvicorn
from _reviewers import claude_reviewer
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    return AgentOS(
        agents=[claude_reviewer()],
        tracing=True,
        db=SqliteDb(db_file="tmp/claude_agent.db"),
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
