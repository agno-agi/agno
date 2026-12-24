"""Use KnowledgeTools to compare brewing methods from a local guide."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.tools.knowledge import KnowledgeTools
    from agno.vectordb.qdrant import Qdrant

    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    knowledge = Knowledge(vector_db=Qdrant(collection="coffee", location=":memory:"))
    knowledge.insert(path=str(guide))

    tools = KnowledgeTools(
        knowledge=knowledge,
        enable_think=True,
        enable_search=True,
        enable_analyze=True,
        add_few_shot=True,
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[tools],
        instructions="""\
Use the coffee guide to compare brewing methods.
Recommend one option and cite the detail that supports it.""",
    )
    agent.print_response(
        "I prefer low-acid coffee and have all night. What should I brew?", stream=True
    )
