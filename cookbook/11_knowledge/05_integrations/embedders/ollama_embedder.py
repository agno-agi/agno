"""Embed text with a local Ollama server."""

if __name__ == "__main__":
    from agno.knowledge.embedder.ollama import OllamaEmbedder

    embedder = OllamaEmbedder(
        id="mxbai-embed-large",
        dimensions=1024,
    )

    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
