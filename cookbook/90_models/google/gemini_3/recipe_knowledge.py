"""Search recipe notes with Gemini embeddings and Chroma hybrid search."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.google import GeminiEmbedder
from agno.models.google import Gemini
from agno.vectordb.chroma import ChromaDb, SearchType


def build_recipe_agent(db: SqliteDb) -> Agent:
    recipes = Knowledge(
        name="Recipe notes",
        contents_db=db,
        vector_db=ChromaDb(
            collection="recipes",
            search_type=SearchType.hybrid,
            embedder=GeminiEmbedder(),
        ),
    )
    recipes.insert(
        name="Coconut soup",
        text_content="For coconut soup, add galangal and lemongrass. Finish with lime juice off the heat.",
    )
    recipes.insert(
        name="Green curry",
        text_content="For green curry, simmer tofu in coconut milk for 11 minutes. Add Thai basil just before serving.",
    )
    return Agent(
        name="Recipe Assistant",
        model=Gemini(id="gemini-3.7-flash"),
        instructions="""\
Search the recipe notes before answering.
Name the recipe used and flag missing details.
""",
        knowledge=recipes,
        db=db,
        add_history_to_context=True,
        num_history_runs=3,
    )


if __name__ == "__main__":
    from _db import lesson_db

    with lesson_db() as db:
        agent = build_recipe_agent(db)
        agent.print_response(
            "How long do I simmer the tofu in the green curry?", stream=True
        )
        agent.print_response("When should I add the herb?", stream=True)
