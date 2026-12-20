"""Browse documentation with read-only commands and tools."""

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
    model="openai:gpt-6.1-terra",
    tools=[docs.filesystem.tools()],
)

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    docs.setup()
    print(docs.filesystem.run_command("tree / -L 2"))
    agent.print_response("Find the pages that mention Agent and read the first one.")
