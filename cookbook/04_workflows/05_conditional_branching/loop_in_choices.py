"""Route a writing request to a quick reply, a first draft or two editing passes."""

from agno.agent import Agent
from agno.workflow import Loop, Router, Step, StepInput, StepOutput, Workflow


def quick_reply(step_input: StepInput) -> StepOutput:
    return StepOutput(content="The library reopens on Saturday at 10 am.")


writer = Agent(
    name="Writer",
    model="openai:gpt-6.1-terra",
    instructions="Draft a notice for library visitors using the supplied details.",
)
editor = Agent(
    name="Editor",
    model="openai:gpt-6.1-terra",
    instructions="""\
Shorten the previous notice while keeping the time and date.
Lead with the reopening. Return only the revised text.
""",
)
edits = Loop(
    name="Edit the notice",
    steps=[Step(name="Shorten", agent=editor)],
    max_iterations=2,
    forward_iteration_output=True,
)


def choose_passes(step_input: StepInput, step_choices: list) -> list[Step | Loop]:
    quick, draft, revise = step_choices
    request = str(step_input.input)
    if request.startswith("Quick"):
        return [quick]
    if request.startswith("Polish"):
        return [draft, revise]
    return [draft]


workflow = Workflow(
    name="Library notices",
    steps=[
        Router(
            name="Choose writing steps",
            selector=choose_passes,
            choices=[quick_reply, writer, edits],
        )
    ],
)

if __name__ == "__main__":
    workflow.print_response(
        "Polish a notice. The library reopens on Saturday at 10 am after renovations.",
        stream=True,
    )
