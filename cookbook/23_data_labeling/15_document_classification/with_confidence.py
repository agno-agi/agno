"""Adds confidence so downstream routing can treat low-confidence documents
differently (escalate, retry, or send to human review).
"""

from typing import Literal

from agno.agent import Agent
from agno.media import File
from pydantic import BaseModel, Field


class Classification(BaseModel):
    label: Literal[
        "invoice",
        "receipt",
        "contract",
        "spec_sheet",
        "report",
        "recipe",
        "other",
    ] = Field(..., description="Document type")
    confidence: Literal["high", "medium", "low"] = Field(
        ..., description="Confidence in the label"
    )


instructions = """\
Classify the attached PDF and report confidence:
- high   - document is unambiguously of this type (clear structure, headings)
- medium - mostly clear but with mixed signals (e.g. a contract that
           includes an embedded invoice)
- low    - could fit several categories; pick the closest and flag low
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=Classification,
    )
    url = "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf"
    run = agent.run("Classify this document with confidence.", files=[File(url=url)])
    run.raise_for_status()
    if not isinstance(run.content, Classification):
        raise ValueError("Expected a Classification result.")
    print(url)
    print(run.content.model_dump_json(indent=2))
