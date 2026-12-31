"""Require two successful passes before stopping a review loop."""

from agno.run.workflow import StepCompletedEvent, StepErrorEvent, WorkflowErrorEvent
from agno.workflow import CEL_AVAILABLE, Loop, Step, StepInput, StepOutput, Workflow


def count_words(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"{len(str(step_input.input).split())} words")


def review(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Reviewing {step_input.previous_step_content}")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Compound Exit Loop",
        steps=[
            Loop(
                name="Word count",
                max_iterations=5,
                end_condition="all_success && current_iteration >= 2",
                steps=[
                    Step(name="Count", executor=count_words),
                    Step(name="Review", executor=review),
                ],
            ),
        ],
    )
    events = workflow.run("The library closes at six.", stream=True, stream_events=True)
    for event in events:
        if isinstance(event, StepCompletedEvent):
            print(event.step_name, event.content)
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
