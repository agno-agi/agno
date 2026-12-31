"""Check a caller's repository access before reading or closing a sample issue."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.run import RunContext
from agno.tools import tool
from fastapi import FastAPI


def app() -> FastAPI:
    access = {"user-123": {"engineering/api"}}
    issues = {("engineering/api", 42): "Retry the June import."}

    def read_issue(run_context: RunContext, repo: str, number: int) -> str:
        """Read an open issue in a repository the caller can access."""
        if not run_context.user_id or repo not in access.get(
            run_context.user_id, set()
        ):
            return "Access denied"
        return issues.get((repo, number), "Open issue not found")

    @tool(requires_confirmation=True)
    def close_issue(run_context: RunContext, repo: str, number: int) -> str:
        """Remove an issue from the local list of open issues after confirmation."""
        if not run_context.user_id or repo not in access.get(
            run_context.user_id, set()
        ):
            return "Access denied"
        if issues.pop((repo, number), None) is None:
            return "Open issue not found"
        return "Closed"

    db = SqliteDb(db_file="issue_access.db")
    agent = Agent(
        id="issue-reviewer",
        model="openai:gpt-6.1-terra",
        tools=[read_issue, close_issue],
        db=db,
        instructions="Use the requested issue tool and report its result.",
    )
    return AgentOS(
        id="issue-demo",
        agents=[agent],
        db=db,
        user_isolation=True,
        authorization=Authorization(
            verification_keys=[environ["DEMO_SIGNING_KEY"]],
            algorithm="HS256",
            verify_audience=True,
            audience="issue-demo",
        ),
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
