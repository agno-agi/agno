"""Show who approved a draft when a paused run resumes."""

import time

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput
from agno.tools import tool


@approval(type="required")
@tool(requires_confirmation=True)
def publish_draft(title: str) -> str:
    """Preview a publication without posting anything."""
    return f"Simulated publication of {title}"


def show_reviewer(run_output: RunOutput) -> None:
    record = (run_output.metadata or {}).get("approval")
    if record:
        print("Reviewer", record["resolved_by"], "at", record["resolved_at"])


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[publish_draft],
        db=db,
        instructions="""Use the publish_draft tool for the request.
Report its result or explain why it did not run.""",
        post_hooks=[show_reviewer],
    )

    run = agent.run("Publish the Workshop Notes draft.")
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The model did not request the tool.")

    pending, count = db.get_approvals(run_id=run.run_id, status="pending")
    if count != 1:
        raise RuntimeError("Expected one pending approval for this run.")
    record = pending[0]
    if len(record["requirements"]) != 1:
        raise RuntimeError("Expected exactly one tool call for this review.")
    print("Draft", record["requirements"][0]["tool_execution"]["tool_args"])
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

    result = agent.continue_run(run_id=run.run_id, session_id=run.session_id)
    result.raise_for_status()
    print(result.content)
