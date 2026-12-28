"""Find a curry recipe in a temporary Weaviate collection."""

import argparse
import asyncio
import os
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput
from agno.vectordb.search import SearchType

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
        "--cloud", action="store_true", help="Use WCD_URL and WCD_API_KEY."
    )
    parser.add_argument(
        "--hybrid-alpha", type=float, help="Blend keywords (0) and vectors (1)."
    )
    args = parser.parse_args()
    if args.cloud and not (os.getenv("WCD_URL") and os.getenv("WCD_API_KEY")):
        parser.error("--cloud requires WCD_URL and WCD_API_KEY.")
    alpha = args.hybrid_alpha
    if alpha is not None and not 0 <= alpha <= 1:
        parser.error("--hybrid-alpha must be between 0 and 1.")

    source: dict = {"name": "Recipes", "metadata": {"doc_type": "recipe_book"}}
    if args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    from agno.vectordb.weaviate import Weaviate

    store = Weaviate(
        collection=f"Recipes{uuid4().hex}",
        local=not args.cloud,
        search_type=SearchType.vector if alpha is None else SearchType.hybrid,
        hybrid_search_alpha=0.5 if alpha is None else alpha,
    )
    with closing(store.get_client()):
        if store.exists():
            raise SystemExit(
                "Generated collection already exists. Run again for a new name."
            )
        print("Temporary collection:", store.collection)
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
                    await knowledge.ainsert(**source, upsert=False)
                    return await agent.arun(args.question)

                answer = asyncio.run(ask_async())
            else:
                knowledge.insert(**source, upsert=False)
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
            store.drop()
