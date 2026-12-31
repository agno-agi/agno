"""Search a disposable Milvus Lite collection with dense or hybrid retrieval."""

import argparse
import asyncio
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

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
        "--hybrid",
        action="store_true",
        help="Combine dense embeddings and sparse word matches.",
    )
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Remove the recipe by name after retrieval.",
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

    from agno.vectordb.milvus import Milvus
    from milvus_lite.server_manager import server_manager_instance

    with TemporaryDirectory() as folder:
        uri = str(Path(folder) / "recipes.db")
        store = Milvus(
            collection="recipes",
            uri=uri,
            search_type=SearchType.hybrid if args.hybrid else SearchType.vector,
        )
        try:
            with closing(store.client):
                knowledge = Knowledge(vector_db=store, max_results=1)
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
                        async_client = store.async_client
                        try:
                            await knowledge.ainsert(**source)
                            return await agent.arun(QUESTION)
                        finally:
                            await async_client.close()

                    answer = asyncio.run(ask_async())
                else:
                    knowledge.insert(**source)
                    answer = agent.run(QUESTION)
                answer.raise_for_status()
                if not any(
                    isinstance(item, dict) and item.get("content")
                    for match in answer.references or []
                    for item in match.references or []
                ):
                    raise SystemExit(
                        "No recipe text retrieved. Check the source and Milvus Lite version."
                    )
                for match in answer.references or []:
                    print("Search query:", match.query)
                print(answer.content)
                if args.remove:
                    if not store.delete_by_name("Curry recipes") or store.name_exists(
                        "Curry recipes"
                    ):
                        raise RuntimeError("Milvus did not remove the recipe.")
                    print("Removed Curry recipes by name.")
        finally:
            # Stop only the local server for this temporary file.
            server_manager_instance.release_server(uri)
