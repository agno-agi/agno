"""Route a ticket by looking for the word urgent in the input."""

from agno.workflow import (
    CEL_AVAILABLE,
    Condition,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def urgent(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"On-call desk: {step_input.input}")


def standard(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Help desk: {step_input.input}")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Input Routing",
        steps=[
            Condition(
                name="Urgency",
                evaluator='input.contains("urgent")',
                steps=[Step(name="Urgent", executor=urgent)],
                else_steps=[Step(name="Standard", executor=standard)],
            ),
        ],
    )
    for ticket in ("An urgent login issue", "How do I change my email?"):
        print(ticket)
        result = workflow.run(ticket)
        result.raise_for_status()
        print(result.content)
