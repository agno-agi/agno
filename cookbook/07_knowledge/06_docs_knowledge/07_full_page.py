"""Expand a search hit only if its revision still matches."""

from os import environ

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import PageChanged


if __name__ == "__main__":
    db = PostgresDb(db_url=environ["DB_URL"])
    docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])

    result = docs.search_pages("Agent")
    if result.results:
        hit = result.results[0]
        print(hit.url)
        try:
            page = docs.read_full_page(hit.path, revision=hit.revision, max_chars=24000)
            print(page if page is not None else hit.content)
        except PageChanged:
            print("The page changed. Search again for the latest revision.")
    else:
        print("No matches returned. Check the index or try a different query.")
