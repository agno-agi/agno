"""Ask an agent to search a disposable Chroma, LanceDB or Qdrant index."""

import argparse
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput
from agno.vectordb.search import SearchType

QUESTION = "Which ingredients go into Massaman curry?"
RECIPES = [
    {
        "name": "Massaman curry",
        "text_content": "Massaman curry uses coconut milk, potatoes, peanuts and curry paste.",
        "metadata": {"cuisine": "Thai"},
    },
    {
        "name": "Lime tea",
        "text_content": "Brew green tea for two minutes, then add a slice of lime.",
        "metadata": {"cuisine": "Thai"},
    },
]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "store", nargs="?", default="chroma", choices=["chroma", "lancedb", "qdrant"]
    )
    parser.add_argument(
        "--async",
        action="store_true",
        dest="use_async",
        help="Await ingestion and the agent run.",
    )
    parser.add_argument(
        "--hybrid", action="store_true", help="Combine vector and text search."
    )
    parser.add_argument(
        "--pdf", type=Path, help="Use a local recipe PDF instead of the sample notes."
    )
    args = parser.parse_args()
    if args.pdf and (not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf"):
        parser.error("--pdf expects a local PDF file.")
    sources: list[dict] = (
        [
            {
                "name": "Recipe book",
                "path": str(args.pdf),
                "metadata": {"cuisine": "Thai"},
            }
        ]
        if args.pdf
        else RECIPES
    )
    search_type = SearchType.hybrid if args.hybrid else SearchType.vector

    with TemporaryDirectory() as folder:
        store: "ChromaDb | LanceDb | Qdrant"
        if args.store == "chroma":
            from agno.vectordb.chroma import ChromaDb

            store = ChromaDb(
                collection="recipes",
                path=folder,
                persistent_client=True,
                search_type=search_type,
            )
        elif args.store == "lancedb":
            from agno.vectordb.lancedb import LanceDb

            store = LanceDb(table_name="recipes", uri=folder, search_type=search_type)
        else:
            from agno.vectordb.qdrant import Qdrant

            store = Qdrant(
                collection="recipes", location=":memory:", search_type=search_type
            )

        knowledge = Knowledge(vector_db=store, max_results=1)
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=True,
            instructions="""\
Search the recipes using the dish name first.
Name the source and list only ingredients you find there.""",
        )

        if args.use_async:

            async def ask_async() -> RunOutput:
                # Qdrant's in-memory async client has its own collection.
                if args.store == "qdrant":
                    await store.async_create()
                await knowledge.ainsert_many(sources)
                return await agent.arun(QUESTION)

            answer = asyncio.run(ask_async())
        else:
            knowledge.insert_many(sources)
            answer = agent.run(QUESTION)

        answer.raise_for_status()
        if not answer.references:
            raise SystemExit(
                "No recipe retrieved. Check the index and the search query."
            )
        for match in answer.references:
            print("Search query:", match.query)
            for source in match.references or []:
                if isinstance(source, dict) and source.get("name"):
                    print("Source:", source["name"])
        print(answer.content)
