"""Remove draft vectors by name or metadata and inspect the separate content catalog."""

import argparse
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.knowledge.knowledge import Knowledge


def show_menu(knowledge: Knowledge) -> None:
    matches = knowledge.search("menu", max_results=5)
    if not matches:
        raise RuntimeError("No recipes found. Check the embeddings and index.")
    print("Searchable recipes:", sorted(doc.name or "" for doc in matches))
    _, count = knowledge.get_content()
    print("Catalog entries:", count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "store", nargs="?", default="chroma", choices=["chroma", "lancedb", "qdrant"]
    )
    parser.add_argument(
        "--by-metadata",
        action="store_true",
        help="Remove every draft instead of just the draft curry.",
    )
    args = parser.parse_args()

    from agno.db.sqlite import SqliteDb

    with TemporaryDirectory() as folder:
        store: "ChromaDb | LanceDb | Qdrant"
        if args.store == "chroma":
            from agno.vectordb.chroma import ChromaDb

            store = ChromaDb(collection="menu", path=folder, persistent_client=True)
        elif args.store == "lancedb":
            from agno.vectordb.lancedb import LanceDb

            store = LanceDb(table_name="menu", uri=folder)
        else:
            from agno.vectordb.qdrant import Qdrant

            store = Qdrant(collection="menu", location=":memory:")

        with closing(SqliteDb(db_file=str(Path(folder) / "catalog.db"))) as catalog:
            knowledge = Knowledge(
                vector_db=store,
                content_db=catalog,
            )
            knowledge.insert_many(
                [
                    {
                        "name": "Draft curry",
                        "text_content": "Curry with potatoes.",
                        "metadata": {"edition": "draft"},
                    },
                    {
                        "name": "Draft tea",
                        "text_content": "Tea with lime.",
                        "metadata": {"edition": "draft"},
                    },
                    {
                        "name": "Published curry",
                        "text_content": "Curry with potatoes and peanuts.",
                        "metadata": {"edition": "published"},
                    },
                ]
            )
            show_menu(knowledge)

            if args.by_metadata:
                removed = knowledge.remove_vectors_by_metadata({"edition": "draft"})
            else:
                removed = knowledge.remove_vectors_by_name("Draft curry")
            if not removed:
                raise RuntimeError(
                    "The vector store could not remove the selected recipes."
                )

            show_menu(knowledge)
