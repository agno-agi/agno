"""Use separate passage and query prefixes with a hosted E5 model."""

if __name__ == "__main__":
    from agno.knowledge.embedder.huggingface import HuggingfaceCustomEmbedder

    embedder = HuggingfaceCustomEmbedder(dimensions=1024)

    passage_vector = embedder.get_embedding(
        "passage: The quick brown fox jumps over the lazy dog."
    )
    query_vector = embedder.get_embedding("query: Which animal jumps?")

    if any(isinstance(v[0], list) for v in (passage_vector, query_vector) if v):
        raise RuntimeError("Choose a model that returns one pooled vector per input.")
    if not passage_vector or len(passage_vector) != len(query_vector):
        raise RuntimeError("Expected two nonempty vectors of the same size.")
    print("Document dimensions", len(passage_vector))
    print("Query dimensions", len(query_vector))
