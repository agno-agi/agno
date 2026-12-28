"""Choose a packing list, optionally number the items and select a print format."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import (
    Condition,
    HumanReview,
    Loop,
    OnReject,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def full_list(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"{step_input.input},snacks")


def essentials(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(step_input.input))


def number_item(step_input: StepInput) -> StepOutput:
    items = str(step_input.previous_step_content).split(",")
    for index, item in enumerate(items):
        if not item[0].isdigit():
            items[index] = f"{index + 1}. {item}"
            break
    return StepOutput(content=",".join(items))


def print_list(step_input: StepInput) -> StepOutput:
    items = str(step_input.previous_step_content).split(",")
    return StepOutput(content="Packing list\n" + "\n".join(items))


def one_line(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content="Pack " + str(step_input.previous_step_content).replace(",", ", ")
    )


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Day hike",
            db=db,
            steps=[
                Condition(
                    name="Supplies",
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Add snacks to the essentials?",
                        on_reject=OnReject.else_branch,
                    ),
                    steps=[Step(name="Full list", executor=full_list)],
                    else_steps=[Step(name="Essentials", executor=essentials)],
                ),
                Loop(
                    name="Number items",
                    steps=[Step(name="Number one item", executor=number_item)],
                    forward_iteration_output=True,
                    max_iterations=3,
                    end_condition=lambda outputs: all(
                        item[0].isdigit() for item in outputs[-1].content.split(",")
                    ),
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Number each item?",
                        on_reject=OnReject.skip,
                    ),
                ),
                Condition(
                    name="Format",
                    human_review=HumanReview(
                        requires_confirmation=True,
                        confirmation_message="Print one item per line?",
                        on_reject=OnReject.else_branch,
                    ),
                    steps=[Step(name="List", executor=print_list)],
                    else_steps=[Step(name="One line", executor=one_line)],
                ),
            ],
        )
        result = workflow.run("water,map")
        while result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
