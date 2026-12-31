"""Use maximal marginal relevance to diversify the top Elasticsearch results."""

from uuid import uuid4

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reranker.mmr import MMRReranker
    from agno.vectordb.elasticsearch import Elasticsearch
    from agno.vectordb.search import SearchType

    vector_db = Elasticsearch(
        index_name=f"mmr-{uuid4().hex}",
        url="http://localhost:9200",
        search_type=SearchType.hybrid,
    )
    plain = Knowledge(vector_db=vector_db)
    try:
        # Three near-duplicates compete with three other ways to serve cold coffee.
        plain.insert_many(
            [
                {
                    "name": "Cold brew",
                    "text_content": "Steep coffee in cold water overnight.",
                },
                {
                    "name": "Slow brew",
                    "text_content": "Steep coffee overnight in cold water.",
                },
                {
                    "name": "Overnight brew",
                    "text_content": "Leave coffee to steep overnight in cold water.",
                },
                {
                    "name": "Iced latte",
                    "text_content": "Pour espresso over cold milk and ice.",
                },
                {
                    "name": "Flash brew",
                    "text_content": "Brew hot coffee directly onto ice.",
                },
                {
                    "name": "Coffee tonic",
                    "text_content": "Add espresso to chilled tonic water.",
                },
            ]
        )

        diverse = Knowledge(
            vector_db=vector_db,
            # Weigh relevance and novelty equally. Consider up to six candidates for three places.
            reranker=MMRReranker(
                lambda_mult=0.5, candidate_multiplier=2, max_candidates=6
            ),
            max_results=3,
        )
        query = "How can I make cold coffee?"
        for label, source in [("Original ranking", plain), ("With MMR", diverse)]:
            print(label)
            # Keep the selection order. MMR scores depend on earlier choices.
            for doc in source.search(query, max_results=3):
                print(f"  {doc.name} — {doc.content}")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=diverse,
            instructions="""\
Search the coffee notes for ideas and cite the name of each note you use.
Combine suggestions that describe the same method.""",
        )
        agent.print_response(query, stream=True)
    finally:
        vector_db.drop()
        vector_db.close()
