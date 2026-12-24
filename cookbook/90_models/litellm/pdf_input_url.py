"""Read a cookbook from a public PDF URL."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import File

if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    agent = Agent(
        model=LiteLLM(id="openai/gpt-6.1-terra", temperature=None, top_p=None),
        db=InMemoryDb(),
        add_history_to_context=True,
    )

    # Download once so the follow-up can reuse the PDF from chat history.
    source = File(url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf")
    content = source.get_content_bytes()
    if not content:
        raise RuntimeError("Could not download the sample PDF.")
    pdf = File(content=content, filename="ThaiRecipes.pdf", mime_type="application/pdf")

    recipe = agent.run(
        "Pick a recipe from the PDF and list its ingredients.",
        files=[pdf],
    )
    recipe.raise_for_status()
    print(recipe.content)

    shopping_list = agent.run(
        "Turn those ingredients into a shopping list grouped by grocery aisle."
    )
    shopping_list.raise_for_status()
    print(shopping_list.content)
