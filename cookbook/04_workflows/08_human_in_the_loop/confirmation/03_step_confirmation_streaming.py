"""Pause a streamed workflow before adding an optional line to a newsletter."""

from agno.db.sqlite import SqliteDb
from agno.run.workflow import (
    StepCompletedEvent,
    StepErrorEvent,
    StepPausedEvent,
    WorkflowCompletedEvent,
    WorkflowErrorEvent,
)
from agno.workflow import HumanReview, OnReject, Step, StepInput, StepOutput, Workflow


def draft(step_input: StepInput) -> StepOutput:
    return StepOutput(content="The map workshop starts at noon.")


def reminder(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Bring a compass.")


def preview(step_input: StepInput) -> StepOutput:
    text = step_input.get_step_content("Draft")
    extra = step_input.get_step_content("Reminder")
    return StepOutput(content=f"{text} {extra}" if extra else text)


def read_stream(workflow: Workflow, events):
    run_id = session_id = None
    for event in events:
        if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        if isinstance(event, (StepCompletedEvent, StepPausedEvent)):
            print(event.event, event.step_name)
            if isinstance(event, StepCompletedEvent) and event.step_name == "Draft":
                print(event.content)
        if isinstance(event, (StepPausedEvent, WorkflowCompletedEvent)):
            run_id, session_id = event.run_id, event.session_id
    saved = workflow.get_run_output(run_id, session_id=session_id) if run_id else None
    if not saved:
        raise RuntimeError("Could not load the streamed run.")
    return saved


if __name__ == "__main__":
    workflow = Workflow(
        name="Newsletter",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        steps=[
            Step(name="Draft", executor=draft),
            Step(
                name="Reminder",
                executor=reminder,
                human_review=HumanReview(
                    requires_confirmation=True,
                    confirmation_message="Add 'Bring a compass.' to the draft?",
                    on_reject=OnReject.skip,
                ),
            ),
            Step(name="Preview", executor=preview),
        ],
    )

    events = workflow.run("Prepare the newsletter.", stream=True, stream_events=True)
    result = read_stream(workflow, events)
    if result.is_paused:
        for review in result.steps_requiring_confirmation:
            print(review.confirmation_message)
            if input("Include it? [y/N] ").strip().lower() == "y":
                review.confirm()
            else:
                review.reject()
        resumed = workflow.continue_run(result, stream=True, stream_events=True)
        result = read_stream(workflow, resumed)

    result.raise_for_status()
    print(result.content)
