"""Compare a fixed cuisine filter with one chosen by the agent at search time."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.knowledge.knowledge import Knowledge


def main() -> None:
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        recipes = Knowledge(
            # The agent can discover the cuisine key from this catalog.
            content_db=InMemoryDb(),
            vector_db=LanceDb(
                uri=directory,
                table_name="soups",
                search_type=SearchType.hybrid,
            ),
        )
        recipes.insert(
            name="Tom kha gai",
            text_content="Thai coconut soup uses galangal and lemongrass.",
            metadata={"cuisine": "thai"},
        )
        recipes.insert(
            name="Minestrone",
            text_content="Italian minestrone soup combines beans and vegetables.",
            metadata={"cuisine": "italian"},
        )

        fixed = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=recipes,
            knowledge_filters={"cuisine": "thai"},
            instructions="Search the recipes and describe the matching soup.",
        )
        adaptive = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=recipes,
            enable_agentic_knowledge_filters=True,
            instructions="Search the recipes with the requested cuisine in lowercase.",
        )

        print("Fixed filter")
        fixed.print_response("Which soup can I make?", stream=True)
        print("Agent-selected filter")
        adaptive.print_response("Which Italian soup can I make?", stream=True)


if __name__ == "__main__":
    main()
