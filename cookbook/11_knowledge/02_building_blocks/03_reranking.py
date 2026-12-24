"""Inspect the results of a search before and after a Cohere reranking pass."""

from os import environ

if __name__ == "__main__":
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.vectordb.qdrant import Qdrant

    reranker = CohereReranker(api_key=environ["COHERE_API_KEY"])
    knowledge = Knowledge(vector_db=Qdrant(collection="desserts", location=":memory:"))
    knowledge.insert_many(
        [
            {
                "name": "Sticky rice",
                "text_content": "Serve sticky rice with fresh mango and coconut cream.",
            },
            {
                "name": "Sorbet",
                "text_content": "Freeze a mixture of mango purée, lime and sugar.",
            },
            {
                "name": "Pudding",
                "text_content": "Simmer tapioca with coconut milk and sugar.",
            },
        ]
    )
    query = "Which mango dessert can I make without a freezer?"
    candidates = knowledge.search(query, max_results=3)
    print("Vector search order")
    for match in candidates:
        print(match.content)

    ranked = reranker.rerank(query=query, documents=candidates)
    if not ranked or any(match.reranking_score is None for match in ranked):
        raise RuntimeError(
            "No reranking scores returned. Check Cohere and the initial search."
        )
    print("\nCohere order and relevance scores")
    for match in ranked:
        print(f"{match.reranking_score:.3f} — {match.content}")
