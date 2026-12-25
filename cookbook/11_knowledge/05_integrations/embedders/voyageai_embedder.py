"""Choose document and query modes for Voyage AI retrieval."""

if __name__ == "__main__":
    from agno.knowledge.embedder.voyageai import VoyageAIEmbedder

    document_embedder = VoyageAIEmbedder(
        request_params={"input_type": "document"},
    )
    query_embedder = VoyageAIEmbedder(
        request_params={"input_type": "query"},
    )

    document_vector = document_embedder.get_embedding(
        "The quick brown fox jumps over the lazy dog."
    )
    query_vector = query_embedder.get_embedding("Which animal jumps?")

    if not document_vector or len(document_vector) != len(query_vector):
        raise RuntimeError("Expected two nonempty vectors of the same size.")
    print("Document dimensions", len(document_vector))
    print("Query dimensions", len(query_vector))
