"""Choose the detail and audience for a library report in two decisions."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import (
    Condition,
    HumanReview,
    OnReject,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def detailed(step_input: StepInput) -> StepOutput:
    counts = [int(n) for n in str(step_input.input).split()]
    return StepOutput(
        content=f"{sum(counts)} loans, with a peak of {max(counts)} in one day."
    )


def summary(step_input: StepInput) -> StepOutput:
    total = sum(int(n) for n in str(step_input.input).split())
    return StepOutput(content=f"{total} loans.")


def bulletin(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Library bulletin — This week we recorded {step_input.previous_step_content}"
    )


def notes(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Staff notes — {step_input.previous_step_content}")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Library report",
            db=db,
            steps=[
                Condition(
                    name="Detail",
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Include the busiest day’s count?",
                        on_reject=OnReject.else_branch,
                    ),
                    steps=[Step(name="Detailed", executor=detailed)],
                    else_steps=[Step(name="Summary", executor=summary)],
                ),
                Condition(
                    name="Audience",
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Format for the public bulletin instead of staff notes?",
                        on_reject=OnReject.else_branch,
                    ),
                    steps=[Step(name="Bulletin", executor=bulletin)],
                    else_steps=[Step(name="Notes", executor=notes)],
                ),
            ],
        )
        result = workflow.run("12 8 10")
        while result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
