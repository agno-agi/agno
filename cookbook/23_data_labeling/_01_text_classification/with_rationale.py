"""Explain a sentiment label with evidence from the review."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Classification(BaseModel):
    label: Literal["positive", "negative", "neutral"] = Field(
        ..., description="The assigned sentiment label"
    )
    rationale: str = Field(
        ..., description="One sentence explaining why this label was chosen"
    )


instructions = """\
Classify the sentiment and explain the label in one sentence.
Use specific words from the review as evidence.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Classification,
    )
    samples = [
        "Shipping was fast but the product itself fell apart in a week.",
        "Better than expected, will buy again.",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Classification):
            raise ValueError("Expected a Classification result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
