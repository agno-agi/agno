"""Evaluate existing indexes. Set DB_URL and the identifiers for your published content."""

import os

from agno.db.postgres import PostgresDb
from agno.eval import SearchCase, SearchEval
from agno.knowledge import DocsKnowledge, Knowledge
from agno.vectordb.pgvector import PgVector


def main():
    missing = [
        name
        for name in ("DB_URL", "DOCS_URL", "RETURNS_CONTENT_ID", "OPENAI_API_KEY")
        if not os.getenv(name)
    ]
    if missing:
        raise SystemExit(
            "Set these variables before searching existing indexes: "
            + ", ".join(missing)
        )
    db_url = os.environ["DB_URL"]
    guides = Knowledge(vector_db=PgVector(table_name="guides", db_url=db_url))
    docs = DocsKnowledge(url=os.environ["DOCS_URL"], db=PostgresDb(db_url=db_url))

    query = "How do I return a purchase?"
    print(
        SearchEval(
            knowledge=guides,
            cases=[SearchCase(query, [os.environ["RETURNS_CONTENT_ID"]])],
        )
        .run()
        .to_dict()
    )
    print(
        SearchEval(knowledge=docs, corpus=docs, cases=[SearchCase(query, ["/returns"])])
        .run()
        .to_dict()
    )


if __name__ == "__main__":
    main()
