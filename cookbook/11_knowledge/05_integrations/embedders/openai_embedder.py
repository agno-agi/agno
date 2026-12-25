"""Inspect an OpenAI embedding and use the same model to search in memory."""

if __name__ == "__main__":
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    embedder = OpenAIEmbedder()
    sentence = "The quick brown fox jumps over the lazy dog."
    embedding = embedder.get_embedding(sentence)
    if not embedding:
        raise RuntimeError("The model returned an empty embedding.")
    print("First five values", embedding[:5])
    print("Dimensions", len(embedding))

    vector_db = Qdrant(collection="animals", location=":memory:", embedder=embedder)
    try:
        knowledge = Knowledge(vector_db=vector_db)
        knowledge.insert(
            name="Sleeping cat", text_content="A cat is resting on the rug."
        )
        knowledge.insert(name="Fox fact", text_content=sentence)
        results = knowledge.search("Which animal jumps?", max_results=1)
        if not results:
            raise RuntimeError("No result. Check the embedding and insertion logs.")
        print("Match", results[0].content)
    finally:
        vector_db.close()
