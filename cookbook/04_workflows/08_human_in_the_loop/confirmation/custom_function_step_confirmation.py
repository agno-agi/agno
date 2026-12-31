"""Use @pause on a custom step to ask before turning notes into a post."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import (
    Step,
    StepInput,
    StepOutput,
    Workflow,
    pause,
)


def gather(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Library book swap | Friday | 3 pm")


@pause(requires_confirmation=True, confirmation_message="Turn the notes into a post?")
def write_post(step_input: StepInput) -> StepOutput:
    event, day, time = str(step_input.previous_step_content).split(" | ")
    return StepOutput(content=f"{event} this {day} at {time}. Bring a book to share!")


def report(step_input: StepInput) -> StepOutput:
    post = step_input.get_step_output("Write")
    return StepOutput(
        content=post.content if post and post.content else "Kept the original notes."
    )


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Library post",
            db=db,
            steps=[
                Step(name="Notes", executor=gather),
                Step(name="Write", executor=write_post),
                Step(name="Report", executor=report),
            ],
        )
        result = workflow.run("Prepare a library post.")
        if result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Write the post? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
