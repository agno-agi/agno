"""Run the same semantic search with OpenAI and a local Ollama embedding model."""

if __name__ == "__main__":
    from agno.knowledge.embedder.ollama import OllamaEmbedder
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    # Separate collections let the models use different embedding dimensions.
    embedders = [
        OpenAIEmbedder(id="text-embedding-3-small"),
        OllamaEmbedder(id="nomic-embed-text", dimensions=768),
    ]
    for embedder in embedders:
        vector_db = Qdrant(collection="brewing", location=":memory:", embedder=embedder)
        try:
            knowledge = Knowledge(vector_db=vector_db)
            knowledge.insert_many(
                [
                    {
                        "name": "Espresso",
                        "text_content": "A machine forces hot water through finely ground beans.",
                    },
                    {
                        "name": "Cold brew",
                        "text_content": "Coarse grounds steep overnight in cold water.",
                    },
                ]
            )
            results = knowledge.search("Which method needs no heat?", max_results=1)
            print(f"{embedder.id} ({embedder.dimensions} dimensions)")
            if not results:
                raise RuntimeError(
                    f"No results. Check the {embedder.id} embedding service."
                )
            print(results[0].content)
        finally:
            vector_db.close()
