"""Group three editing steps into a reusable checklist formatter."""

import asyncio
from argparse import ArgumentParser

from agno.workflow import Step, StepInput, StepOutput, Steps, Workflow


def split_tasks(step_input: StepInput) -> StepOutput:
    tasks = str(step_input.input).split(",")
    return StepOutput(content="\n".join(task.strip() for task in tasks if task.strip()))


def remove_duplicates(step_input: StepInput) -> StepOutput:
    tasks = str(step_input.previous_step_content).splitlines()
    return StepOutput(content="\n".join(dict.fromkeys(tasks)))


def format_checklist(step_input: StepInput) -> StepOutput:
    tasks = str(step_input.previous_step_content).splitlines()
    return StepOutput(content="\n".join(f"[ ] {task}" for task in tasks))


checklist = Steps(
    name="Prepare checklist",
    steps=[
        Step(name="Split tasks", executor=split_tasks),
        Step(name="Remove duplicates", executor=remove_duplicates),
        Step(name="Add checkboxes", executor=format_checklist),
    ],
)
workflow = Workflow(name="Release checklist", steps=[checklist])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Run the group asynchronously.",
    )
    tasks = "Review changes, Update docs, Review changes, Publish notes"
    if parser.parse_args().use_async:
        result = asyncio.run(workflow.arun(tasks))
    else:
        result = workflow.run(tasks)
    result.raise_for_status()
    print(result.content)
