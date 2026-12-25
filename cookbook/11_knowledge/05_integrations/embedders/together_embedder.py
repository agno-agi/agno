"""Inspect a multilingual embedding from Together."""

if __name__ == "__main__":
    from agno.knowledge.embedder.together import TogetherEmbedder

    embedder = TogetherEmbedder(
        id="intfloat/multilingual-e5-large-instruct",
        dimensions=1024,
    )
    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
