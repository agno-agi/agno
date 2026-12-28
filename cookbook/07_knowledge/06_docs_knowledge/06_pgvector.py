"""Choose a table and HNSW search breadth explicitly."""

from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.vectordb.pgvector import HNSW, PgVector, SearchType

# ---------------------------------------------------------------------------
# Create documentation knowledge
# ---------------------------------------------------------------------------

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(
    db=db,
    id="docs-custom",
    url=environ["DOCS_URL"],
    vector_db=PgVector(
        db=db,
        schema=db.db_schema,
        table_name="manual_sections",
        search_type=SearchType.hybrid,
        vector_index=HNSW(ef_search=200),
    ),
)

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(docs.refresh())
