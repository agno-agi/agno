"""Ask before calculating a percentage change and finish the report either way."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, OnReject, Step, StepInput, StepOutput, Workflow


def read_counts(step_input: StepInput) -> StepOutput:
    return StepOutput(content={"last_week": 40, "this_week": 30})


def compare(step_input: StepInput) -> StepOutput:
    counts = step_input.previous_step_content
    if not isinstance(counts, dict):
        raise ValueError("Read the ticket counts before comparing them.")
    change = (counts["this_week"] - counts["last_week"]) / counts["last_week"]
    return StepOutput(content=f"Change in open tickets {change:+.0%}")


def report(step_input: StepInput) -> StepOutput:
    comparison = step_input.get_step_output("Compare")
    detail = (
        comparison.content
        if comparison and comparison.content
        else "Comparison skipped"
    )
    return StepOutput(content=f"Weekly support report\n{detail}")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Ticket report",
            db=db,
            steps=[
                Step(name="Read counts", executor=read_counts),
                Step(
                    name="Compare",
                    executor=compare,
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Calculate the weekly change?",
                        on_reject=OnReject.skip,
                    ),
                ),
                Step(name="Report", executor=report),
            ],
        )

        result = workflow.run("Prepare a weekly support report.")
        if result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)

        result.raise_for_status()
        print(result.content)
