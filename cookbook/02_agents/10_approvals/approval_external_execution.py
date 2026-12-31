"""Resume an approval with a result from a simulated deployment."""

import time

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@approval(type="required")
@tool(external_execution=True)
def deploy(service: str, version: str) -> str:
    """Request deployment from an external release system."""
    raise RuntimeError("The release system executes this request externally.")


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[deploy],
        db=db,
        instructions="""Use the deploy tool for the request.
Report its result or explain why it did not run.""",
    )

    run = agent.run("Deploy version 2.1 of the sample app to staging.")
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The model did not request the tool.")

    pending, count = db.get_approvals(run_id=run.run_id, status="pending")
    if count != 1:
        raise RuntimeError("Expected one pending approval for this run.")
    record = pending[0]
    if len(record["requirements"]) != 1:
        raise RuntimeError("Expected exactly one tool call for this review.")
    request = record["requirements"][0]["tool_execution"]
    print("Release request", request["tool_args"])
    # A real release system would return the outcome here.
    receipt = "Simulated release complete in staging. Reference R-17."
    decision = db.update_approval(
        record["id"],
        expected_status="pending",
        status="approved",
        resolved_by="sam@example.com",
        resolved_at=int(time.time()),
        resolution_data={"result": receipt},
    )
    if decision is None:
        raise RuntimeError("Could not resolve the pending request.")
    print("Decision", decision["status"])

    result = agent.continue_run(run_id=run.run_id, session_id=run.session_id)
    result.raise_for_status()
    print(result.content)
