"""Search a fresh in-memory SurrealDB index for a curry recipe."""

import argparse
import asyncio
from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput

QUESTION = "Which ingredients go into Massaman curry?"


def recipe_agent(knowledge: Knowledge) -> Agent:
    return Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search for the dish by name before answering.
List only ingredients found in the retrieved recipe.""",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        action="store_true",
        dest="use_async",
        help="Await ingestion and the agent run.",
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

    from agno.vectordb.surrealdb import SurrealDb
    from surrealdb import AsyncSurreal, Surreal

    # Knowledge checks the schema through the synchronous client.
    with Surreal("mem://") as client:
        client.use("cookbook", "kitchen")
        if args.use_async:

            async def ask_async() -> RunOutput:
                async with AsyncSurreal("mem://") as async_client:
                    await async_client.use("cookbook", "kitchen")
                    store = SurrealDb(
                        client=client,
                        async_client=async_client,
                        collection="recipes",
                        search_ef=40,
                    )
                    # Each embedded client owns a separate in-memory database.
                    await store.async_create()
                    knowledge = Knowledge(vector_db=store, max_results=1)
                    await knowledge.ainsert(**source, upsert=False)
                    return await recipe_agent(knowledge).arun(QUESTION)

            answer = asyncio.run(ask_async())
        else:
            store = SurrealDb(client=client, collection="recipes", search_ef=40)
            knowledge = Knowledge(vector_db=store, max_results=1)
            knowledge.insert(**source, upsert=False)
            answer = recipe_agent(knowledge).run(QUESTION)

    answer.raise_for_status()
    if not answer.references:
        raise SystemExit("No recipe retrieved. Check the input and the search query.")
    print("Search query:", answer.references[0].query)
    print(answer.content)
