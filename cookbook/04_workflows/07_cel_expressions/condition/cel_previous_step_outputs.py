"""Check a named step’s result before adding a review to a draft."""

from agno.workflow import (
    CEL_AVAILABLE,
    Condition,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def research(step_input: StepInput) -> StepOutput:
    text = str(step_input.input)
    flag = "REVIEW_NEEDED" if "unverified" in text else "READY"
    return StepOutput(content=flag)


def draft(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Draft: {step_input.input}")


def review(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Check the source before sharing. {step_input.previous_step_content}"
    )


def ready(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Ready to share. {step_input.previous_step_content}")


if __name__ == "__main__":
    if not CEL_AVAILABLE:
        raise SystemExit("Install cel-python to run this example.")

    workflow = Workflow(
        name="CEL Previous Step Outputs Condition",
        steps=[
            Step(name="Research", executor=research),
            Step(name="Draft", executor=draft),
            Condition(
                name="Review gate",
                evaluator='previous_step_outputs.Research.contains("REVIEW_NEEDED")',
                steps=[Step(name="Review", executor=review)],
                else_steps=[Step(name="Ready", executor=ready)],
            ),
        ],
    )
    for topic in ("Confirmed opening hours", "An unverified launch date"):
        print(topic)
        result = workflow.run(topic)
        result.raise_for_status()
        print(result.content)
