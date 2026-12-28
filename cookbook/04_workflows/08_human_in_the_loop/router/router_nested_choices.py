"""Choose one formatting step or a group of steps for a library bulletin."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import (
    HumanReview,
    Router,
    Step,
    StepInput,
    StepOutput,
    Steps,
    Workflow,
)


def headline(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(step_input.input).title())


def add_time(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"{step_input.previous_step_content} — Saturday at 10 am")


def add_location(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"{step_input.previous_step_content} in the reading room")


router = Router(
    name="Choose a format",
    choices=[
        Step(name="title", executor=headline),
        Steps(
            name="listing",
            steps=[
                Step(name="Headline", executor=headline),
                Step(name="Time", executor=add_time),
                Step(name="Location", executor=add_location),
            ],
        ),
    ],
    human_review=HumanReview(
        requires_user_input=True,
        user_input_message="Print the title alone or the full listing?",
    ),
)


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(name="Library events", steps=[router], db=db)
        result = workflow.run("family story hour")
        if result.is_paused:
            for review in result.steps_requiring_route:
                print(review.user_input_message)
                choices = review.available_choices or []
                choice = input(f"Choose {', '.join(choices)}: ").strip().lower()
                if choice not in choices:
                    raise SystemExit("Choose title or listing.")
                review.select(choice)
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
