"""Resume an unanswered review after its five-second approval deadline."""

import time
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, OnTimeout, Step, StepInput, StepOutput, Workflow


def draft(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Join us for team lunch on {step_input.input}.")


def preview(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Email preview\n{step_input.previous_step_content}")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Approve an expired draft",
            db=db,
            steps=[
                Step(
                    name="Draft",
                    executor=draft,
                    human_review=HumanReview(
                        requires_output_review=True,
                        timeout=5,
                        on_timeout=OnTimeout.approve,
                    ),
                ),
                Step(name="Preview", executor=preview),
            ],
        )

        result = workflow.run("Thursday at noon")
        if result.is_paused:
            print("Waiting six seconds for a five-second review to expire.")
            time.sleep(6)
            # The workflow applies the timeout policy when we resume it.
            result = workflow.continue_run(result)

        result.raise_for_status()
        print(result.content)
