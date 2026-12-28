"""Edit a draft before approving a simulated delivery."""

import time

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@approval(type="required")
@tool(requires_confirmation=True)
def send_email(to: str, subject: str, body: str) -> str:
    """Preview the email that would be sent after approval."""
    return f"Simulated email to {to} — {subject}\n{body}"


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[send_email],
        db=db,
        instructions="""Use the send_email tool for the request.
Report its result or explain why it did not run.""",
    )

    run = agent.run(
        "Draft an email to dana@example.com saying the launch moved to Friday."
    )
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The model did not request the tool.")

    pending, count = db.get_approvals(run_id=run.run_id, status="pending")
    if count != 1:
        raise RuntimeError("Expected one pending approval for this run.")
    record = pending[0]
    if len(record["requirements"]) != 1:
        raise RuntimeError("Expected exactly one tool call for this review.")
    draft = record["requirements"][0]["tool_execution"]
    print("Original", draft["tool_args"])
    # The reviewer edits only the body of this call.
    edited = "The launch moved to Friday at 10 AM. Details to follow."
    decision = db.update_approval(
        record["id"],
        expected_status="pending",
        status="approved",
        resolved_by="sam@example.com",
        resolved_at=int(time.time()),
        resolution_data={"tool_args": {draft["tool_call_id"]: {"body": edited}}},
    )
    if decision is None:
        raise RuntimeError("Could not resolve the pending request.")
    print("Decision", decision["status"])

    result = agent.continue_run(run_id=run.run_id, session_id=run.session_id)
    result.raise_for_status()
    print(result.content)
    print(
        "Original body",
        decision["requirements"][0]["tool_execution"]["tool_args"]["body"],
    )
    print(
        "Approved body",
        decision["resolution_data"]["tool_args"][draft["tool_call_id"]]["body"],
    )
