"""Find a curry recipe in a temporary Pinecone namespace."""

import argparse
import asyncio
import os
import time
from pathlib import Path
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
        "--pdf", type=Path, help="Use a local text PDF instead of the sample."
    )
    parser.add_argument(
        "--question", default=QUESTION, help="Ask about a dish in the recipe book."
    )
    parser.add_argument(
        "--remove-by",
        choices=["name", "metadata"],
        help="Request filtered deletion before cleanup.",
    )
    parser.add_argument(
        "--hybrid",
        action="store_true",
        help="Combine BM25 and dense vectors on a dot-product index.",
    )
    args = parser.parse_args()
    index_name = os.getenv("PINECONE_DEMO_INDEX")
    if not index_name or not os.getenv("PINECONE_API_KEY"):
        parser.error("Set PINECONE_DEMO_INDEX and PINECONE_API_KEY.")

    source: dict = {"name": "Recipes", "metadata": {"doc_type": "recipe_book"}}
    if args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    from agno.vectordb.pineconedb import PineconeDb

    namespace = f"recipes-{uuid4().hex}"
    metric = "dotproduct" if args.hybrid else "cosine"
    store = PineconeDb(
        name=index_name,
        namespace=namespace,
        dimension=1536,
        metric=metric,
        spec={"serverless": {"cloud": "aws", "region": "us-east-1"}},
        api_key=os.environ["PINECONE_API_KEY"],
        use_hybrid_search=args.hybrid,
    )
    if not store.exists():
        raise SystemExit("Create a dedicated demo index first.")
    index = store.client.describe_index(index_name)
    if index.dimension != 1536 or index.metric != metric or not index.status["ready"]:
        raise SystemExit(f"Use a ready 1536-dimensional {metric} index.")
    if namespace in store.index.describe_index_stats().namespaces:
        raise SystemExit(
            "Generated namespace already exists. Run again for a new name."
        )
    print("Temporary namespace:", namespace)

    def wait_for_vectors() -> None:
        for _ in range(20):
            if namespace in store.index.describe_index_stats().namespaces:
                return
            time.sleep(1)
        raise TimeoutError("No vectors visible in the demo namespace.")

    try:
        knowledge = Knowledge(vector_db=store, max_results=1)
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=True,
            instructions="""\
Search for the dish by name before answering.
Answer from the retrieved recipe and say when a detail is missing.""",
        )
        if args.use_async:

            async def ask_async() -> RunOutput:
                await knowledge.ainsert(**source)
                await asyncio.to_thread(wait_for_vectors)
                return await agent.arun(args.question)

            answer = asyncio.run(ask_async())
        else:
            knowledge.insert(**source)
            wait_for_vectors()
            answer = agent.run(args.question)

        answer.raise_for_status()
        if not answer.references:
            raise SystemExit(
                "No recipe retrieved. Check the input and the search service."
            )
        print("Search query:", answer.references[0].query)
        print(answer.content)

        if args.remove_by:
            requested = (
                store.delete_by_name("Recipes")
                if args.remove_by == "name"
                else store.delete_by_metadata(source["metadata"])
            )
            if not requested:
                raise RuntimeError("Filtered deletion failed.")
            print("Requested deletion by", args.remove_by)
    finally:
        # Dropping the index would remove other namespaces too.
        if not store.delete(namespace=namespace):
            print("Check for leftover vectors in", namespace)
