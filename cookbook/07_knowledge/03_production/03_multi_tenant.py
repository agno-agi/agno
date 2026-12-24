"""Scope two knowledge bases to different tenants within one Qdrant collection."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    vector_db = Qdrant(collection="tenants", location=":memory:")
    # Choose the tenant in your application after authenticating the caller.
    north = Knowledge(name="North", vector_db=vector_db, isolate_vector_search=True)
    south = Knowledge(name="South", vector_db=vector_db, isolate_vector_search=True)
    north.insert(
        name="North handbook", text_content="Our primary database is PostgreSQL."
    )
    south.insert(
        name="South handbook", text_content="Our primary database is DynamoDB."
    )

    question = "What is our primary database?"
    for tenant in (north, south):
        matches = tenant.search(question)
        print(tenant.name, [doc.content for doc in matches])

    north_agent = Agent(model="openai:gpt-6.1-terra", knowledge=north)
    south_agent = Agent(model="openai:gpt-6.1-terra", knowledge=south)
    north_agent.print_response(question, stream=True)
    south_agent.print_response(question, stream=True)
