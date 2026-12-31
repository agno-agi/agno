"""Choose whether to approve, retry or cancel a handoff between two agents."""

import argparse
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, OnReject, Step, Workflow

planner = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Plan a short community workshop in three numbered steps.
Include the reviewer's suggestions in the next draft.
""",
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Turn the approved plan into a friendly invitation.
Keep it under four sentences.
""",
)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--decision", choices=["approve", "retry", "cancel"], default="approve"
    )
    decision = parser.parse_args().decision
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Review a workshop plan",
            db=db,
            steps=[
                Step(
                    name="Plan",
                    agent=planner,
                    human_review=HumanReview(
                        requires_output_review=True,
                        on_reject=OnReject.cancel
                        if decision == "cancel"
                        else OnReject.retry,
                        max_retries=1,
                    ),
                ),
                Step(name="Invitation", agent=writer),
            ],
        )

        result = workflow.run("Plan a beginner bicycle repair workshop at the library.")
        while result.is_paused:
            for review in result.steps_requiring_output_review:
                print("Plan", review.retry_count + 1)
                print(
                    review.step_output.content
                    if review.step_output
                    else "No draft available."
                )
                if decision == "cancel":
                    review.reject()
                elif decision == "retry" and review.retry_count == 0:
                    review.reject(feedback="Include a hands-on tire repair exercise.")
                else:
                    review.confirm()
            result = workflow.continue_run(result)

        if not result.is_cancelled:
            result.raise_for_status()
        print(result.content)
