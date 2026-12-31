"""Approve a draft to preview it or reject it to cancel the workflow."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, OnReject, Step, StepInput, StepOutput, Workflow


def draft(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Hi team, our Friday standup has moved to {step_input.input}."
    )


def preview(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Email preview\n{step_input.previous_step_content}")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Review a schedule change",
            db=db,
            steps=[
                Step(
                    name="Draft",
                    executor=draft,
                    human_review=HumanReview(
                        requires_output_review=True,
                        on_reject=OnReject.cancel,
                    ),
                ),
                Step(name="Preview", executor=preview),
            ],
        )

        result = workflow.run("Monday at 10 am")
        if result.is_paused:
            for review in result.steps_requiring_output_review:
                print(
                    review.step_output.content
                    if review.step_output
                    else "No draft available."
                )
                if input("Approve this draft? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)

        if not result.is_cancelled:
            result.raise_for_status()
        print(result.content)
