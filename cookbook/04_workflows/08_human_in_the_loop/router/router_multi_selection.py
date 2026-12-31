"""Select one or more text edits and apply them in the requested order."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import HumanReview, Router, Step, StepInput, StepOutput, Workflow


def uppercase(step_input: StepInput) -> StepOutput:
    text = str(step_input.previous_step_content or step_input.input)
    return StepOutput(content=text.upper())


def prefix(step_input: StepInput) -> StepOutput:
    text = str(step_input.previous_step_content or step_input.input)
    return StepOutput(content=f"Draft: {text}")


router = Router(
    name="Choose edits",
    choices=[
        Step(name="upper", executor=uppercase),
        Step(name="prefix", executor=prefix),
    ],
    human_review=HumanReview(requires_user_input=True, allow_multiple_selections=True),
)


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(name="Edit headline", steps=[router], db=db)
        result = workflow.run("New library hours")
        if result.is_paused:
            for review in result.steps_requiring_route:
                choices = review.available_choices or []
                print("Available edits:", ", ".join(choices))
                answer = input("Enter edits separated by commas: ")
                edits = [name.strip().lower() for name in answer.split(",")]
                if len(set(edits)) != len(edits) or any(
                    name not in choices for name in edits
                ):
                    raise SystemExit("Choose upper, prefix or both without repeats.")
                review.select_multiple(edits)
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
