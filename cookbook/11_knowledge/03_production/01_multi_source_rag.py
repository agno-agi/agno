"""Plan a café special with a guide, a recipe PDF and the day's pricing policy."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    knowledge = Knowledge(vector_db=Qdrant(collection="cafe", location=":memory:"))
    knowledge.insert_many(
        [
            {
                "name": "Coffee guide",
                "path": str(guide),
                "metadata": {"source": "staff"},
            },
            {
                "name": "Thai recipes",
                "url": "https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
                "metadata": {"source": "cookbook"},
            },
            {
                "name": "Pricing",
                "text_content": "A dessert and coffee pairing costs $9. A second coffee is $3.",
                "metadata": {"source": "policy"},
            },
        ]
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        instructions="""\
Search the coffee guide, recipe book and pricing policy.
Name the source for each recommendation and flag missing information.""",
    )
    agent.print_response(
        "Pair a Thai dessert with a cold coffee. How long does the coffee steep, "
        "and what does the pairing cost with one extra coffee?",
        stream=True,
    )
