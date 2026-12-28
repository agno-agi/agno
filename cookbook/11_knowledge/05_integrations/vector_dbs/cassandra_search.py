"""Find a curry recipe in a temporary Cassandra keyspace."""

import argparse
import asyncio
import os
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.embedder import Embedder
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
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument(
        "--pdf", type=Path, help="Use a local text PDF instead of the sample."
    )
    parser.add_argument("--question", help="Ask a question about the selected source.")
    parser.add_argument(
        "--remove-by",
        choices=["name", "metadata"],
        help="Request filtered deletion before cleanup.",
    )
    inputs.add_argument(
        "--agent-guide",
        type=Path,
        help="Ask about a local Agno guide instead of a recipe.",
    )
    parser.add_argument(
        "--mistral",
        action="store_true",
        help="Use Mistral for embedding and generation.",
    )
    args = parser.parse_args()
    key = "MISTRAL_API_KEY" if args.mistral else "OPENAI_API_KEY"
    if not os.getenv(key):
        parser.error(f"Set {key}.")

    source: dict = {"name": "Recipes", "metadata": {"doc_type": "recipe_book"}}
    if args.agent_guide:
        if not args.agent_guide.is_file():
            parser.error("--agent-guide expects a local Markdown file.")
        guide = args.agent_guide.read_text(encoding="utf-8").strip()
        if not guide:
            parser.error("The guide is empty.")
        source = {
            "name": "Agents",
            "metadata": {"doc_type": "guide"},
            "text_content": guide,
        }
    elif args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    question = args.question or (
        "What is an Agno agent?" if args.agent_guide else QUESTION
    )
    from agno.vectordb.cassandra import Cassandra
    from cassandra.cluster import Cluster

    embedder: Embedder
    if args.mistral:
        from agno.knowledge.embedder.mistral import MistralEmbedder

        embedder = MistralEmbedder()
    else:
        from agno.knowledge.embedder.openai import OpenAIEmbedder

        embedder = OpenAIEmbedder(dimensions=1024)

    with Cluster(["127.0.0.1"]) as cluster:
        session = cluster.connect()
        keyspace = f"demo_{uuid4().hex}"
        # Reserve an empty keyspace before the adapter creates the table.
        session.execute(
            f"CREATE KEYSPACE {keyspace} "
            "WITH REPLICATION = {'class':'SimpleStrategy','replication_factor':1}"
        )
        try:
            print("Temporary keyspace:", keyspace)
            store = Cassandra(
                table_name="documents",
                keyspace=keyspace,
                session=session,
                embedder=embedder,
            )
            knowledge = Knowledge(vector_db=store, max_results=1)
            agent = Agent(
                model="mistral:mistral-large-latest"
                if args.mistral
                else "openai:gpt-6.1-terra",
                knowledge=knowledge,
                search_knowledge=True,
                instructions="""\
Search the knowledge base before answering.
Answer from the retrieved text and say when a detail is missing.""",
            )
            if args.use_async:

                async def ask_async() -> RunOutput:
                    await knowledge.ainsert(**source, upsert=False)
                    return await agent.arun(question)

                answer = asyncio.run(ask_async())
            else:
                knowledge.insert(**source, upsert=False)
                answer = agent.run(question)

            answer.raise_for_status()
            if not answer.references:
                raise SystemExit(
                    "No reference retrieved. Check the input and the search service."
                )
            print("Search query:", answer.references[0].query)
            print(answer.content)

            if args.remove_by:
                requested = (
                    store.delete_by_name(source["name"])
                    if args.remove_by == "name"
                    else store.delete_by_metadata(source["metadata"])
                )
                if not requested:
                    raise RuntimeError("Filtered deletion failed.")
                print("Requested deletion by", args.remove_by)
        finally:
            session.execute(f"DROP KEYSPACE {keyspace}")
