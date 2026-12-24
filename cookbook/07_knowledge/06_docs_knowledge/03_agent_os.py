"""Serve an indexed site with AgentOS."""

from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    """Expose the existing index without refreshing the site."""
    db = PostgresDb(db_url=environ["DB_URL"])
    docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])
    agent = Agent(
        name="Docs Agent",
        model="openai:gpt-6.1-terra",
        knowledge=docs,
        search_knowledge=True,
    )
    agent_os = AgentOS(db=db, agents=[agent], knowledge=[docs])
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
