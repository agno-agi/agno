"""Report incremental refresh progress from a worker."""

import argparse
import asyncio
from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import PageSyncProgress

# ---------------------------------------------------------------------------
# Create documentation knowledge
# ---------------------------------------------------------------------------

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])


def progress(event: PageSyncProgress) -> None:
    if event.stage == "publishing":
        print(
            f"{event.processed}/{event.discovered} pages checked, {event.updated} updated"
        )


# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="Read only the documentation indexes."
    )
    if parser.parse_args().dry_run:
        preview = asyncio.run(docs.apreview_refresh())
        print(preview.model_dump_json(indent=2))
    else:
        print(asyncio.run(docs.arefresh(on_progress=progress)))
