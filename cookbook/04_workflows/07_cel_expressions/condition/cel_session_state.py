"""Count retries in one session and reset the counter after escalation."""

from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.run.workflow import StepCompletedEvent, StepErrorEvent, WorkflowErrorEvent
from agno.workflow import (
    CEL_AVAILABLE,
    Condition,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def increment(
    step_input: StepInput, run_context: RunContext | None = None
) -> StepOutput:
    state = run_context.session_state if run_context else None
    if state is None:
        raise ValueError("Expected a retry counter.")
    state["retry_count"] = state.get("retry_count", 0) + 1
    return StepOutput(content=f"Attempt {state['retry_count']}")


def retry(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Schedule another retry.")


def escalate(
    step_input: StepInput, run_context: RunContext | None = None
) -> StepOutput:
    if run_context is None or run_context.session_state is None:
        raise ValueError("Expected a retry counter.")
    run_context.session_state["retry_count"] = 0
    return StepOutput(content="Flag the ticket and reset the counter.")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Retry Logic",
        db=InMemoryDb(),
        session_state={"retry_count": 0},
        steps=[
            Step(name="Count", executor=increment),
            Condition(
                name="Retry limit",
                evaluator="session_state.retry_count <= 3",
                steps=[Step(name="Retry", executor=retry)],
                else_steps=[Step(name="Escalate", executor=escalate)],
            ),
        ],
    )
    for attempt in range(1, 6):
        print("Run", attempt)
        events = workflow.run(
            "Check a delayed import.",
            session_id="import-demo",
            stream=True,
            stream_events=True,
        )
        for event in events:
            if isinstance(event, StepCompletedEvent):
                print(event.step_name, event.content)
            elif isinstance(event, (StepErrorEvent, WorkflowErrorEvent)):
                raise RuntimeError(event.error)
