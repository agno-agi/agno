"""Stop an overbooked workshop before preparing badges. Try --seats 30 or --group."""

import argparse

from agno.workflow import Step, StepInput, StepOutput, Steps, Workflow


def check_capacity(step_input: StepInput) -> StepOutput:
    seats = int(str(step_input.input))
    guests = 24
    if guests > seats:
        return StepOutput(content=f"Need {guests - seats} more seats.", stop=True)
    return StepOutput(content=f"Room confirmed for {guests} guests.")


def prepare_badges(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Prepared the badge list.")


def finish_setup(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Workshop ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seats", type=int, default=20)
    parser.add_argument(
        "--group", action="store_true", help="Run the first two steps inside Steps."
    )
    args = parser.parse_args()

    capacity = Step(name="Capacity", executor=check_capacity)
    badges = Step(name="Badges", executor=prepare_badges)
    setup = Step(name="Finish", executor=finish_setup)
    if args.group:
        workflow = Workflow(
            name="Grouped setup",
            steps=[Steps(name="Registration", steps=[capacity, badges]), setup],
        )
    else:
        workflow = Workflow(name="Workshop setup", steps=[capacity, badges, setup])

    result = workflow.run(str(args.seats))
    for step in result.step_results or []:
        outputs = step if isinstance(step, list) else step.steps or [step]
        for item in outputs:
            print(item.step_name, item.content)
