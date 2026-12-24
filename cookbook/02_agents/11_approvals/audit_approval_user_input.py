"""Record a reviewer’s choice of account in an audit flow."""

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@approval(type="audit")
@tool(requires_user_input=True, user_input_fields=["account"])
def transfer_funds(amount: float, account: str) -> str:
    """Preview a transfer to the chosen account."""
    return f"Simulated transfer of {amount} to {account}"


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[transfer_funds],
        db=db,
        instructions="""Use the transfer_funds tool for the request.
Report its result or explain why it did not run.""",
    )

    run = agent.run("Prepare a transfer of 250 dollars to savings.")
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The model did not request the tool.")

    _previous, before = db.get_approvals(run_id=run.run_id, approval_type="audit")
    print("Audit records before review", before)
    for request in run.active_requirements:
        if request.needs_user_input:
            request.provide_user_input({"account": "savings-demo"})

    result = agent.continue_run(
        run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
    )
    result.raise_for_status()
    print(result.content)
    records, _ = db.get_approvals(run_id=run.run_id, approval_type="audit")
    for record in records:
        print("Audit decision", record["status"])
