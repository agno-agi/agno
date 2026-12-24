"""Record the result of a simulated external print job."""

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@approval(type="audit")
@tool(external_execution=True)
def print_report(title: str) -> str:
    """Send the selected report to an external print queue."""
    raise RuntimeError("Only the print service can execute this request.")


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[print_report],
        db=db,
        instructions="""Use the print_report tool for the request.
Report its result or explain why it did not run.""",
    )

    run = agent.run("Print the workshop report.")
    if not run.is_paused:
        run.raise_for_status()
        raise RuntimeError("The model did not request the tool.")

    _previous, before = db.get_approvals(run_id=run.run_id, approval_type="audit")
    print("Audit records before review", before)
    for request in run.active_requirements:
        if request.needs_external_execution:
            request.set_external_execution_result("Simulated print job P-42 queued.")

    result = agent.continue_run(
        run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
    )
    result.raise_for_status()
    print(result.content)
    records, _ = db.get_approvals(run_id=run.run_id, approval_type="audit")
    for record in records:
        print("Audit decision", record["status"])
