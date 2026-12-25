"""Inspect a vector from a local Sentence Transformers model."""

if __name__ == "__main__":
    from agno.knowledge.embedder.sentence_transformer import SentenceTransformerEmbedder

    embedder = SentenceTransformerEmbedder()
    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
