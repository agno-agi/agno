"""Combine parallel checks, a packing loop and a router to prepare a dispatch note."""

from agno.workflow import (
    Condition,
    Loop,
    Parallel,
    Router,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def pack(step_input: StepInput) -> StepOutput:
    remaining = int(str(step_input.previous_step_content or step_input.input))
    packed = min(remaining, 4)
    print(f"Pack {packed} items.")
    return StepOutput(content=str(remaining - packed))


def add_label(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Use a heavy parcel label.")


def pickup(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Ready for pickup.")


def shipping(step_input: StepInput) -> StepOutput:
    label = step_input.get_step_content("Label")
    return StepOutput(content=f"Call a courier. {label or ''}".strip())


def route(step_input: StepInput) -> str:
    # The loop output contains the final count. The first Pack step only covers one box.
    if step_input.get_step_content("Fill boxes") != "0":
        raise ValueError("Some items still need packing.")
    return "Pickup" if int(str(step_input.input)) <= 4 else "Ship"


workflow = Workflow(
    name="Dispatch plan",
    steps=[
        # Parallel takes separate branches. Its annotation currently expects lists.
        Parallel(
            Loop(  # type: ignore[arg-type]
                name="Fill boxes",
                steps=[Step(name="Pack", executor=pack)],
                end_condition=lambda outputs: outputs[-1].content == "0",
                max_iterations=3,
                forward_iteration_output=True,
            ),
            Condition(  # type: ignore[arg-type]
                name="Heavy order",
                evaluator=lambda step_input: int(str(step_input.input)) >= 8,
                steps=[Step(name="Label", executor=add_label)],
            ),
            name="Prepare order",
        ),
        Router(
            name="Choose delivery",
            # A selector can return a step name at runtime.
            selector=route,  # type: ignore[arg-type]
            choices=[
                Step(name="Pickup", executor=pickup),
                Step(name="Ship", executor=shipping),
            ],
        ),
    ],
)


if __name__ == "__main__":
    for quantity in ("3", "6", "10"):
        result = workflow.run(quantity)
        result.raise_for_status()
        print(quantity, result.content)
