"""Validate an incoming research request before building a brief."""

from agno.workflow import Step, StepInput, StepOutput, Workflow
from pydantic import BaseModel, Field


class ResearchTopic(BaseModel):
    topic: str
    focus_areas: list[str] = Field(min_length=1)
    target_audience: str
    sources_required: int = Field(default=3, ge=1)


def write_brief(step_input: StepInput) -> StepOutput:
    request: ResearchTopic = step_input.input
    return StepOutput(
        content=f"Research {request.topic} for {request.target_audience}. "
        f"Cover {', '.join(request.focus_areas)}. Find {request.sources_required} sources."
    )


if __name__ == "__main__":
    workflow = Workflow(
        name="Research desk",
        input_schema=ResearchTopic,
        steps=[Step(name="Write brief", executor=write_brief)],
    )

    request = {
        "topic": "home composting",
        "focus_areas": ["space", "cost"],
        "target_audience": "apartment renters",
    }
    print(workflow.run(input=request).content)

    # A malformed request is rejected before write_brief runs.
    try:
        workflow.run(input={**request, "sources_required": 0})
    except ValueError as error:
        print(f"Please correct the request: {error}")
