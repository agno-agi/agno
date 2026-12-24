"""Search one Pinecone namespace. The serverless index persists and can incur charges."""

from os import environ
from time import sleep
from uuid import uuid4

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.pineconedb import PineconeDb

    namespace = f"coffee-{uuid4().hex}"
    print(f"Using namespace {namespace} in the knowledge-demo index.")
    vector_db = PineconeDb(
        name="knowledge-demo",
        namespace=namespace,
        api_key=environ["PINECONE_API_KEY"],
        dimension=1536,
        spec={"serverless": {"cloud": "aws", "region": "us-east-1"}},
    )
    knowledge = Knowledge(vector_db=vector_db)
    try:
        knowledge.insert(
            name="Menu", text_content="A cold brew costs $4. An extra shot costs $1."
        )
        # Pinecone takes time to make new vectors searchable.
        for _ in range(10):
            if namespace in vector_db.index.describe_index_stats().namespaces:
                break
            sleep(1)
        else:
            raise RuntimeError("The new menu is not searchable yet.")

        agent = Agent(model="openai:gpt-6.1-terra", knowledge=knowledge)
        agent.print_response(
            "Check the menu. How much is a cold brew with an extra shot?", stream=True
        )
    finally:
        if not vector_db.delete(namespace=namespace):
            print(f"Could not clean up Pinecone namespace {namespace}.")
