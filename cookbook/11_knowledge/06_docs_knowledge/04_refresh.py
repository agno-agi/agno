"""Report incremental refresh progress from a worker."""

import asyncio
from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import PageSyncProgress


def progress(event: PageSyncProgress) -> None:
    if event.stage == "publishing":
        print(
            f"{event.processed}/{event.discovered} pages checked, {event.updated} updated"
        )


if __name__ == "__main__":
    db = PostgresDb(db_url=environ["DB_URL"])
    docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])

    print(asyncio.run(docs.arefresh(on_progress=progress)))
