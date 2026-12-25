"""Normalize two shortened Gemini vectors before comparing them."""

from math import sqrt

from agno.knowledge.embedder.google import GeminiEmbedder


def normalize(vector: list[float]) -> list[float]:
    magnitude = sqrt(sum(value * value for value in vector))
    if not magnitude:
        raise RuntimeError("Cannot normalize an empty or zero vector.")
    return [value / magnitude for value in vector]


if __name__ == "__main__":
    document_embedder = GeminiEmbedder(
        id="gemini-embedding-001",
        dimensions=1536,
        task_type="RETRIEVAL_DOCUMENT",
    )
    query_embedder = GeminiEmbedder(
        id="gemini-embedding-001",
        dimensions=1536,
        task_type="RETRIEVAL_QUERY",
    )

    document_vector = normalize(
        document_embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    )
    query_vector = normalize(query_embedder.get_embedding("Which animal jumps?"))

    if len(document_vector) != len(query_vector):
        raise RuntimeError("Expected two nonempty vectors of the same size.")
    print("Document dimensions", len(document_vector))
    print("Query dimensions", len(query_vector))
    similarity = sum(a * b for a, b in zip(document_vector, query_vector))
    print("Cosine similarity", round(similarity, 3))
