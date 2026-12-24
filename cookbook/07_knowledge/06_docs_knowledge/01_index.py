"""Index the pages linked from a site's llms.txt."""

from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge


if __name__ == "__main__":
    db = PostgresDb(db_url=environ["DB_URL"])
    docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])

    print(docs.refresh())
