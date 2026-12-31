"""Build a local documentation index."""

from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.vectordb.lancedb import LanceDb


def build_knowledge() -> Knowledge:
    db = SqliteDb(db_file="tmp/agno.db")

    return Knowledge(
        db=db,
        name="Product Docs",
        vector_db=LanceDb(uri="tmp/lancedb", table_name="product_docs"),
    )


if __name__ == "__main__":
    knowledge = build_knowledge()
    report = knowledge.ingest(
        url="https://docs.agno.com",
        max_pages=25,
        instructions="Focus on building agents, tools and knowledge bases.",
        model="openai:gpt-6.1-terra",
        on_progress=print,
    )
    for warning in report.warnings:
        print(warning)
    for url, error in report.failed.items():
        print(f"{url} — {error}")
    if not (report.indexed or report.updated or report.skipped):
        raise SystemExit("No pages were indexed. Check the URL and errors above.")
