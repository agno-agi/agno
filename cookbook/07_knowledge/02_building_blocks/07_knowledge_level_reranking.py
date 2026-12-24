"""Widen the candidate pool before selecting the best two results with Cohere."""

from os import environ
from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.chunking.recursive import RecursiveChunking
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reader.markdown_reader import MarkdownReader
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.vectordb.qdrant import Qdrant

    reranker = CohereReranker(
        api_key=environ["COHERE_API_KEY"], candidate_multiplier=3, max_candidates=10
    )
    knowledge = Knowledge(
        vector_db=Qdrant(collection="coffee", location=":memory:"),
        reranker=reranker,
        max_results=2,
    )
    guide = Path(__file__).resolve().parents[1] / "testing_resources/coffee.md"
    knowledge.insert(
        path=str(guide),
        reader=MarkdownReader(chunking_strategy=RecursiveChunking(chunk_size=300)),
    )

    question = "Which coffee drinks use steamed milk?"
    print(f"Selecting two results from up to {reranker.search_limit(2)} candidates.")
    results = knowledge.search(question, max_results=2)
    if not results or any(doc.reranking_score is None for doc in results):
        raise RuntimeError(
            "No reranking scores returned. Check Cohere and the initial search."
        )
    for doc in results:
        print(f"{doc.reranking_score:.3f} — {doc.content[:90]}")

    # The agent's search tool uses the same reranker.
    agent = Agent(model="openai:gpt-6.1-terra", knowledge=knowledge)
    agent.print_response(f"Search the coffee guide. {question}", stream=True)
