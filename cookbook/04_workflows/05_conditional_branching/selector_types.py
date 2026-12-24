"""Compare four ways to select steps while preparing a product label."""

from agno.workflow import Router, Step, StepInput, StepOutput, Steps, Workflow


def title(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Cedar pencil")


def price(step_input: StepInput) -> StepOutput:
    return StepOutput(content="$2.00")


def add_price(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"{step_input.previous_step_content} · $2.00")


def select_label(
    step_input: StepInput, step_choices: list
) -> str | Step | list[Step] | Steps:
    name, cost, combine, full_label = step_choices
    if step_input.input == "name":
        return "title"
    if step_input.input == "price":
        return cost
    if step_input.input == "list":
        return [name, combine]
    return full_label


workflow = Workflow(
    name="Product labels",
    steps=[
        Router(
            name="Choose a label",
            selector=select_label,
            choices=[title, price, add_price, [title, add_price]],
        )
    ],
)

if __name__ == "__main__":
    for mode in ("name", "price", "list", "group"):
        result = workflow.run(mode)
        result.raise_for_status()
        print(mode, result.content)
