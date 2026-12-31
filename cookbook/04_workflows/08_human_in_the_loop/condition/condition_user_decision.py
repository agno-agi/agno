"""Let the reviewer choose a detailed ticket report or a shorter alternative."""

from argparse import ArgumentParser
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


def breakdown(step_input: StepInput) -> StepOutput:
    tickets = str(step_input.input).split()
    counts = [f"{topic}: {tickets.count(topic)}" for topic in sorted(set(tickets))]
    return StepOutput(content=", ".join(counts))


def total(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"{len(str(step_input.input).split())} tickets")


def report(step_input: StepInput) -> StepOutput:
    details = step_input.get_step_content("Breakdown") or step_input.get_step_content(
        "Total"
    )
    return StepOutput(content=f"Support report: {details or 'Analysis skipped.'}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--reject", choices=("else", "skip", "cancel"), default="else")
    parser.add_argument(
        "--no-else", action="store_true", help="Leave out the fallback step."
    )
    options = parser.parse_args()

    analysis = Condition(
        name="Report detail",
        steps=[Step(name="Breakdown", executor=breakdown)],
        else_steps=None if options.no_else else [Step(name="Total", executor=total)],
        human_review=HumanReview(
            requires_confirmation=True,
            confirmation_message="Break down the tickets by topic?",
            on_reject=OnReject(options.reject),
        ),
    )
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/tickets.db")) as db,
    ):
        workflow = Workflow(
            name="Support report",
            db=db,
            steps=[analysis, Step(name="Report", executor=report)],
        )
        result = workflow.run("login billing login shipping")
        if result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)

        if result.is_cancelled:
            print("Report cancelled.")
        else:
            result.raise_for_status()
            print(result.content)
