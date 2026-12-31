"""Cancel a streamed workflow after reviewing the outline and before drafting."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor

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
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--thread",
        action="store_true",
        help="Request cancellation from another thread.",
    )
    action.add_argument(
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

    drafted = False
    for event in workflow.run("Python", stream=True, stream_events=True):
        if isinstance(event, StepCompletedEvent):
            print(event.content)
            if event.step_name == "Draft":
                drafted = True
            if event.step_name == "Outline" and not options.finish:
                if not event.run_id:
                    raise RuntimeError("Cannot cancel without a run ID.")
                print("Requesting cancellation for", event.run_id)
                if options.thread:
                    # Wait for the request before asking the stream for the next step.
                    with ThreadPoolExecutor(max_workers=1) as worker:
                        request = worker.submit(workflow.cancel_run, event.run_id)
                        requested = request.result(timeout=5)
                else:
                    requested = workflow.cancel_run(event.run_id)
                if not requested:
                    print("The run is no longer available to cancel.")
        elif isinstance(event, WorkflowCancelledEvent):
            print("Cancelled before drafting.")
        elif isinstance(event, WorkflowCompletedEvent) and drafted:
            print("Draft complete.")
