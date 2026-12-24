"""Report confidence alongside each sentiment label."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Classification(BaseModel):
    label: Literal["positive", "negative", "neutral"] = Field(
        ..., description="The assigned sentiment label"
    )
    confidence: Literal["high", "medium", "low"] = Field(
        ..., description="Self-reported confidence in the label"
    )


instructions = """\
Classify the review by sentiment and report your confidence.
Use high for clear opinions, medium for mixed signals and low for sarcasm or ambiguity.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Classification,
    )
    samples = [
        "Best purchase of my life, life-changing!",
        "It's fine I guess.",
        "Yeah right, this thing is 'amazing'.",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Classification):
            raise ValueError("Expected a Classification result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
