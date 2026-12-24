"""Ask a question with passages retrieved automatically from the local coffee guide."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    knowledge = Knowledge(vector_db=Qdrant(collection="coffee", location=":memory:"))
    knowledge.insert(path=str(guide))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        add_knowledge_to_context=True,
        search_knowledge=False,
    )
    agent.print_response(
        "According to the guide, how long should I steep cold brew?", stream=True
    )
