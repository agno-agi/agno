"""Stop a badge run on the first missing name. Try --complete to finish the list."""

import argparse

from agno.workflow import Loop, Step, StepInput, StepOutput, Workflow


def check_name(step_input: StepInput) -> StepOutput:
    names = step_input.input
    if not isinstance(names, list):
        raise ValueError("Supply a list of names.")
    # Each successful iteration passes its next row number to the loop.
    index = int(step_input.previous_step_content or 0)
    if not names[index]:
        return StepOutput(content=f"Missing name on row {index + 1}.", stop=True)
    print(f"Checked row {index + 1}: {names[index]}")
    return StepOutput(content=str(index + 1))


def prepare_badges(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Badge list ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--complete", action="store_true", help="Fill the missing name."
    )
    args = parser.parse_args()
    guests = ["Ada", "Rae" if args.complete else "", "Sam"]

    workflow = Workflow(
        name="Workshop badges",
        steps=[
            Loop(
                name="Check names",
                steps=[Step(name="Name", executor=check_name)],
                forward_iteration_output=True,
                max_iterations=len(guests),
            ),
            Step(name="Badges", executor=prepare_badges),
        ],
    )
    result = workflow.run(guests)
    for step in result.step_results or []:
        if isinstance(step, list):
            for item in step:
                print(item.content)
        elif step.stop and step.steps:
            print(step.steps[-1].content)
        else:
            print(step.content)
