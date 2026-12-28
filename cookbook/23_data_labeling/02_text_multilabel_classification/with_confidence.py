"""Report confidence separately for each restaurant tag."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field

Aspect = Literal["food", "service", "value", "atmosphere", "cleanliness"]


class Tag(BaseModel):
    aspect: Aspect
    confidence: Literal["high", "medium", "low"] = Field(
        ..., description="Confidence that the review actually addresses this aspect"
    )


class Tagging(BaseModel):
    tags: list[Tag]


instructions = """\
Identify each aspect the review discusses and give each tag its own confidence.
Use high for explicit statements, medium for hints and low for uncertain inferences.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Tagging,
    )
    samples = [
        "Pasta was excellent and the server brought refills without asking.",
        "Not sure I'd come back. Something was off.",
        "Cocktails were $22. The room is loud. Food was fine.",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Tagging):
            raise ValueError("Expected a Tagging result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
