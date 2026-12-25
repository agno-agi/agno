"""Retrieve a recipe from a PDF with PgVector and OpenAI Chat Completions."""

from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    url = getenv("COOKBOOK_DB_URL")
    if not url:
        raise SystemExit("Set COOKBOOK_DB_URL to a disposable PostgreSQL database.")

    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.pgvector import PgVector

    recipes = PgVector(
        db_url=url,
        schema="chat_demo",
        table_name="thai_recipes",
        embedder=OpenAIEmbedder(),
    )
    knowledge = Knowledge(vector_db=recipes)
    knowledge.insert(
        url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
        skip_if_exists=True,
    )
    if recipes.get_count() == 0:
        raise RuntimeError("No recipes indexed. Check the PDF and embedding setup.")

    agent = Agent(
        model="openai-chat:gpt-5.4-mini",
        knowledge=knowledge,
        add_knowledge_to_context=True,
        search_knowledge=False,
        instructions="""\
Use only the retrieved recipe excerpts.
Name the curry and list its ingredients. Say if no recipe matches.
""",
    )
    reply = agent.run("What do I need to make a Thai curry?")
    reply.raise_for_status()
    print(reply.content)
