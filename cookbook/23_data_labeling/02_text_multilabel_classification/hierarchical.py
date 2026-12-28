"""Assign a topic and subtopic to each news item."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field

ParentTopic = Literal["sports", "politics", "tech", "business", "health"]


class HierarchicalTag(BaseModel):
    parent: ParentTopic
    child: str = Field(
        ...,
        description=(
            "Specific subtopic within the parent. Examples: "
            "sports -> football | basketball | tennis; "
            "tech -> ai | hardware | security; "
            "business -> markets | startups | regulation."
        ),
    )


class Tagging(BaseModel):
    tags: list[HierarchicalTag]


instructions = """\
Identify the topics the article covers and name a specific subtopic for each one.
Skip any subject mentioned only in passing.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Tagging,
    )
    samples = [
        "The Fed held rates steady as markets reacted to a surprise jobs report. "
        "Tech stocks led the rally, with AI chipmakers up 4 percent.",
        "Manchester United fired their head coach after a third consecutive loss. "
        "The board is reportedly courting a replacement from Spain.",
    ]
    for text in samples:
        run = agent.run(text)
        run.raise_for_status()
        if not isinstance(run.content, Tagging):
            raise ValueError("Expected a Tagging result.")
        print(text)
        print(run.content.model_dump_json(indent=2))
