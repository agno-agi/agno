"""Refine an announcement one revision at a time with reviewer feedback."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, Loop, OnReject, Step, Workflow

editor = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Rewrite the announcement in fewer words. Preserve the time and place.
Apply the reviewer's feedback. Return only the revised announcement.
""",
)


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Edit a workshop announcement",
            db=db,
            steps=[
                Loop(
                    name="Revisions",
                    steps=[Step(name="Edit", agent=editor)],
                    max_iterations=5,
                    forward_iteration_output=True,
                    human_review=HumanReview(
                        requires_iteration_review=True,
                        iteration_review_message="Review the revision.",
                        on_reject=OnReject.retry,
                    ),
                )
            ],
        )

        result = workflow.run(
            "We would like to remind everyone that this Friday's workshop will take place "
            "in the library at 10 am. Please bring your laptop with you."
        )
        while result.is_paused:
            for review in result.steps_requiring_output_review:
                print("Latest revision")
                print(
                    review.step_output.content
                    if review.step_output
                    else "No draft available."
                )
                if input("Approve this draft? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject(feedback=input("What should change? ").strip())
            result = workflow.continue_run(result)

        if not result.is_cancelled:
            result.raise_for_status()
        print("Final revision", result.content)
