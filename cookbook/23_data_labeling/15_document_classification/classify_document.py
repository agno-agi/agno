"""Assign a single document-type label to a PDF. Use this as a coarse routing
step before a more specific extraction pipeline runs.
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


instructions = """\
Classify the attached PDF by document type. Use 'other' if it does not
fit any of the listed categories - do not force-fit. Base the decision
on the document's structure and content, not on a few keywords.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=Classification,
    )
    url = "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf"
    run = agent.run("Classify this document.", files=[File(url=url)])
    run.raise_for_status()
    if not isinstance(run.content, Classification):
        raise ValueError("Expected a Classification result.")
    print(url)
    print(run.content.model_dump_json(indent=2))
