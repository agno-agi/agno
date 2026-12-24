"""Label each product review as positive, negative or neutral."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Classification(BaseModel):
    label: Literal["positive", "negative", "neutral"] = Field(
        ..., description="The assigned sentiment label"
    )


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Classify each product review by its overall sentiment.
""",
        output_schema=Classification,
    )
    samples = [
        "I love this product, fantastic quality and fast shipping.",
        "Broken on arrival, total waste of money.",
        "It works as described, nothing special.",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Classification):
            raise ValueError("Expected a Classification result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
