"""Expand a search hit only if its revision still matches."""

from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import PageChanged

# ---------------------------------------------------------------------------
# Create documentation knowledge
# ---------------------------------------------------------------------------

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])

# ---------------------------------------------------------------------------
# Run example
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    docs.setup()
    result = docs.search_pages("Agent")
    if result.results:
        hit = result.results[0]
        print(hit.url)
        try:
            page = docs.read_full_page(hit.path, revision=hit.revision, max_chars=24000)
            print(page if page is not None else hit.content)
        except PageChanged:
            print("The page changed. Search again for the latest revision.")
