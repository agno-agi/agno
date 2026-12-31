"""Compare the same ticket at two priorities using additional_data."""

from agno.workflow import (
    CEL_AVAILABLE,
    Condition,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def urgent(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Priority queue: {step_input.input}")


def standard(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Standard queue: {step_input.input}")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Priority Routing",
        steps=[
            Condition(
                name="Priority",
                evaluator="additional_data.priority > 5",
                steps=[Step(name="High", executor=urgent)],
                else_steps=[Step(name="Standard", executor=standard)],
            ),
        ],
    )
    for priority in (8, 2):
        print("Priority", priority)
        result = workflow.run(
            "Checkout is slow.", additional_data={"priority": priority}
        )
        result.raise_for_status()
        print(result.content)
