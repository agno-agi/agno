"""Read a cookbook from a public PDF URL."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import File

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    agent = Agent(
        model=LiteLLM(id="openai/gpt-5.6-luna"),
        db=InMemoryDb(),
        add_history_to_context=True,
    )

    agent.print_response(
        "Pick a recipe from the PDF and list its ingredients.",
        files=[
            File(
                url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
                mime_type="application/pdf",
            )
        ],
    )
    agent.print_response(
        "Turn those ingredients into a shopping list grouped by grocery aisle."
    )
