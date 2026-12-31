"""Read a cookbook from a public PDF URL."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import File
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(
        model=Gemini(id="gemini-3.7-flash"),
        db=InMemoryDb(),
        add_history_to_context=True,
    )

    response = agent.run(
        "Pick a recipe from the PDF and list its ingredients.",
        files=[
            File(
                url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
                mime_type="application/pdf",
            )
        ],
    )
    response.raise_for_status()
    print(response.content)

    response = agent.run(
        "Turn those ingredients into a shopping list grouped by grocery aisle."
    )
    response.raise_for_status()
    print(response.content)
