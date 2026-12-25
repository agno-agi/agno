"""Carry a growing reading list through a loop inside a newsletter workflow."""

from agno.workflow import Loop, Step, StepInput, StepOutput, Workflow

titles = ["Making maps", "Reading a compass", "Planning a walk"]


def add_title(step_input: StepInput) -> StepOutput:
    selected = step_input.previous_step_content or []
    title = titles[len(selected)]
    print("Adding:", title)
    return StepOutput(content=[*selected, title])


def enough_titles(outputs: list[StepOutput]) -> bool:
    selected = outputs[-1].content
    return isinstance(selected, list) and len(selected) >= 2


def announce(step_input: StepInput) -> StepOutput:
    selected = step_input.previous_step_content
    if not isinstance(selected, list):
        raise ValueError("The reading list is missing.")
    reading = ", ".join(selected)
    return StepOutput(content=f"Read before Friday: {reading}")


selection = Workflow(
    name="Pick readings",
    steps=[
        Loop(
            name="Build list",
            steps=[add_title],
            forward_iteration_output=True,
            end_condition=enough_titles,
            max_iterations=len(titles),
        ),
    ],
)
newsletter = Workflow(
    name="Newsletter",
    steps=[Step(name="Select readings", workflow=selection), announce],
)


if __name__ == "__main__":
    result = newsletter.run("Prepare a short reading list.")
    result.raise_for_status()
    print(result.content)
