"""Pass a Pydantic object directly to a workflow and read its fields in a step."""

from agno.agent import Agent
from agno.workflow import Step, StepInput, StepOutput, Workflow
from pydantic import BaseModel


class ResearchTopic(BaseModel):
    topic: str
    focus_areas: list[str]
    target_audience: str


def prepare_prompt(step_input: StepInput) -> StepOutput:
    request: ResearchTopic = step_input.input
    return StepOutput(
        content=f"Topic: {request.topic}\nAudience: {request.target_audience}\n"
        f"Focus: {', '.join(request.focus_areas)}"
    )


if __name__ == "__main__":
    planner = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Design a four-week series of posts for the given audience.
Suggest a title and one practical activity for each week.
""",
    )
    workflow = Workflow(
        name="Content planning",
        steps=[
            Step(name="Prepare brief", executor=prepare_prompt),
            Step(name="Plan posts", agent=planner),
        ],
    )

    request = ResearchTopic(
        topic="Home composting",
        focus_areas=["Choosing a bin", "Controlling odors"],
        target_audience="Apartment renters",
    )
    workflow.print_response(input=request, stream=True)
