"""Skip an optional badge list if nobody confirms before the deadline."""

import time
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, OnTimeout, Step, StepInput, StepOutput, Workflow


def badges(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Badges for {step_input.input}")


def report(step_input: StepInput) -> StepOutput:
    preview = step_input.get_step_content("Badges")
    return StepOutput(content=preview or "Registration complete without badges.")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Workshop registration",
            db=db,
            steps=[
                Step(
                    name="Badges",
                    executor=badges,
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Prepare badges?",
                        timeout=2,
                        on_timeout=OnTimeout.skip,
                    ),
                ),
                Step(name="Report", executor=report),
            ],
        )
        result = workflow.run("Mira and Luis")
        if result.is_paused:
            print("Waiting three seconds for a two-second deadline.")
            time.sleep(3)
            # Agno checks the deadline when the paused run resumes.
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
