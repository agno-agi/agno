"""Query an Atlas collection with vector search or a blend of vector and text matches."""

import argparse
import asyncio
from os import getenv
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput
from agno.vectordb.search import SearchType

if TYPE_CHECKING:
    from pymongo.collection import Collection


def wait_for_indexing(collection: "Collection", hybrid: bool) -> None:
    # Probe with an existing embedding, avoiding repeated model calls.
    recipe = collection.find_one({}, {"embedding": 1})
    if not recipe:
        raise SystemExit("No recipe stored. Check ingestion and the input file.")
    probes = [
        {
            "$vectorSearch": {
                "index": "recipes",
                "path": "embedding",
                "queryVector": recipe["embedding"],
                "numCandidates": 10,
                "limit": 1,
            }
        }
    ]
    required = {"recipes"}
    if hybrid:
        required.add("default")
        probes.append({"$search": {"index": "default", "exists": {"path": "content"}}})

    deadline = monotonic() + 120
    while monotonic() < deadline:
        ready = {
            i["name"] for i in collection.list_search_indexes() if i.get("queryable")
        }
        if required <= ready and all(
            next(collection.aggregate([stage, {"$limit": 1}]), None) for stage in probes
        ):
            return
        sleep(2)
    raise SystemExit("Search indexes did not return a recipe within two minutes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Await vector ingestion and the agent.",
    )
    mode.add_argument(
        "--hybrid", action="store_true", help="Combine vector and keyword rankings."
    )
    parser.add_argument(
        "--question", default="Which ingredients go into Massaman curry?"
    )
    parser.add_argument(
        "--pdf", type=Path, help="Use a local text PDF instead of the sample."
    )
    args = parser.parse_args()
    source: dict = {"name": "Recipes", "metadata": {"doc_type": "recipe_book"}}
    if args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    from agno.vectordb.mongodb import MongoVectorDb
    from pymongo import MongoClient
    from pymongo.operations import SearchIndexModel

    uri = getenv("ATLAS_DEMO_URI", "mongodb://127.0.0.1:27017/?directConnection=true")
    name = f"recipes_{uuid4().hex}"
    store = MongoVectorDb(
        db_url=uri,
        collection_name=name,
        search_index_name="recipes",
        search_type=SearchType.hybrid if args.hybrid else SearchType.vector,
        wait_until_index_ready_in_seconds=0,
        wait_after_insert_in_seconds=0,
    )
    if store.exists():
        raise SystemExit(
            "Generated collection already exists. Run again for a new name."
        )
    print("Temporary collection:", name)
    with MongoClient(uri) as client:
        collection = client["agno"][name]
        try:
            knowledge = Knowledge(vector_db=store, max_results=1)
            if args.hybrid:
                # The keyword branch of hybrid search uses a second index named default.
                collection.create_search_index(
                    SearchIndexModel(
                        name="default",
                        definition={
                            "mappings": {
                                "dynamic": False,
                                "fields": {"content": {"type": "string"}},
                            }
                        },
                    )
                )
            agent = Agent(
                model="openai:gpt-6.1-terra",
                knowledge=knowledge,
                search_knowledge=True,
                instructions="""\
Search for the dish by name before answering.
Use only the recipe text and say when it lacks a detail.""",
            )
            if args.use_async:

                async def ask_async() -> RunOutput:
                    await knowledge.ainsert(**source, upsert=False)
                    await asyncio.to_thread(wait_for_indexing, collection, False)
                    return await agent.arun(args.question)

                answer = asyncio.run(ask_async())
            else:
                knowledge.insert(**source, upsert=False)
                wait_for_indexing(collection, args.hybrid)
                answer = agent.run(args.question)
            answer.raise_for_status()
            if not answer.references:
                raise SystemExit("No recipe retrieved. Check the search query.")
            print("Search query:", answer.references[0].query)
            print(answer.content)
        finally:
            collection.drop()
