"""Watch a batch loop pause for one decision, then stream the remaining steps."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.run.workflow import WorkflowErrorEvent
from agno.workflow import (
    HumanReview,
    Loop,
    OnReject,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def make_batch(step_input: StepInput) -> StepOutput:
    remaining = int(str(step_input.previous_step_content or step_input.input))
    count = min(remaining, 4)
    print(f"Batch of {count}")
    return StepOutput(content=str(remaining - count))


def report(step_input: StepInput) -> StepOutput:
    remaining = step_input.get_step_content("Batch items")
    if remaining is None:
        return StepOutput(content="Batching skipped.")
    return StepOutput(content=f"Items left: {remaining}")


def read_stream(workflow: Workflow, events):
    run_id = session_id = None
    for event in events:
        print(event.event, getattr(event, "step_name", ""))
        if isinstance(event, WorkflowErrorEvent):
            raise RuntimeError(event.error)
        run_id, session_id = event.run_id, event.session_id
    saved = workflow.get_run_output(run_id, session_id=session_id) if run_id else None
    if not saved:
        raise RuntimeError("Could not load the streamed run.")
    return saved


batches = Loop(
    name="Batch items",
    steps=[Step(name="Make batch", executor=make_batch)],
    max_iterations=5,
    forward_iteration_output=True,
    end_condition=lambda outputs: outputs[-1].content == "0",
    human_review=HumanReview(
        requires_confirmation=True,
        confirmation_message="Split the items into batches?",
        on_reject=OnReject.skip,
    ),
)


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/batches.db")) as db,
    ):
        workflow = Workflow(
            name="Batch planning",
            db=db,
            steps=[batches, Step(name="Report", executor=report)],
        )
        events = workflow.run("10", stream=True, stream_events=True)
        result = read_stream(workflow, events)
        if result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            resumed = workflow.continue_run(result, stream=True, stream_events=True)
            result = read_stream(workflow, resumed)
        result.raise_for_status()
        print(result.content)
