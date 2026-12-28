"""Compare dense, keyword and hybrid search for the same menu item in Qdrant."""

if __name__ == "__main__":
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant
    from agno.vectordb.search import SearchType

    menu = [
        {
            "name": "CB-12",
            "text_content": "CB-12 is coffee steeped overnight and served cold.",
        },
        {"name": "CB-20", "text_content": "CB-20 is hot coffee poured over ice."},
        {
            "name": "Tea",
            "text_content": "Black tea steeped overnight is served with lemon.",
        },
    ]
    query = "CB-12 overnight coffee"

    for mode in (SearchType.vector, SearchType.keyword, SearchType.hybrid):
        # Each mode has its own vector configuration.
        vector_db = Qdrant(collection=mode.value, location=":memory:", search_type=mode)
        try:
            knowledge = Knowledge(vector_db=vector_db)
            knowledge.insert_many(menu)
            print(f"\n{mode.value} search")
            for match in knowledge.search(query, max_results=2):
                print(match.content)
        finally:
            vector_db.close()
