"""Review a deployment proposed by a team member."""

import time

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.team import Team
from agno.tools import tool


@approval(type="required")
@tool(requires_confirmation=True)
def deploy(app_name: str, version: str) -> str:
    """Preview a deployment without contacting a server."""
    return f"Simulated release of {app_name} {version}"


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    manager = Agent(
        name="Release Manager",
        model="openai:gpt-6.1-terra",
        tools=[deploy],
        instructions="Use the deploy tool to preview the release.",
    )
    team = Team(
        members=[manager],
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""Delegate deployment requests to the Release Manager.
Relay the outcome to the user.""",
    )

    run = team.run("Ask the release manager to deploy version 2.1 of the payments app.")
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The model did not request the tool.")

    pending, count = db.get_approvals(run_id=run.run_id, status="pending")
    if count != 1:
        raise RuntimeError("Expected one pending approval for this run.")
    record = pending[0]
    if len(record["requirements"]) != 1:
        raise RuntimeError("Expected exactly one tool call for this review.")
    print("Member request", record["requirements"][0]["tool_execution"]["tool_args"])
    decision = db.update_approval(
        record["id"],
        expected_status="pending",
        status="approved",
        resolved_by="sam@example.com",
        resolved_at=int(time.time()),
    )
    if decision is None:
        raise RuntimeError("Could not resolve the pending request.")
    print("Decision", decision["status"])

    result = team.continue_run(run_id=run.run_id, session_id=run.session_id)
    result.raise_for_status()
    print(result.content)
