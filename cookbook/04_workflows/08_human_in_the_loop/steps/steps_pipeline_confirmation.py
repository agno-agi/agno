"""Ask once before running a whole group of steps on sample survey responses."""

from argparse import ArgumentParser
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.run.workflow import StepPausedEvent, WorkflowErrorEvent
from agno.workflow import (
    HumanReview,
    OnReject,
    Step,
    StepInput,
    StepOutput,
    Steps,
    Workflow,
)


def normalize(step_input: StepInput) -> StepOutput:
    answers = str(step_input.input).lower().split()
    return StepOutput(content=" ".join(answers))


def tally(step_input: StepInput) -> StepOutput:
    answers = str(step_input.previous_step_content).split()
    return StepOutput(content=f"{answers.count('yes')} of {len(answers)} voted yes.")


def report(step_input: StepInput) -> StepOutput:
    totals = step_input.get_step_content("Tally")
    return StepOutput(content=totals or "Survey received. Analysis skipped.")


analysis = Steps(
    name="Analyze survey",
    steps=[
        Step(name="Normalize", executor=normalize),
        Step(name="Tally", executor=tally),
    ],
    human_review=HumanReview(
        requires_confirmation=True,
        confirmation_message="Normalize and count the survey responses?",
        on_reject=OnReject.skip,
    ),
)


def stream_to_review(workflow: Workflow, answers: str):
    paused = None
    for event in workflow.run(answers, stream=True, stream_events=True):
        if isinstance(event, WorkflowErrorEvent):
            raise RuntimeError(event.error)
        if isinstance(event, StepPausedEvent):
            print("Paused at", event.step_name)
            paused = event
    if paused is None or not paused.run_id:
        raise RuntimeError("The workflow did not pause for review.")
    result = workflow.get_run_output(paused.run_id, session_id=paused.session_id)
    if result is None or not result.is_paused:
        raise RuntimeError("Could not load the paused survey.")
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Stream events up to the review."
    )
    options = parser.parse_args()
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/survey.db")) as db,
    ):
        workflow = Workflow(
            name="Survey report",
            db=db,
            steps=[analysis, Step(name="Report", executor=report)],
        )
        answers = "YES no Yes yes"
        result = (
            stream_to_review(workflow, answers)
            if options.stream
            else workflow.run(answers)
        )
        if result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)

        result.raise_for_status()
        print(result.content)
