"""Search a fresh namespace in a development Upstash Vector index."""

import argparse
import asyncio
from os import environ
from pathlib import Path
from time import sleep
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput

QUESTION = "Which ingredients go into Massaman curry?"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        action="store_true",
        dest="use_async",
        help="Await ingestion and the agent run.",
    )
    parser.add_argument(
        "--openai-embeddings",
        action="store_true",
        help="Use a 1,536-dimensional index without hosted embeddings.",
    )
    parser.add_argument(
        "--remove-by",
        choices=["name", "metadata"],
        help="Request filtered removal before dropping the namespace.",
    )
    parser.add_argument(
        "--pdf", type=Path, help="Replace the sample note with a local text PDF."
    )
    args = parser.parse_args()

    source: dict = {"name": "Curry recipes", "metadata": {"cuisine": "Thai"}}
    if args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    for key in (
        "UPSTASH_VECTOR_REST_URL",
        "UPSTASH_VECTOR_REST_TOKEN",
        "OPENAI_API_KEY",
    ):
        if not environ.get(key):
            parser.error(f"Set {key} before running the example.")

    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.vectordb.upstashdb import UpstashVectorDb

    namespace = f"recipes-{uuid4().hex}"
    store = UpstashVectorDb(
        url=environ["UPSTASH_VECTOR_REST_URL"],
        token=environ["UPSTASH_VECTOR_REST_TOKEN"],
        namespace=namespace,
        embedder=OpenAIEmbedder(id="text-embedding-3-small", enable_batch=True)
        if args.openai_embeddings
        else None,
        dimension=1536 if args.openai_embeddings else None,
    )
    if store.namespace_exists(namespace):
        raise RuntimeError(
            "The generated namespace already exists. Run again for a new name."
        )
    print("Development namespace:", namespace)
    knowledge = Knowledge(vector_db=store, max_results=1)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search for the dish by name before answering.
List only ingredients found in the retrieved recipe.""",
    )

    def wait_for_index() -> None:
        for _ in range(10):
            status = store.get_index_info().namespaces.get(namespace)
            if status and status.vector_count and not status.pending_vector_count:
                return
            sleep(1)
        raise RuntimeError("The new recipe is not searchable yet.")

    try:
        if args.use_async:

            async def ask_async() -> RunOutput:
                await knowledge.ainsert(**source)
                await asyncio.to_thread(wait_for_index)
                return await agent.arun(QUESTION)

            answer = asyncio.run(ask_async())
        else:
            knowledge.insert(**source)
            wait_for_index()
            answer = agent.run(QUESTION)
        answer.raise_for_status()
        if not answer.references:
            raise SystemExit(
                "No recipe retrieved. Check the input and the search query."
            )
        print("Search query:", answer.references[0].query)
        print(answer.content)

        if args.remove_by:
            if args.remove_by == "name":
                requested = store.delete_by_name("Curry recipes")
            else:
                requested = store.delete_by_metadata({"cuisine": "Thai"})
            if not requested:
                raise RuntimeError("The removal request failed.")
            print("Requested removal by", args.remove_by)
    finally:
        store.drop_namespace(namespace)
