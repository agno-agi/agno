"""Prepare storage at startup and serve the pages published by 01_index.py."""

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
# AgentOS prepares the shared collection once. Refresh stays explicit.
agent_os = AgentOS(db=db, agents=[agent], knowledge=[docs])
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
