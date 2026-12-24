"""Cancel a streamed workflow after reviewing the outline and before drafting."""

from argparse import ArgumentParser

from agno.run.workflow import (
    StepCompletedEvent,
    WorkflowCancelledEvent,
    WorkflowCompletedEvent,
)
from agno.workflow import Step, StepInput, StepOutput, Workflow


def outline(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Outline: introduce {step_input.input}, then suggest a first project."
    )


def draft(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Start learning {step_input.input} by building a shopping list."
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--continue", dest="finish", action="store_true", help="Allow the draft to run."
    )
    options = parser.parse_args()
    workflow = Workflow(
        name="Tutorial",
        steps=[
            Step(name="Outline", executor=outline),
            Step(name="Draft", executor=draft),
        ],
    )

    for event in workflow.run("Python", stream=True, stream_events=True):
        if isinstance(event, StepCompletedEvent):
            print(event.content)
            if event.step_name == "Outline" and not options.finish:
                print("Requesting cancellation for", event.run_id)
                workflow.cancel_run(event.run_id)
        elif isinstance(event, WorkflowCancelledEvent):
            print("Cancelled before drafting.")
        elif isinstance(event, WorkflowCompletedEvent) and options.finish:
            print("Draft complete.")
