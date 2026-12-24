"""Compare exact and prefix keyword search over one temporary PgVector table."""

from uuid import uuid4

from agno.knowledge.document import Document
from agno.vectordb.pgvector import PgVector
from agno.vectordb.search import SearchType

if __name__ == "__main__":
    table_name = f"help_{uuid4().hex[:24]}"
    db_url = "postgresql+psycopg://ai:ai@localhost:5532/ai"
    # Use keyword search to isolate the effect of prefix matching.
    standard = PgVector(
        table_name=table_name, db_url=db_url, search_type=SearchType.keyword
    )
    typeahead = PgVector(
        table_name=table_name,
        db_url=db_url,
        search_type=SearchType.keyword,
        prefix_match=True,
    )
    standard.create()
    try:
        standard.upsert(
            content_hash="help-v1",
            documents=[
                Document(name="Login", content="Configure two-factor authentication."),
                Document(
                    name="Access", content="Understand authorization and permissions."
                ),
                Document(name="API keys", content="Rotate and revoke API keys."),
            ],
        )
        for query in ["au", "auth", "authent"]:
            print(f"\nTyped {query!r}")
            print("Standard", [doc.name for doc in standard.search(query)])
            print("Prefix", [doc.name for doc in typeahead.search(query)])
    finally:
        standard.drop()
