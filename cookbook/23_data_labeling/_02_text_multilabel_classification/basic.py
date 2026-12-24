"""Tag every aspect discussed in a restaurant review."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field

Aspect = Literal["food", "service", "value", "atmosphere", "cleanliness"]


class Tagging(BaseModel):
    tags: list[Aspect] = Field(
        ..., description="All aspects the reviewer commented on; empty if none"
    )


instructions = """\
Tag each aspect the reviewer discusses, whether they liked it or disliked it.
Leave out aspects they never mention.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Tagging,
    )
    samples = [
        "Pasta was excellent and our server was attentive. A bit pricey but worth it.",
        "Place was filthy. Floors sticky, bathroom unusable.",
        "Came for the vibes, stayed for the cocktails. The space is gorgeous.",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Tagging):
            raise ValueError("Expected a Tagging result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
