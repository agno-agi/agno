"""Connect an agent directly to a Qdrant collection with a custom retriever."""

from contextlib import closing
from typing import Optional

from agno.agent import Agent

if __name__ == "__main__":
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from qdrant_client import QdrantClient, models

    embedder = OpenAIEmbedder()
    recipe = "Massaman Gai uses chicken, potatoes, peanuts and coconut milk."
    vector = embedder.get_embedding(recipe)
    if not vector:
        raise SystemExit("No recipe embedding. Check OPENAI_API_KEY.")

    with closing(QdrantClient(location=":memory:")) as client:
        client.create_collection(
            collection_name="recipes",
            vectors_config=models.VectorParams(
                size=len(vector), distance=models.Distance.COSINE
            ),
        )
        client.upsert(
            collection_name="recipes",
            points=[
                models.PointStruct(id=1, vector=vector, payload={"content": recipe})
            ],
        )

        def recipe_retriever(
            query: str, num_documents: Optional[int] = None, **kwargs
        ) -> list[dict | str]:
            """Return matching recipe payloads in the form the agent expects."""
            matches = client.query_points(
                collection_name="recipes",
                query=embedder.get_embedding(query),
                limit=num_documents or 5,
                with_payload=True,
            )
            return [point.payload for point in matches.points if point.payload]

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge_retriever=recipe_retriever,
            instructions="""\
Search the recipe collection before answering.
List only ingredients present in the retrieved text.""",
        )
        answer = agent.run("What ingredients do I need for Massaman Gai?")
        answer.raise_for_status()
        if not answer.references:
            raise SystemExit("No recipe retrieved.")
        print("Search query:", answer.references[0].query)
        print(answer.content)
