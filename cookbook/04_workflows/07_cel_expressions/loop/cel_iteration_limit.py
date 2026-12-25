"""End a writing loop after two passes despite a higher iteration limit."""

from agno.run import RunContext
from agno.run.workflow import StepCompletedEvent, StepErrorEvent, WorkflowErrorEvent
from agno.workflow import CEL_AVAILABLE, Loop, Step, StepInput, StepOutput, Workflow


def write(step_input: StepInput, run_context: RunContext | None = None) -> StepOutput:
    state = run_context.session_state if run_context else None
    if state is None:
        raise ValueError("Expected a draft.")
    draft = state.get("draft", str(step_input.input))
    state["draft"] = draft.replace("very ", "", 1)
    return StepOutput(content=state["draft"])


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Iteration Limit Loop",
        steps=[
            Loop(
                name="Trim copy",
                max_iterations=10,
                end_condition="current_iteration >= 2",
                steps=[Step(name="Write", executor=write)],
            ),
        ],
    )
    events = workflow.run("A very very short story.", stream=True, stream_events=True)
    for event in events:
        if isinstance(event, StepCompletedEvent):
            print(event.step_name, event.content)
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
