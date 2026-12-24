"""Find named entities and locate their first occurrence in the original text."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Entity(BaseModel):
    text: str = Field(..., min_length=1, description="Exact substring from the input")
    label: Literal["PERSON", "ORG", "LOCATION", "DATE"] = Field(
        ..., description="Entity type"
    )


class Entities(BaseModel):
    entities: list[Entity]


instructions = """\
Find people, organizations, places and dates. Copy each name exactly, preserving case and punctuation.
Skip pronouns and generic references.
"""


def with_positions(text: str, entities: list[Entity]):
    """Locate each quoted substring. Ignore any quotation missing from the input."""
    for entity in entities:
        start = text.find(entity.text)
        if start >= 0:
            yield {
                "label": entity.label,
                "text": entity.text,
                "start": start,
                "end": start + len(entity.text),
            }


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Entities,
    )
    text = (
        "On March 3rd, Sarah Johnson left Acme Corp to join a startup based in "
        "Berlin called Lumen Labs."
    )
    run = agent.run(text)
    run.raise_for_status()
    if not isinstance(run.content, Entities):
        raise RuntimeError("Expected Entities output.")
    print(list(with_positions(text, run.content.entities)))
