"""Choose between short and detailed replies by position in step_choices."""

from agno.run.workflow import StepCompletedEvent, StepErrorEvent, WorkflowErrorEvent
from agno.workflow import CEL_AVAILABLE, Router, Step, StepInput, StepOutput, Workflow


def short_reply(step_input: StepInput) -> StepOutput:
    return StepOutput(content="The pilot starts Monday.")


def detailed_reply(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content="The pilot starts Monday with five stores and runs for two weeks."
    )


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Step Choices Router",
        steps=[
            Router(
                name="Reply length",
                selector='input.contains("quick") || input.contains("brief") ? step_choices[0] : step_choices[1]',
                choices=[
                    Step(name="Short", executor=short_reply),
                    Step(name="Detailed", executor=detailed_reply),
                ],
            ),
        ],
    )
    for request in ("Give a quick overview", "Explain the pilot in detail"):
        print(request)
        events = workflow.run(request, stream=True, stream_events=True)
        for event in events:
            if isinstance(event, StepCompletedEvent):
                print(event.step_name, event.content)
            elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
                raise RuntimeError(event.error)
