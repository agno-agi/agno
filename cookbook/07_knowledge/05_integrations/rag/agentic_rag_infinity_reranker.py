"""Show the scores from a local Infinity reranker before asking an agent for advice."""

from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reranker.infinity import InfinityReranker
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as folder:
        knowledge = Knowledge(
            vector_db=LanceDb(uri=folder, table_name="coffee"),
            reranker=InfinityReranker(
                model="BAAI/bge-reranker-base",
                host="localhost",
                port=7997,
                top_n=2,
            ),
        )
        knowledge.insert_many(
            [
                {
                    "name": "Latte",
                    "text_content": "A latte has espresso, steamed milk and a little foam.",
                },
                {
                    "name": "Cappuccino",
                    "text_content": "A cappuccino is equal parts espresso, milk and foam.",
                },
                {
                    "name": "Espresso",
                    "text_content": "A single shot of espresso has no milk.",
                },
            ]
        )

        question = "Which espresso drink has milk but very little foam?"
        matches = knowledge.search(question, max_results=3)
        if not matches or any(match.reranking_score is None for match in matches):
            raise RuntimeError(
                "No reranking scores returned. Check the Infinity server and model."
            )
        for match in matches:
            print(f"{match.name} — {match.reranking_score:.3f}")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            instructions="""\
Search the menu before recommending a drink.
Explain which ingredients fit the customer's request.""",
        )
        agent.print_response(question, stream=True)
