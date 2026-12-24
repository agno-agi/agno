"""Read a cookbook from a public PDF URL."""

from agno.agent import Agent
from agno.media import File
from agno.models.anthropic import Claude

if __name__ == "__main__":
    agent = Agent(model=Claude(id="claude-sonnet-4-20250514"))

    agent.print_response(
        "Pick a recipe from the PDF and list its ingredients.",
        files=[
            File(
                url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
                mime_type="application/pdf",
            )
        ],
    )
