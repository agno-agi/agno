"""Track a menu entry through insertion, duplicate detection, revision and removal."""

from agno.knowledge.knowledge import Knowledge


def show(knowledge: Knowledge) -> None:
    contents, count = knowledge.get_content()
    print(f"{count} entries in the content catalog")
    for item in contents:
        print(item.name, item.status)
    matches = knowledge.search("cold brew")
    print("Search results", [doc.content for doc in matches])


if __name__ == "__main__":
    from agno.db.in_memory import InMemoryDb
    from agno.vectordb.qdrant import Qdrant

    # Keep the catalog and vectors in memory for this demo.
    knowledge = Knowledge(
        name="Menu",
        vector_db=Qdrant(collection="menu", location=":memory:"),
        content_db=InMemoryDb(),
    )
    original = "A cold brew costs $4."
    print("Insert the same entry twice")
    knowledge.insert(name="Cold brew", text_content=original)
    knowledge.insert(name="Cold brew", text_content=original, skip_if_exists=True)
    show(knowledge)

    print("\nRevise the price under the same name")
    # A catalog revision can leave the earlier chunks searchable in Qdrant.
    if not knowledge.remove_vectors_by_name("Cold brew"):
        raise RuntimeError("Unable to remove the previous price.")
    knowledge.insert(name="Cold brew", text_content="A cold brew costs $5.")
    show(knowledge)

    print("\nRemove the vectors and inspect the catalog again")
    knowledge.remove_vectors_by_name("Cold brew")
    show(knowledge)
