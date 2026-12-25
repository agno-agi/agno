"""Choose a different Cohere input type for the document and the query."""

if __name__ == "__main__":
    from agno.knowledge.embedder.cohere import CohereEmbedder

    document_embedder = CohereEmbedder(
        id="embed-english-v3.0",
        dimensions=1024,
        input_type="search_document",
    )
    query_embedder = CohereEmbedder(
        id="embed-english-v3.0",
        dimensions=1024,
        input_type="search_query",
    )

    document_vector = document_embedder.get_embedding(
        "The quick brown fox jumps over the lazy dog."
    )
    query_vector = query_embedder.get_embedding("Which animal jumps?")

    if not document_vector or len(document_vector) != len(query_vector):
        raise RuntimeError("Expected two nonempty vectors of the same size.")
    print("Document dimensions", len(document_vector))
    print("Query dimensions", len(query_vector))
