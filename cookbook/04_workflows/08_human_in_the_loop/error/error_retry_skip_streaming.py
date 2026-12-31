"""Follow a failed stock check through a pause and a streamed retry or skip."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.run.workflow import WorkflowErrorEvent
from agno.workflow import HumanReview, OnError, Step, StepInput, StepOutput, Workflow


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


def report(step_input: StepInput) -> StepOutput:
    check = step_input.get_step_output("Stock")
    if not check or not check.success or not check.content:
        return StepOutput(content="Stock count unavailable.")
    return StepOutput(content=f"Available: {check.content} notebooks.")


if __name__ == "__main__":
    # Simulate one failed lookup before a successful retry.
    readings = iter((None, 12))

    def read_stock(step_input: StepInput) -> StepOutput:
        count = next(readings)
        if count is None:
            raise TimeoutError("The stock check timed out.")
        return StepOutput(content=str(count))

    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Stock report",
            db=db,
            steps=[
                Step(
                    name="Stock",
                    executor=read_stock,
                    max_retries=0,
                    human_review=HumanReview(on_error=OnError.pause),
                ),
                Step(name="Report", executor=report),
            ],
        )
        events = workflow.run("Check notebook stock.", stream=True, stream_events=True)
        result = read_stream(workflow, events)
        if result.is_paused:
            for error in result.steps_with_errors:
                print(error.step_name, error.error_message)
                if input("Retry? [y/N] ").strip().lower() in {"y", "yes"}:
                    error.retry()
                else:
                    error.skip()
            resumed = workflow.continue_run(result, stream=True, stream_events=True)
            result = read_stream(workflow, resumed)
        result.raise_for_status()
        print(result.content)
