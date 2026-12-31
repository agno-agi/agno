"""Use a review team, a Python formatter and a writer in one release workflow."""

from agno.agent import Agent
from agno.team import Team
from agno.workflow import Step, StepInput, StepOutput, Workflow


def brief(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Changes for readers:\n{step_input.previous_step_content}"
    )


reviewer = Agent(
    name="Release reviewer",
    model="openai:gpt-6.1-terra",
    role="Separate customer-visible improvements from internal changes.",
)
review_team = Team(
    model="openai:gpt-6.1-terra",
    members=[reviewer],
    instructions="Delegate the review and return only changes that affect customers.",
)
writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Turn the review into one sentence for the release announcement.",
)
workflow = Workflow(
    name="Release announcement",
    steps=[
        Step(name="Review", team=review_team, max_retries=0),
        brief,
        Step(name="Write", agent=writer, max_retries=0),
    ],
)


if __name__ == "__main__":
    result = workflow.run("Add PDF export to reports. Rename an internal test helper.")
    result.raise_for_status()
    print(result.content)
