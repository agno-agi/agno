"""Check the size and first five values of a Mistral embedding."""

if __name__ == "__main__":
    from agno.knowledge.embedder.mistral import MistralEmbedder

    embedder = MistralEmbedder()
    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
