"""Add a signature for large orders and choose pickup or home delivery."""

from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow


def require_signature(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Signature required.")


def pickup(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Collect your order at the counter.")


def delivery(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Expect your order tomorrow.")


def instructions(step_input: StepInput) -> StepOutput:
    signature = step_input.get_step_content("Signature") or ""
    return StepOutput(content=f"{step_input.previous_step_content} {signature}".strip())


workflow = Workflow(
    name="Delivery instructions",
    steps=[
        Condition(
            name="High value",
            evaluator=lambda step_input: int(str(step_input.input).split()[0]) >= 100,
            steps=[Step(name="Signature", executor=require_signature)],
        ),
        Condition(
            name="Fulfillment",
            evaluator=lambda step_input: "pickup" in str(step_input.input),
            steps=[Step(name="Pickup", executor=pickup)],
            else_steps=[Step(name="Delivery", executor=delivery)],
        ),
        Step(name="Instructions", executor=instructions),
    ],
)


if __name__ == "__main__":
    for order in ("150 pickup", "30 delivery"):
        result = workflow.run(order)
        result.raise_for_status()
        print(order, result.content)
