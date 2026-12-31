"""Nest a price calculation in a receipt workflow and follow the events at each level."""

from argparse import ArgumentParser

from agno.run.workflow import (
    StepCompletedEvent,
    StepErrorEvent,
    WorkflowCompletedEvent,
    WorkflowErrorEvent,
)
from agno.workflow import Step, StepInput, StepOutput, Workflow


def subtotal(step_input: StepInput) -> StepOutput:
    prices = [int(value) for value in str(step_input.input).split()]
    return StepOutput(content=str(sum(prices)))


def shipping(step_input: StepInput) -> StepOutput:
    amount = int(str(step_input.previous_step_content))
    return StepOutput(content=str(amount + 5))


def receipt(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Total including shipping: ${step_input.previous_step_content}"
    )


pricing = Workflow(name="Pricing", steps=[subtotal, shipping])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Let Workflow wrap the inner workflow in a step.",
    )
    options = parser.parse_args()
    first_step = (
        pricing if options.direct else Step(name="Calculate total", workflow=pricing)
    )
    checkout = Workflow(name="Checkout", steps=[first_step, receipt])
    for event in checkout.run("12 8", stream=True, stream_events=True):
        if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        if isinstance(event, (StepCompletedEvent, WorkflowCompletedEvent)):
            print(event.nested_depth, event.workflow_name, event.event, event.content)
