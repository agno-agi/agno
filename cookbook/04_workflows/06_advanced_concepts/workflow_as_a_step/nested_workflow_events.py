"""Trace the steps of a nested workflow by depth, workflow ID and run ID."""

from agno.run.workflow import (
    StepCompletedEvent,
    StepErrorEvent,
    StepStartedEvent,
    WorkflowCompletedEvent,
    WorkflowErrorEvent,
    WorkflowStartedEvent,
)
from agno.workflow import StepInput, StepOutput, Workflow


def headline(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(step_input.input).strip().title())


def preview(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Friday edition: {step_input.previous_step_content}")


edit = Workflow(name="Edit", steps=[headline])
newsletter = Workflow(name="Newsletter", steps=[edit, preview])


if __name__ == "__main__":
    events = newsletter.run("  a guide to maps  ", stream=True, stream_events=True)
    for event in events:
        if isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
        if isinstance(event, (WorkflowStartedEvent, WorkflowCompletedEvent)):
            print(event.nested_depth, event.event, event.workflow_name)
            print("Workflow:", event.workflow_id, "Run:", event.run_id)
            if isinstance(event, WorkflowCompletedEvent):
                print("Result:", event.content)
        elif isinstance(event, (StepStartedEvent, StepCompletedEvent)):
            print(event.nested_depth, event.event, event.step_name, event.step_id)
