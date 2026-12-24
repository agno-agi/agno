"""Check the host only for private workshops. Try --host Ada or --public."""

import argparse

from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow


def is_private(step_input: StepInput) -> bool:
    return isinstance(step_input.input, dict) and step_input.input["private"]


def check_host(step_input: StepInput) -> StepOutput:
    event = step_input.input
    if not isinstance(event, dict) or not event["host"]:
        return StepOutput(content="A private workshop needs a host.", stop=True)
    return StepOutput(content=f"Host: {event['host']}")


def prepare_invitation(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Invitation ready.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public", action="store_true", help="Skip the private workshop check."
    )
    parser.add_argument("--host", default="")
    args = parser.parse_args()

    workflow = Workflow(
        name="Workshop invitation",
        steps=[
            Condition(
                name="Private workshop",
                evaluator=is_private,
                steps=[Step(name="Host", executor=check_host)],
            ),
            Step(name="Invitation", executor=prepare_invitation),
        ],
    )

    result = workflow.run({"private": not args.public, "host": args.host.strip()})
    for step in result.step_results or []:
        outputs = step if isinstance(step, list) else step.steps or [step]
        for item in outputs:
            print(item.step_name, item.content)
