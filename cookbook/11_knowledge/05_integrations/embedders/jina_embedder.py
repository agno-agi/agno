"""Embed a passage and a query with Jina retrieval tasks."""

if __name__ == "__main__":
    from agno.knowledge.embedder.jina import JinaEmbedder

    passage_embedder = JinaEmbedder(
        request_params={"task": "retrieval.passage"},
    )
    query_embedder = JinaEmbedder(
        request_params={"task": "retrieval.query"},
    )

    passage_vector = passage_embedder.get_embedding(
        "The quick brown fox jumps over the lazy dog."
    )
    query_vector = query_embedder.get_embedding("Which animal jumps?")

    if not passage_vector or len(passage_vector) != len(query_vector):
        raise RuntimeError("Expected two nonempty vectors of the same size.")
    print("Document dimensions", len(passage_vector))
    print("Query dimensions", len(query_vector))
