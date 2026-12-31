"""Use Amazon Bedrock to embed a document and a search query."""

if __name__ == "__main__":
    from agno.knowledge.embedder.aws_bedrock import AwsBedrockEmbedder

    document_embedder = AwsBedrockEmbedder(input_type="search_document")
    query_embedder = AwsBedrockEmbedder(input_type="search_query")

    document_vector = document_embedder.get_embedding(
        "The quick brown fox jumps over the lazy dog."
    )
    query_vector = query_embedder.get_embedding("Which animal jumps?")

    if not document_vector or len(document_vector) != len(query_vector):
        raise RuntimeError("Expected two nonempty vectors of the same size.")
    print("Document dimensions", len(document_vector))
    print("Query dimensions", len(query_vector))
