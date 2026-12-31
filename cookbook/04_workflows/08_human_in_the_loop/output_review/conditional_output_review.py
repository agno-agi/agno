"""Review long planning emails and let drafts of 200 characters or fewer pass."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, OnReject, Step, StepInput, StepOutput, Workflow


def needs_review(step_output: StepOutput) -> bool:
    return len(str(step_output.content or "")) > 200


writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Write a planning email using the supplied dates and names.
Apply any reviewer feedback and return just the email.
""",
)


def preview(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Email preview\n{step_input.previous_step_content}")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Review long emails",
            db=db,
            steps=[
                Step(
                    name="Draft",
                    agent=writer,
                    human_review=HumanReview(
                        requires_output_review=needs_review,
                        on_reject=OnReject.retry,
                        max_retries=2,
                    ),
                ),
                Step(name="Preview", executor=preview),
            ],
        )

        result = workflow.run(
            "In about 100 words, invite the team to Q4 planning on Friday. "
            "Ask Ada to bring the budget and Sam to bring project assignments."
        )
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
                    review.reject(feedback=input("What should change? ").strip())
            result = workflow.continue_run(result)

        if not result.is_cancelled:
            result.raise_for_status()
        print(result.content)
