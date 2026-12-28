"""Supply the missing recipient when reviewing a simulated payment."""

import time

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@approval(type="required")
@tool(requires_user_input=True, user_input_fields=["recipient"])
def send_money(amount: float, recipient: str, note: str) -> str:
    """Preview a payment with a reviewer-supplied recipient."""
    return f"Simulated payment of {amount} to {recipient} for {note}"


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[send_money],
        db=db,
        instructions="""Use the send_money tool for the request.
Report its result or explain why it did not run.""",
    )

    run = agent.run("Prepare a payment of 50 dollars for lunch.")
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The model did not request the tool.")

    pending, count = db.get_approvals(run_id=run.run_id, status="pending")
    if count != 1:
        raise RuntimeError("Expected one pending approval for this run.")
    record = pending[0]
    if len(record["requirements"]) != 1:
        raise RuntimeError("Expected exactly one tool call for this review.")
    print("Request", record["requirements"][0]["tool_execution"]["tool_args"])
    # A reviewer supplies the field the model could not fill.
    recipient = "Maya"
    decision = db.update_approval(
        record["id"],
        expected_status="pending",
        status="approved",
        resolved_by="sam@example.com",
        resolved_at=int(time.time()),
        resolution_data={"values": {"recipient": recipient}},
    )
    if decision is None:
        raise RuntimeError("Could not resolve the pending request.")
    print("Decision", decision["status"])

    result = agent.continue_run(run_id=run.run_id, session_id=run.session_id)
    result.raise_for_status()
    print(result.content)
