"""Compare workflow, session and run metadata with a local report step."""

import asyncio

from agno.db.in_memory import InMemoryDb
from agno.session.workflow import WorkflowSession
from agno.workflow import Step, StepInput, StepOutput, Workflow


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Report for {step_input.input}")


if __name__ == "__main__":
    db = InMemoryDb()
    workflow = Workflow(
        id="reports",
        name="Reports",
        steps=[Step(name="Report", executor=report)],
        db=db,
        metadata={"tier": "free", "project": "catalog"},
    )
    db.upsert_session(
        WorkflowSession(
            session_id="returning",
            workflow_id="reports",
            metadata={"tier": "premium", "region": "north"},
        )
    )
    fresh = workflow.run("March", session_id="new")
    fresh.raise_for_status()
    print("Workflow defaults", fresh.metadata)
    saved = workflow.run("March", session_id="returning")
    saved.raise_for_status()
    print("Returning session", saved.metadata)
    custom = workflow.run(
        "April", session_id="returning", metadata={"tier": "enterprise"}
    )
    custom.raise_for_status()
    print("Run override", custom.metadata)
    latest = asyncio.run(
        workflow.arun("May", session_id="returning", metadata={"tier": "trial"})
    )
    latest.raise_for_status()
    print("Async override", latest.metadata)
