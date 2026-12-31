"""Find a curry recipe with PgVector and optionally remove the indexed rows."""

import argparse
import asyncio
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput
from agno.vectordb.search import SearchType

DB_URL = "postgresql+psycopg://ai:ai@localhost:5532/ai"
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
        "--hybrid",
        action="store_true",
        help="Give vector similarity 70% of the combined score.",
    )
    parser.add_argument(
        "--pdf", type=Path, help="Replace the curry note with a local recipe PDF."
    )
    parser.add_argument(
        "--remove-by",
        choices=["name", "metadata"],
        help="Remove rows after the search and show how many remain.",
    )
    args = parser.parse_args()
    if args.pdf and (not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf"):
        parser.error("--pdf expects a local PDF file.")

    from agno.vectordb.pgvector import PgVector

    curry: dict = {"name": "Curry recipes", "metadata": {"cuisine": "Thai"}}
    if args.pdf:
        curry["path"] = str(args.pdf)
    else:
        curry["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )
    recipes = [
        curry,
        {
            "name": "Lime tea",
            "text_content": "Brew green tea for two minutes, then add a slice of lime.",
            "metadata": {"cuisine": "Thai"},
        },
    ]

    store = PgVector(
        db_url=DB_URL,
        table_name=f"recipes_{uuid4().hex}",
        search_type=SearchType.hybrid if args.hybrid else SearchType.vector,
        vector_score_weight=0.7,
    )
    if store.exists():
        raise RuntimeError(
            "The generated table already exists. Run again for a new name."
        )
    print("Development table:", store.table_name)
    knowledge = Knowledge(vector_db=store, max_results=1)
    try:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=True,
            instructions="""\
Search for the dish by name before answering.
List only ingredients found in the retrieved recipe.""",
        )
        if args.use_async:

            async def ask_async() -> RunOutput:
                await knowledge.ainsert_many(recipes)
                if not await store.async_name_exists("Curry recipes"):
                    raise RuntimeError("Curry recipes were not indexed.")
                return await agent.arun(QUESTION)

            answer = asyncio.run(ask_async())
        else:
            knowledge.insert_many(recipes)
            if not store.name_exists("Curry recipes"):
                raise RuntimeError("Curry recipes were not indexed.")
            answer = agent.run(QUESTION)

        answer.raise_for_status()
        if not answer.references:
            raise SystemExit(
                "No recipe retrieved. Check the index and the search query."
            )
        for match in answer.references:
            print("Search query:", match.query)
        print(answer.content)

        if args.remove_by:
            print("Rows before removal:", store.get_count())
            if args.remove_by == "name":
                removed = store.delete_by_name("Curry recipes")
            else:
                removed = store.delete_by_metadata({"cuisine": "Thai"})
            if not removed:
                raise RuntimeError("PgVector could not remove the selected recipes.")
            print("Rows after removal:", store.get_count())
    finally:
        store.drop()
