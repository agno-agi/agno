"""Let an agent search the index built in 01_index.py."""

from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge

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

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    docs.setup()
    agent.print_response("How do I build an agent? Cite the page URL.")
