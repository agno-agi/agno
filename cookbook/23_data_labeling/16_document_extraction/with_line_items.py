"""Extract a nested list of sub-objects from a PDF. Same shape used for
invoice line items, statement transactions, contract clauses - the most
common production extraction pattern.
"""

from typing import List, Optional

from agno.agent import Agent
from agno.media import File
from pydantic import BaseModel, Field


class Recipe(BaseModel):
    name: str = Field(..., description="Recipe name as printed")
    course: Optional[str] = Field(None, description="Appetizer, main, dessert, etc.")
    prep_time_minutes: Optional[int] = None


class RecipeBook(BaseModel):
    title: Optional[str] = None
    cuisine: Optional[str] = None
    recipes: List[Recipe] = Field(default_factory=list)


instructions = """\
Extract document metadata and every distinct recipe from the attached PDF.
Each recipe entry should reflect what the document actually shows; leave
fields null if not present. Do not invent recipes or paraphrase names.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=RecipeBook,
    )
    url = "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf"
    run = agent.run(
        "Extract the book metadata and every recipe.", files=[File(url=url)]
    )
    run.raise_for_status()
    if not isinstance(run.content, RecipeBook):
        raise ValueError("Expected a RecipeBook result.")
    print(url)
    print(run.content.model_dump_json(indent=2))
