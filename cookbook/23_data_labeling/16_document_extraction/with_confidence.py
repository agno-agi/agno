"""Adds per-field confidence. Useful when input PDFs vary in quality (scans,
faxes, mixed languages) and downstream needs to route uncertain fields to
human review.
"""

from typing import Literal, Optional

from agno.agent import Agent
from agno.media import File
from pydantic import BaseModel

Confidence = Literal["high", "medium", "low"]


class ConfidentField(BaseModel):
    value: Optional[str] = None
    confidence: Confidence


class RecipeBook(BaseModel):
    title: ConfidentField
    cuisine: ConfidentField
    language: ConfidentField
    # Held as a string so per-field confidence applies cleanly to the count.
    recipe_count: ConfidentField


instructions = """\
Extract document metadata. For each field, report confidence:
- high   - explicit in the document
- medium - inferred from structure or context
- low    - guessed, partly obscured, or ambiguous

Be conservative. Mark unsure fields low.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=RecipeBook,
    )
    url = "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf"
    run = agent.run(
        "Extract metadata with field-level confidence.", files=[File(url=url)]
    )
    run.raise_for_status()
    if not isinstance(run.content, RecipeBook):
        raise ValueError("Expected a RecipeBook result.")
    print(url)
    print(run.content.model_dump_json(indent=2))
