"""Choose an embedding model for a separate collection."""

from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder

# ---------------------------------------------------------------------------
# Create documentation knowledge
# ---------------------------------------------------------------------------

docs = DocsKnowledge(
    db=PostgresDb(db_url=environ["DB_URL"]),
    url=environ["DOCS_URL"],
    id="docs-large",
    embedder=OpenAIEmbedder(id="text-embedding-3-large", dimensions=1024),
)

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(docs.refresh())
