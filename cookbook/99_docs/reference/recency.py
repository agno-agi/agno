"""Compare a search ranking before and after giving recent documents more weight."""

from datetime import datetime, timedelta, timezone

from agno.knowledge.document import Document
from agno.knowledge.reranker.recency import RecencyReranker

if __name__ == "__main__":
    today = datetime.now(timezone.utc)
    results = [
        Document(
            content="The library closes at five on Fridays.",
            meta_data={"published": (today - timedelta(days=90)).isoformat()},
        ),
        Document(
            content="Friday hours now extend to seven.",
            meta_data={"published": today.isoformat()},
        ),
    ]

    print("Original first result:", results[0].content)
    reranker = RecencyReranker(timestamp_key="published", half_life_days=30, weight=0.6)
    ranked = reranker.rerank(
        query="When does the library close on Friday?", documents=results
    )
    for document in ranked:
        print(document.reranking_score, document.content)
