"""Fetch a development site from Docker and cite the host URL."""

from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge

# ---------------------------------------------------------------------------
# Create documentation knowledge
# ---------------------------------------------------------------------------

docs = DocsKnowledge(
    db=PostgresDb(db_url=environ["DB_URL"]),
    url=environ.get("LOCAL_DOCS_URL", "http://host.docker.internal:3000"),
    public_url="http://localhost:3000",
    format="fumadocs",
    allow_local=True,
)

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(docs.refresh())
