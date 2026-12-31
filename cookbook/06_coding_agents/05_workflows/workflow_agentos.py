"""Serve a three-step review workflow and its two coding agents.

The local agents inspect a temporary copy of the shipping project.
See README.md for setup and the expected results.
"""

import os
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Step, Workflow
from fastapi import FastAPI


def create_agent_os() -> AgentOS:
    temp = TemporaryDirectory()
    folder = temp.name
    workspace = Path(folder) / "project"
    shutil.copytree(
        Path(__file__).resolve().parents[1] / "data" / "sample_project", workspace
    )
    db = SqliteDb(db_file=f"{folder}/runs.db")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            db.close()
            temp.cleanup()

    engineer = ClaudeAgent(
        id="claude-engineer",
        name="Claude Engineer",
        description="Reads shipping.py and proposes test cases in text",
        model="claude-sonnet-5-5",
        cwd=str(workspace),
        system_prompt=f"Use Read to inspect files in {workspace}. Return proposed changes as text.",
        tools=["Read"],
        allowed_tools=["Read"],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
        db=db,
    )
    reviewer = CodexAgent(
        id="codex-reviewer",
        name="Codex Reviewer",
        description="Checks proposed cases against shipping.py without changing files",
        model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
        cwd=str(workspace),
        sandbox_mode="read-only",
        approval_mode="deny_all",
        reasoning_effort="low",
        db=db,
    )
    writer = Agent(
        id="writer",
        name="Writer",
        model="openai:gpt-6.1-terra",
        instructions="Summarize the proposed test and review in three short lines for a product manager.",
    )
    workflow = Workflow(
        id="build-and-review",
        name="Build and Review",
        steps=[
            Step(name="build", agent=engineer),
            Step(name="review", agent=reviewer),
            Step(name="summary", agent=writer),
        ],
        db=db,
    )

    return AgentOS(
        id="harness-workflows",
        agents=[engineer, reviewer],
        workflows=[workflow],
        telemetry=False,
        lifespan=lifespan,
    )


if __name__ == "__main__":
    agent_os = create_agent_os()
    agent_os.serve(app=agent_os.get_app(), host="127.0.0.1", reload=False)
