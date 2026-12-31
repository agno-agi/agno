"""Process a batch with a missing entry and check what actually reached the index."""

if __name__ == "__main__":
    from agno.db.in_memory import InMemoryDb
    from agno.exceptions import EmbeddingError
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    knowledge = Knowledge(
        vector_db=Qdrant(collection="policies", location=":memory:"),
        content_db=InMemoryDb(),
    )
    sources = [
        ("Refunds", "Request a refund within 30 days of purchase."),
        ("Shipping", ""),
        ("Returns", "Return items in their original packaging."),
    ]
    for name, text in sources:
        if not text.strip():
            print(f"Skipped {name} because the source was empty.")
            continue
        try:
            knowledge.insert(name=name, text_content=text, skip_if_exists=True)
        except EmbeddingError as error:
            print(f"Embedding failed for {name} — {error.safe_message}")

    # An ingestion failure can also be recorded in the content catalog.
    contents, _ = knowledge.get_content()
    for item in contents:
        print(item.name, item.status)

    results = knowledge.search("What is the refund window?")
    print("Searchable entries", [doc.name for doc in results])
