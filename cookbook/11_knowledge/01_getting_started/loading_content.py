"""Build a café menu from a file, a PDF URL, a Wikipedia topic and short notes."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reader.wikipedia_reader import WikipediaReader
    from agno.vectordb.qdrant import Qdrant

    knowledge = Knowledge(vector_db=Qdrant(collection="cafe", location=":memory:"))
    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    knowledge.insert(name="Coffee guide", path=str(guide))
    knowledge.insert(
        name="Thai recipes",
        url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf",
    )
    knowledge.insert(topics=["Coffee"], reader=WikipediaReader())
    knowledge.insert(
        name="Today's special", text_content="Serve cold brew with a Thai dessert."
    )
    knowledge.insert_many(
        [
            {"name": "Drinks", "text_content": "Cold brew costs $4."},
            {"name": "Desserts", "text_content": "All desserts cost $6 each."},
        ]
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        instructions="""\
Search the menu notes and recipes before answering.
Use only prices and dishes you find in those sources.""",
    )
    agent.print_response(
        "Suggest a dessert for today's special. What will the drink and dessert cost together?",
        stream=True,
    )
