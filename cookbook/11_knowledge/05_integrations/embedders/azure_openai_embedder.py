"""Inspect a vector returned by an Azure OpenAI deployment."""

if __name__ == "__main__":
    from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder

    embedder = AzureOpenAIEmbedder(id="text-embedding-3-small")
    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
