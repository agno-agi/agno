"""Choose one report from the routes offered by a paused workflow."""

from argparse import ArgumentParser
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.run.workflow import WorkflowErrorEvent
from agno.workflow import HumanReview, Router, Step, StepInput, StepOutput, Workflow


def total(step_input: StepInput) -> StepOutput:
    numbers = [int(n) for n in str(step_input.input).split()]
    return StepOutput(content=f"Total: {sum(numbers)} tickets.")


def peak(step_input: StepInput) -> StepOutput:
    numbers = [int(n) for n in str(step_input.input).split()]
    return StepOutput(content=f"Peak: {max(numbers)} tickets.")


router = Router(
    name="Choose a report",
    choices=[Step(name="total", executor=total), Step(name="peak", executor=peak)],
    human_review=HumanReview(
        requires_user_input=True, user_input_message="Which report do you need?"
    ),
)


def stream_to_choice(workflow: Workflow, counts: str):
    run_id = session_id = None
    for event in workflow.run(counts, stream=True, stream_events=True):
        print(event.event)
        if isinstance(event, WorkflowErrorEvent):
            raise RuntimeError(event.error)
        run_id, session_id = event.run_id, event.session_id
    result = workflow.get_run_output(run_id, session_id=session_id) if run_id else None
    if not result or not result.is_paused:
        raise RuntimeError("Could not load the paused report.")
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Stream events up to the choice."
    )
    options = parser.parse_args()
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(name="Ticket report", steps=[router], db=db)
        counts = "4 8 2 6 3"
        result = (
            stream_to_choice(workflow, counts)
            if options.stream
            else workflow.run(counts)
        )
        if result.is_paused:
            for review in result.steps_requiring_route:
                choices = review.available_choices or []
                print(review.user_input_message, ", ".join(choices))
                selection = input("Choose a report: ").strip().lower()
                if selection not in choices:
                    raise SystemExit("Choose total or peak.")
                review.select(selection)
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
