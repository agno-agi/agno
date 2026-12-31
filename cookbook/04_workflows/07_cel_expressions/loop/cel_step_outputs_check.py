"""Stop when a named review step approves a draft."""

from agno.run import RunContext
from agno.run.workflow import StepCompletedEvent, StepErrorEvent, WorkflowErrorEvent
from agno.workflow import CEL_AVAILABLE, Loop, Step, StepInput, StepOutput, Workflow


def revise(step_input: StepInput, run_context: RunContext | None = None) -> StepOutput:
    state = run_context.session_state if run_context else None
    if state is None:
        raise ValueError("Expected a draft.")
    draft = state.get("draft", str(step_input.input))
    state["draft"] = draft.replace("[date]", "Friday")
    return StepOutput(content=draft)


def review(step_input: StepInput) -> StepOutput:
    draft = str(step_input.previous_step_content)
    return StepOutput(content="Missing date" if "[date]" in draft else "APPROVED")


def archive(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Review noted.")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Step Outputs Check Loop",
        steps=[
            Loop(
                name="Review draft",
                max_iterations=5,
                end_condition='step_outputs.Review.contains("APPROVED")',
                steps=[
                    Step(name="Revise", executor=revise),
                    Step(name="Review", executor=review),
                    Step(name="Archive", executor=archive),
                ],
            ),
        ],
    )
    events = workflow.run(
        "The workshop starts [date].", stream=True, stream_events=True
    )
    for event in events:
        if isinstance(event, StepCompletedEvent):
            print(event.step_name, event.content)
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
