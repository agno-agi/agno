"""Choose whether a failed check inside a condition pauses, skips or stops the run."""

from argparse import ArgumentParser
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import (
    Condition,
    HumanReview,
    OnError,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def report(step_input: StepInput) -> StepOutput:
    count = step_input.get_step_content("Seats")
    if count and str(count).isdigit():
        return StepOutput(content=f"Available seats: {count}")
    return StepOutput(content="Seat count unavailable.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--on-error", choices=["pause", "skip", "fail"], default="pause"
    )
    args = parser.parse_args()

    # The first lookup times out. A retry finds eight available seats.
    readings = iter((None, 8))

    def check_seats(step_input: StepInput) -> StepOutput:
        count = next(readings)
        if count is None:
            raise TimeoutError("Seat lookup timed out.")
        return StepOutput(content=str(count))

    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Workshop availability",
            db=db,
            steps=[
                Condition(
                    name="Check availability",
                    evaluator=lambda step_input: step_input.input == "in person",
                    steps=[Step(name="Seats", executor=check_seats, max_retries=0)],
                    human_review=HumanReview(on_error=OnError(args.on_error)),
                ),
                Step(name="Report", executor=report),
            ],
        )
        result = workflow.run("in person")
        if result.is_paused:
            for error in result.steps_with_errors:
                print(error.step_name, error.error_message)
                if input("Retry? [y/N] ").strip().lower() in {"y", "yes"}:
                    error.retry()
                else:
                    error.skip()
            result = workflow.continue_run(result)
        # Automatic skip keeps the failed Seats step inside a completed run.
        if args.on_error == "skip":
            for failure in result.failed_steps:
                print(failure.step_name, failure.error)
        result.raise_for_status(check_steps=args.on_error != "skip")
        print(result.content)
