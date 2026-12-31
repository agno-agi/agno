"""Route a support ticket using the previous step’s classification."""

from agno.workflow import (
    CEL_AVAILABLE,
    Condition,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def classify(step_input: StepInput) -> StepOutput:
    category = "TECHNICAL" if "API" in str(step_input.input) else "GENERAL"
    return StepOutput(content=category)


def technical(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Engineering queue: {step_input.input}")


def general(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Service desk: {step_input.input}")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Classify and Route",
        steps=[
            Step(name="Classify", executor=classify),
            Condition(
                name="Route",
                evaluator='previous_step_content.contains("TECHNICAL")',
                steps=[Step(name="Technical", executor=technical)],
                else_steps=[Step(name="General", executor=general)],
            ),
        ],
    )
    for ticket in ("API request failed", "What are your business hours?"):
        print(ticket)
        result = workflow.run(ticket)
        result.raise_for_status()
        print(result.content)
