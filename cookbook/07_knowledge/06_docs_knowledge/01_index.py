"""Index the pages linked from a site's llms.txt."""

from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge

# ---------------------------------------------------------------------------
# Create documentation knowledge
# ---------------------------------------------------------------------------

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(docs.refresh())
