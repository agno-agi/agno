"""Give the agent a search tool and ask it to compare two drinks from the guide."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    store = Qdrant(collection="coffee", location=":memory:")
    knowledge = Knowledge(vector_db=store)
    knowledge.insert(path=str(guide))
    if not store.get_count():
        raise SystemExit(
            "The coffee guide was not indexed. Check the file and OPENAI_API_KEY."
        )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Use the coffee guide for questions about drinks.
If the guide leaves something out, say so.""",
    )
    agent.print_response(
        "Look up cappuccino and latte. Which comes in a smaller cup, and how big is it?",
        stream=True,
    )
