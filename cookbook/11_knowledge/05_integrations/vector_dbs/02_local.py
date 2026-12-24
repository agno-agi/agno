"""Compare Chroma vector search and LanceDB hybrid search on the same coffee guide."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.knowledge.chunking.recursive import RecursiveChunking
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reader.markdown_reader import MarkdownReader


def search(knowledge: Knowledge) -> None:
    guide = Path(__file__).resolve().parents[2] / "testing_resources/coffee.md"
    knowledge.insert(
        path=str(guide),
        reader=MarkdownReader(chunking_strategy=RecursiveChunking(chunk_size=300)),
    )
    for match in knowledge.search(
        "Which coffee is made with a plunger?", max_results=2
    ):
        print(match.content)


if __name__ == "__main__":
    from agno.vectordb.chroma import ChromaDb
    from agno.vectordb.lancedb import LanceDb
    from agno.vectordb.search import SearchType

    print("Chroma in memory")
    search(Knowledge(vector_db=ChromaDb(collection=f"coffee_{uuid4().hex}")))

    print("LanceDB in a temporary directory")
    with TemporaryDirectory() as folder:
        search(
            Knowledge(
                vector_db=LanceDb(
                    uri=folder,
                    table_name="coffee",
                    search_type=SearchType.hybrid,
                )
            )
        )
