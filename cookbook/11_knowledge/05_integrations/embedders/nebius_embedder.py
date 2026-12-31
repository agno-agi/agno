"""Compare a Nebius vector with the configured model dimensions."""

if __name__ == "__main__":
    import os

    from agno.knowledge.embedder.nebius import NebiusEmbedder

    embedder = NebiusEmbedder(
        id=os.environ["NEBIUS_EMBEDDING_MODEL"],
        dimensions=int(os.environ["NEBIUS_EMBEDDING_DIMENSIONS"]),
    )
    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
    if len(embedding) != embedder.dimensions:
        raise ValueError("Check NEBIUS_EMBEDDING_DIMENSIONS for the selected model.")
