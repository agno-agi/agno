"""Check the room and equipment together. Try --projector to prepare the workshop."""

import argparse

from agno.workflow import Parallel, Step, StepInput, StepOutput, Workflow


def check_room(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Room available.")


def check_equipment(step_input: StepInput) -> StepOutput:
    if step_input.input != "projector":
        return StepOutput(content="Projector missing.", stop=True)
    return StepOutput(content="Projector available.")


def prepare_workshop(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Workshop ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--projector", action="store_true", help="Include a projector in the room."
    )
    args = parser.parse_args()

    workflow = Workflow(
        name="Workshop equipment",
        steps=[
            Parallel(
                Step(name="Room", executor=check_room),
                Step(name="Equipment", executor=check_equipment),
                name="Resources",
            ),
            Step(name="Workshop", executor=prepare_workshop),
        ],
    )

    # Both checks can run. A stop prevents the subsequent preparation step.
    result = workflow.run("projector" if args.projector else "whiteboard")
    for step in result.step_results or []:
        outputs = step if isinstance(step, list) else step.steps or [step]
        for item in outputs:
            print(item.step_name, item.content)
