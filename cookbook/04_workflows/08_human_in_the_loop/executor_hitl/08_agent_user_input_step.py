"""Supply a missing recipient before a tool prints a local payment preview."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent
from agno.run.requirement import RunRequirement
from agno.run.workflow import (
    StepErrorEvent,
    WorkflowErrorEvent,
)
from agno.tools import tool
from agno.workflow import (
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


@tool(requires_user_input=True, user_input_fields=["recipient"])
def preview_payment(amount: float, recipient: str, note: str) -> str:
    """Print a fictional payment preview without moving money."""
    print(f"Preview only: ${amount:.2f} for {recipient} ({note})")
    return "Preview ready. No payment sent."


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Summary: {step_input.previous_step_content}")


def read_stream(workflow: Workflow, events):
    run_id = session_id = None
    for event in events:
        print(event.event)
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        run_id, session_id = event.run_id, event.session_id
    result = workflow.get_run_output(run_id, session_id=session_id) if run_id else None
    if not result:
        raise RuntimeError("Could not load the streamed run.")
    return result


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        agent = Agent(
            name="Preview",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[preview_payment],
            instructions="""\
Use preview_payment once to prepare a local preview. No payment is sent.
""",
        )

        workflow = Workflow(
            name="Preview review",
            db=db,
            steps=[
                Step(name="Preview", agent=agent, max_retries=0),
                Step(name="Report", executor=report),
            ],
        )
        events = workflow.run("Preview $50 for lunch.", stream=True, stream_events=True)
        result = read_stream(workflow, events)
        if result.is_paused:
            if not result.step_requirements:
                raise RuntimeError("Missing review requirement.")
            active = result.step_requirements[-1]
            decisions = []
            for item in active.executor_requirements or []:
                request = (
                    RunRequirement.from_dict(item) if isinstance(item, dict) else item
                )
                if request.needs_user_input:
                    recipient = input("Fictional recipient (blank to cancel): ").strip()
                    if not recipient:
                        raise SystemExit("Preview cancelled.")
                    request.provide_user_input({"recipient": recipient})
                decisions.append(request)
            active.executor_requirements = decisions
            events = workflow.continue_run(result, stream=True, stream_events=True)
            result = read_stream(workflow, events)
        if result.is_paused:
            raise RuntimeError("Another review was requested. Stopping here.")
        result.raise_for_status()
        print(result.content)
