"""Approve a greeting step and watch the stream report StepContinued."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent
from agno.run.workflow import (
    StepContinuedEvent,
    StepErrorEvent,
    WorkflowErrorEvent,
)
from agno.workflow import (
    HumanReview,
    OnReject,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Summary: {step_input.previous_step_content}")


def read_stream(workflow: Workflow, events):
    run_id = session_id = None
    for event in events:
        if isinstance(event, StepContinuedEvent):
            print(event.event, event.step_name)
        else:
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
            name="Greeting",
            model="openai:gpt-6.1-terra",
            db=db,
            instructions="""\
Greet the reader in one sentence.
""",
        )

        workflow = Workflow(
            name="Greeting review",
            db=db,
            steps=[
                Step(
                    name="Greet",
                    agent=agent,
                    max_retries=0,
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Generate a greeting?",
                        on_reject=OnReject.cancel,
                    ),
                ),
                Step(name="Report", executor=report),
            ],
        )
        events = workflow.run(
            "Write a welcome message for a new volunteer.",
            stream=True,
            stream_events=True,
        )
        result = read_stream(workflow, events)
        if result.is_paused:
            if not result.step_requirements:
                raise RuntimeError("Missing review requirement.")
            active = result.step_requirements[-1]
            print(active.confirmation_message)
            if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                active.confirm()
            else:
                active.reject()
            events = workflow.continue_run(result, stream=True, stream_events=True)
            result = read_stream(workflow, events)
        if result.is_cancelled:
            print("Greeting cancelled.")
        else:
            result.raise_for_status()
            print(result.content)
