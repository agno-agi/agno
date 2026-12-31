"""Choose a short reply or a sequence that calculates and formats a delivery estimate."""

from agno.workflow import Router, Step, StepInput, StepOutput, Steps, Workflow


def pickup(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Your order is ready for pickup.")


def estimate(step_input: StepInput) -> StepOutput:
    days = 1 if "express" in str(step_input.input).lower() else 3
    print("Estimated business days", days)
    return StepOutput(content=str(days))


def format_estimate(step_input: StepInput) -> StepOutput:
    days = step_input.previous_step_content
    unit = "day" if days == "1" else "days"
    return StepOutput(content=f"Your order will arrive in {days} business {unit}.")


def choose_delivery(step_input: StepInput, step_choices: list) -> Step | Steps:
    # The router wraps the nested list in a single Steps object.
    collect, deliver = step_choices
    if "pickup" in str(step_input.input).lower():
        return collect
    return deliver


workflow = Workflow(
    name="Order updates",
    steps=[
        Router(
            name="Choose delivery",
            selector=choose_delivery,
            choices=[pickup, [estimate, format_estimate]],
        )
    ],
)

if __name__ == "__main__":
    for method in ("Pickup", "Standard delivery", "Express delivery"):
        result = workflow.run(method)
        result.raise_for_status()
        print(method, result.content)
