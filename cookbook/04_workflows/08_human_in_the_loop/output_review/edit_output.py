"""Edit a draft in place and inspect the text received by the next step."""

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
                choice = input("[a]pprove, [e]dit or [r]eject? ").strip().lower()
                if choice == "a":
                    review.confirm()
                elif choice == "e":
                    text = input("Replacement email (blank cancels) ").strip()
                    if text:
                        review.edit(text)
                    else:
                        review.reject()
                else:
                    review.reject()
            result = workflow.continue_run(result)

        if not result.is_cancelled:
            result.raise_for_status()
        print(result.content)
