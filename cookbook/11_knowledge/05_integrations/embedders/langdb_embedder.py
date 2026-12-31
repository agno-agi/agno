"""Send an embedding request through a LangDB project."""

if __name__ == "__main__":
    from os import environ

    from agno.knowledge.embedder.langdb import LangDBEmbedder

    project_id = environ["LANGDB_PROJECT_ID"]
    embedder = LangDBEmbedder(
        base_url=f"https://api.langdb.ai/{project_id}/v1",
    )
    embedding = embedder.get_embedding("The quick brown fox jumps over the lazy dog.")
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))
