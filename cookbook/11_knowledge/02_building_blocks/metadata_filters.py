"""Compare a catalog search before and after applying a metadata filter."""

if __name__ == "__main__":
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    store = Qdrant(collection="handbook", location=":memory:")
    try:
        handbook = Knowledge(vector_db=store)
        handbook.insert(
            name="Current policy",
            text_content="Staff can borrow a laptop for two weeks.",
            metadata={"status": "published"},
        )
        handbook.insert(
            name="Proposed policy",
            text_content="Extend laptop loans to four weeks.",
            metadata={"status": "draft"},
        )
        if store.get_count() != 2:
            raise RuntimeError("Expected two policies. Check the embedding key.")

        question = "How long can I borrow a laptop?"
        for status in (None, "published", "draft"):
            filters = {"status": status} if status else None
            matches = handbook.search(question, filters=filters)
            print(status or "All policies", [doc.content for doc in matches])
    finally:
        store.close()
