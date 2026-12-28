"""Find a curry recipe in a temporary SingleStore table."""

import argparse
import asyncio
import os
import ssl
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
        "--cloud",
        action="store_true",
        help="Use a cloud host with certificate verification.",
    )
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Delete the recipe by name before cleanup.",
    )
    args = parser.parse_args()
    if not os.getenv("SINGLESTORE_PASSWORD"):
        parser.error("Set SINGLESTORE_PASSWORD.")
    if args.cloud and not all(
        os.getenv(k)
        for k in ("SINGLESTORE_HOST", "SINGLESTORE_USERNAME", "SINGLESTORE_SSL_CERT")
    ):
        parser.error(
            "--cloud requires SINGLESTORE_HOST, SINGLESTORE_USERNAME and SINGLESTORE_SSL_CERT."
        )

    source: dict = {"name": "Recipes"}
    if args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    from agno.vectordb.singlestore import SingleStore
    from sqlalchemy import URL, create_engine

    url = URL.create(
        "mysql+pymysql",
        username=os.environ["SINGLESTORE_USERNAME"] if args.cloud else "root",
        password=os.environ["SINGLESTORE_PASSWORD"],
        host=os.environ["SINGLESTORE_HOST"] if args.cloud else "127.0.0.1",
        port=3306,
        database="AGNO",
        query={"charset": "utf8mb4"},
    )
    options = (
        {"ssl": ssl.create_default_context(cafile=os.environ["SINGLESTORE_SSL_CERT"])}
        if args.cloud
        else {}
    )
    engine = create_engine(url, connect_args=options)
    try:
        store = SingleStore(
            collection=f"recipes_{uuid4().hex}", schema="AGNO", db_engine=engine
        )
        if store.exists():
            raise SystemExit(
                "Generated table already exists. Run again for a new name."
            )
        print("Temporary table:", store.collection)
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

            if args.remove:
                if not store.delete_by_name("Recipes") or store.name_exists("Recipes"):
                    raise RuntimeError(
                        "Could not confirm removal of all recipe chunks."
                    )
                print("Removed Recipes by name.")
        finally:
            store.drop()
    finally:
        engine.dispose()
