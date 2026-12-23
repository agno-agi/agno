"""Build a local documentation index."""

from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.vectordb.lancedb import LanceDb

db = SqliteDb(db_file="tmp/agno.db")

knowledge = Knowledge(
    name="Product Docs",
    content_db=db,
    vector_db=LanceDb(uri="tmp/lancedb", table_name="product_docs"),
)

if __name__ == "__main__":
    report = knowledge.ingest(
        url="https://docs.agno.com",
        max_pages=25,
        instructions="""\
        Focus on building agents, tools and knowledge bases.
        """,
        model="openai:gpt-6.1-terra",
        on_progress=print,
    )
    if report.warnings or report.failed:
        print(report.model_dump_json(indent=2))
