"""Request a new draft with a scheduling note before previewing it."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, OnReject, Step, StepInput, StepOutput, Workflow


def draft(step_input: StepInput) -> StepOutput:
    note = (step_input.additional_data or {}).get("rejection_feedback")
    email = f"Hi team, our Friday standup has moved to {step_input.input}."
    if note:
        email += f"\n{note}"
    return StepOutput(content=email)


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
                        on_reject=OnReject.retry,
                        max_retries=3,
                    ),
                ),
                Step(name="Preview", executor=preview),
            ],
        )

        result = workflow.run("Monday at 10 am")
        while result.is_paused:
            for review in result.steps_requiring_output_review:
                print("Draft", review.retry_count + 1)
                print(
                    review.step_output.content
                    if review.step_output
                    else "No draft available."
                )
                if input("Approve this draft? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                elif (
                    review.max_retries is not None
                    and review.retry_count >= review.max_retries
                ):
                    review.reject()
                else:
                    review.reject(
                        feedback=input("Add a note to the next draft. ").strip()
                    )
            result = workflow.continue_run(result)

        if not result.is_cancelled:
            result.raise_for_status()
        print(result.content)
