"""Extract top-level metadata from a multipage PDF into a typed object.
The schema here is for a recipe book. Try extracting an invoice or a lab report with a different schema.
"""

from typing import Optional

from agno.agent import Agent
from agno.media import File
from pydantic import BaseModel, Field


class RecipeBook(BaseModel):
    title: Optional[str] = Field(None, description="Book or document title")
    cuisine: Optional[str] = Field(None, description="Cuisine or culinary tradition")
    language: Optional[str] = Field(None, description="Language of the document")
    recipe_count: Optional[int] = Field(
        None, description="Number of distinct recipes in the document"
    )


instructions = """\
Extract document-level metadata from the attached PDF. Use exactly what
the document shows. If a field is not present, leave it null.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=RecipeBook,
    )
    url = "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf"
    run = agent.run("Extract document metadata.", files=[File(url=url)])
    run.raise_for_status()
    if not isinstance(run.content, RecipeBook):
        raise ValueError("Expected a RecipeBook result.")
    print(url)
    print(run.content.model_dump_json(indent=2))
