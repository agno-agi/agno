"""Serve two agents with separate views of a shared Qdrant collection on port 7777."""

from fastapi import FastAPI


def app() -> FastAPI:
    """Create the app when Uvicorn starts, so imports never contact Qdrant."""
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.knowledge.knowledge import Knowledge
    from agno.os import AgentOS
    from agno.vectordb.qdrant import Qdrant

    vector_db = Qdrant(collection="agent_os_demo", url="http://localhost:6333")
    catalog = SqliteDb(db_file="tmp/agent_os.db")
    company = Knowledge(
        name="Company Docs",
        vector_db=vector_db,
        content_db=catalog,
        isolate_vector_search=True,
    )
    product = Knowledge(
        name="Product FAQ",
        vector_db=vector_db,
        content_db=catalog,
        isolate_vector_search=True,
    )
    agent_os = AgentOS(
        agents=[
            Agent(
                name="Support Agent", model="openai:gpt-6.1-terra", knowledge=company
            ),
            Agent(
                name="Product Agent", model="openai:gpt-6.1-terra", knowledge=product
            ),
        ],
        knowledge=[company, product],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
