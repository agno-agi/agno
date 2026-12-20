"""Serve an indexed site with AgentOS."""

from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.os import AgentOS

# ---------------------------------------------------------------------------
# Create documentation knowledge
# ---------------------------------------------------------------------------

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])
agent = Agent(
    name="Docs Agent",
    model="openai:gpt-6.1-terra",
    knowledge=docs,
    search_knowledge=True,
)
agent_os = AgentOS(db=db, agents=[agent], knowledge=[docs])

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    docs.setup()
    agent_os.serve(app=agent_os.get_app())
