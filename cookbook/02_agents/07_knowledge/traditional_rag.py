"""Attach a recipe to the question before the first model call."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge


def main() -> None:
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="recipes",
                search_type=SearchType.hybrid,
            ),
        )
        knowledge.insert(
            name="Coconut soup",
            text_content=(
                "For tom kha gai, simmer sliced galangal and lemongrass in stock. "
                "Add coconut milk and cooked chicken. Finish with lime juice off the heat."
            ),
        )

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            add_knowledge_to_context=True,
            search_knowledge=False,
            instructions="Use the supplied recipe and cite it by name.",
        )
        agent.print_response(
            "How do I make tom kha gai, and when should I add lime juice?",
            stream=True,
        )


if __name__ == "__main__":
    main()
