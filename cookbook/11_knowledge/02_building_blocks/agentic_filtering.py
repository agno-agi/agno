"""Let the agent choose a metadata filter from the fields in the content catalog."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.db.in_memory import InMemoryDb
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    knowledge = Knowledge(
        vector_db=Qdrant(collection="menu", location=":memory:"),
        content_db=InMemoryDb(),
    )
    knowledge.insert(
        name="Green curry",
        text_content="Green curry with Thai basil costs $12.",
        metadata={"cuisine": "thai", "course": "main"},
    )
    knowledge.insert(
        name="Mango rice",
        text_content="Sticky rice with fresh mango costs $6.",
        metadata={"cuisine": "thai", "course": "dessert"},
    )
    print(
        "Available filters",
        sorted(key for key in knowledge.get_valid_filters() if not key.startswith("_")),
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        enable_agentic_knowledge_filters=True,
        instructions="""\
Choose filters that match the requested cuisine or course.
Search the menu and quote the price from the result.""",
    )
    agent.print_response(
        "Which Thai dessert is on the menu, and what does it cost?", stream=True
    )
