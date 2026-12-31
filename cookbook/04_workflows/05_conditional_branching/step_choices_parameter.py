"""Use step_choices to choose the editors for a release announcement."""

from agno.agent import Agent
from agno.workflow import Router, Step, StepInput, Workflow

researcher = Agent(
    name="Researcher",
    model="openai:gpt-6.1-terra",
    instructions="""\
Extract the change and its limitations from the release notes.
Use only the facts in the notes.
""",
)
writer = Agent(
    name="Writer",
    model="openai:gpt-6.1-terra",
    instructions="Write a two-sentence announcement from the supplied facts.",
)
reviewer = Agent(
    name="Reviewer",
    model="openai:gpt-6.1-terra",
    instructions="""\
Check that the announcement mentions CSV imports for contacts and the 5 MB limit.
Return just the corrected announcement.
""",
)


def choose_editors(step_input: StepInput, step_choices: list[Step]) -> list[Step]:
    # Agno has wrapped each agent in a named Step.
    editors = {step.name: step for step in step_choices}
    request = str(step_input.input)
    if request.startswith("Facts only"):
        selected = [editors["Researcher"]]
    elif request.startswith("Draft only"):
        selected = [editors["Writer"]]
    else:
        selected = step_choices
    print("Selected editors", [step.name for step in selected])
    return selected


workflow = Workflow(
    name="Release announcements",
    steps=[
        Router(
            name="Choose editors",
            selector=choose_editors,
            choices=[researcher, writer, reviewer],
        )
    ],
)

if __name__ == "__main__":
    workflow.print_response(
        "Full review. You can now import contacts from a CSV file up to 5 MB.",
        stream=True,
    )
