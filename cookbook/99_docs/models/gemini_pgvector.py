"""Retrieve a recipe from a PDF indexed with Gemini embeddings and PgVector."""

from os import environ

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.embedder.google import GeminiEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.google import Gemini
    from agno.vectordb.pgvector import PgVector

    recipes = PgVector(
        db_url=environ["COOKBOOK_DB_URL"],
        schema="gemini_demo",
        table_name="thai_recipes",
        embedder=GeminiEmbedder(),
    )
    knowledge = Knowledge(vector_db=recipes)
    knowledge.insert(
        url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
        skip_if_exists=True,
    )
    if recipes.get_count() == 0:
        raise RuntimeError(
            "No recipes indexed. Check the PDF and Gemini embedding access."
        )

    agent = Agent(
        model=Gemini(id="gemini-3.7-flash"),
        knowledge=knowledge,
        add_knowledge_to_context=True,
        search_knowledge=False,
        instructions="""\
Use only the retrieved recipe excerpts.
Name the dish and list its ingredients.
If no excerpt describes the dish, say so.
""",
    )
    reply = agent.run("What do I need to make a Thai curry?")
    reply.raise_for_status()
    print(reply.content)
