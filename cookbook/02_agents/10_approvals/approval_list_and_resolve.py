"""Review two pending drafts and prevent a second decision."""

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


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[publish_draft],
        db=db,
        instructions="""Use the publish_draft tool for the request.
Report its result or explain why it did not run.""",
    )

    reviews = []
    for title in ("Workshop Notes", "Rough Outline"):
        run = agent.run(f"Publish the draft called {title}.", session_id=title)
        if not run.is_paused:
            run.raise_for_status()
            raise RuntimeError("The draft did not reach review.")
        reviews.append(run)

    pending, count = db.get_approvals(status="pending")
    print("Pending", count)
    for request in pending:
        for requirement in request["requirements"]:
            print(request["id"], requirement["tool_execution"]["tool_args"])

    for run, status in zip(reviews, ("approved", "rejected")):
        # Match by run ID. The pending list can arrive in any order.
        records, count = db.get_approvals(run_id=run.run_id, status="pending")
        if count != 1:
            raise RuntimeError("Expected one draft for this review.")
        if len(records[0]["requirements"]) != 1:
            raise RuntimeError("Expected exactly one tool call per draft.")
        review_id = records[0]["id"]
        decision = db.update_approval(
            review_id,
            expected_status="pending",
            status=status,
            resolved_by="sam@example.com",
            resolved_at=int(time.time()),
        )
        if decision is None:
            raise RuntimeError("Could not resolve the draft.")

        # A late reviewer cannot change the decision using a stale status.
        late = db.update_approval(
            review_id, expected_status="pending", status="approved"
        )
        print(
            run.session_id, decision["status"], "Late change accepted", late is not None
        )
        result = agent.continue_run(run_id=run.run_id, session_id=run.session_id)
        result.raise_for_status()
        print(result.content)
