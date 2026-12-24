"""Compare Qdrant vector search with hybrid search and Cohere reranking."""

from uuid import uuid4

from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reranker.cohere import CohereReranker
from agno.vectordb.qdrant import Qdrant
from agno.vectordb.search import SearchType

NOTES = [
    {
        "name": "Cold brew",
        "text_content": "Steep grounds in cold water for 12 to 24 hours.",
    },
    {
        "name": "Iced coffee",
        "text_content": "Pour hot brewed coffee over ice for a quick cold drink.",
    },
    {"name": "Cold foam", "text_content": "Froth chilled milk to top an iced drink."},
]


def compare(search_type: SearchType) -> None:
    vector_db = Qdrant(
        collection=f"coffee_{uuid4().hex}",
        url="http://localhost:6333",
        search_type=search_type,
    )
    knowledge = Knowledge(
        vector_db=vector_db,
        reranker=CohereReranker() if search_type == SearchType.hybrid else None,
    )
    try:
        knowledge.insert_many(NOTES)
        matches = knowledge.search(
            "Which cold coffee can I make in minutes?", max_results=2
        )
        if not matches:
            raise RuntimeError(
                "No results returned. Check the vector database and embeddings."
            )
        if search_type == SearchType.hybrid and any(
            match.reranking_score is None for match in matches
        ):
            print("Cohere returned no scores. Showing the original search results.")
        for match in matches:
            print(f"{match.name} — {match.content}")
    finally:
        vector_db.drop()
        vector_db.close()


if __name__ == "__main__":
    print("Vector search")
    compare(SearchType.vector)
    print("Hybrid search with Cohere reranking")
    compare(SearchType.hybrid)
