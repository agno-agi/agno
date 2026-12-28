"""Serve a Codex reviewer in a read-only sandbox."""

import os

import uvicorn
from _reviewers import SAMPLE_PROJECT
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    agent = CodexAgent(
        name="Codex Agent",
        model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
        cwd=str(SAMPLE_PROJECT),
        sandbox_mode="read-only",
        approval_mode="deny_all",
        reasoning_effort="low",
    )
    return AgentOS(
        agents=[agent],
        db=SqliteDb(db_file="tmp/codex_agent.db"),
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
