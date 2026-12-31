"""Find a curry recipe in a temporary Valkey search index."""

import argparse
import asyncio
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
    args = parser.parse_args()

    source: dict = {"name": "Recipes"}
    if args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    from agno.vectordb.valkey import ValkeyDb

    store = ValkeyDb(
        index_name=f"recipes_{uuid4().hex}",
        host="127.0.0.1",
        port=6379,
    )
    if store.exists():
        raise SystemExit("Generated index already exists. Run again for a new name.")
    print("Temporary index:", store.index_name)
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
                await knowledge.ainsert(**source, upsert=False)
                return await agent.arun(QUESTION)

            answer = asyncio.run(ask_async())
        else:
            knowledge.insert(**source, upsert=False)
            answer = agent.run(QUESTION)

        answer.raise_for_status()
        if not answer.references:
            raise SystemExit(
                "No recipe retrieved. Check the input and the search service."
            )
        print("Search query:", answer.references[0].query)
        print(answer.content)
    finally:
        if not store.drop():
            print("Check the temporary index for leftover data:", store.index_name)
