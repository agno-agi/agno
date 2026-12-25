"""Edit a draft until the latest result contains a completion marker."""

from agno.run import RunContext
from agno.run.workflow import StepCompletedEvent, StepErrorEvent, WorkflowErrorEvent
from agno.workflow import CEL_AVAILABLE, Loop, Step, StepInput, StepOutput, Workflow


def edit(step_input: StepInput, run_context: RunContext | None = None) -> StepOutput:
    state = run_context.session_state if run_context else None
    if state is None:
        raise ValueError("Expected a draft.")
    draft = state.get("draft", str(step_input.input))
    if "  " in draft:
        state["draft"] = " ".join(draft.split())
        return StepOutput(content=state["draft"])
    return StepOutput(content=f"{draft.rstrip('.')}. DONE")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Content Keyword Loop",
        steps=[
            Loop(
                name="Polish copy",
                max_iterations=5,
                end_condition='last_step_content.contains("DONE")',
                steps=[Step(name="Edit", executor=edit)],
            ),
        ],
    )
    events = workflow.run("The  library  opens Monday", stream=True, stream_events=True)
    for event in events:
        if isinstance(event, StepCompletedEvent):
            print(event.step_name, event.content)
        elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
            raise RuntimeError(event.error)
