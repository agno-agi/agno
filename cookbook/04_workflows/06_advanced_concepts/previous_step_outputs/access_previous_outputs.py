"""Read two earlier outputs by name and compare them with the complete history."""

from agno.workflow import Step, StepInput, StepOutput, Workflow


def attendance(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(len(str(step_input.input).splitlines())))


def vegetarian_meals(step_input: StepInput) -> StepOutput:
    orders = str(step_input.input).splitlines()
    count = sum(order.endswith("vegetarian") for order in orders)
    return StepOutput(content=str(count))


def order_lunch(step_input: StepInput) -> StepOutput:
    print(step_input.get_all_previous_content())
    guests = int(str(step_input.get_step_content("attendance")))
    vegetarian = int(str(step_input.get_step_content("Vegetarian")))
    return StepOutput(
        content=f"Order {vegetarian} vegetarian and {guests - vegetarian} standard lunches."
    )


workflow = Workflow(
    name="Lunch order",
    steps=[
        attendance,  # The function name becomes the lookup key.
        Step(name="Vegetarian", executor=vegetarian_meals),
        Step(name="Order", executor=order_lunch),
    ],
)


if __name__ == "__main__":
    result = workflow.run("Alex: vegetarian\nJay: standard\nSam: vegetarian")
    result.raise_for_status()
    print(result.content)
