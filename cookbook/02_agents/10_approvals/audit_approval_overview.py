"""Compare a blocking approval with an audit record."""

import time

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@approval(type="required")
@tool(requires_confirmation=True)
def publish_draft(title: str) -> str:
    """Preview publication of a draft without sending it anywhere."""
    return f"Simulated publication of {title}"


@approval(type="audit")
@tool(requires_confirmation=True)
def export_draft(title: str) -> str:
    """Preview a draft export without creating a file."""
    return f"Simulated export of {title}"


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[publish_draft, export_draft],
        instructions="""Use publish_draft for publication and export_draft for exports.
Report the result of each request.""",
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
    print("Before publication", record["approval_type"], record["status"])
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

    run = agent.run("Export the Workshop Notes draft.")
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The export did not reach review.")
    _previous, before = db.get_approvals(run_id=run.run_id, approval_type="audit")
    print("Audit records before confirmation", before)
    for request in run.active_requirements:
        if request.needs_confirmation:
            request.confirm()
    result = agent.continue_run(
        run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
    )
    result.raise_for_status()
    print(result.content)
    records, _ = db.get_approvals()
    for record in records:
        print(record["approval_type"], record["status"])
