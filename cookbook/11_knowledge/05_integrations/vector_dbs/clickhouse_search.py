"""Search a note in a fresh ClickHouse table and optionally recall the question."""

import argparse
import asyncio
from contextlib import closing
from os import environ
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunOutput


def show_answer(answer: RunOutput) -> None:
    answer.raise_for_status()
    if not answer.references:
        raise SystemExit("No passage retrieved. Check the source and search service.")
    print("Search query:", answer.references[0].query)
    print(answer.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Await ingestion and the agent.",
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="Recall the question from a temporary SQLite session.",
    )
    parser.add_argument(
        "--remove-by",
        choices=["name", "metadata"],
        help="Request filtered deletion before table cleanup.",
    )
    document = parser.add_mutually_exclusive_group()
    document.add_argument(
        "--agent-guide",
        type=Path,
        help="Ask about a local Markdown copy of the Agno agent guide.",
    )
    document.add_argument(
        "--pdf", type=Path, help="Use a local PDF containing a Massaman curry recipe."
    )
    args = parser.parse_args()

    source: dict = {"name": "Recipes", "metadata": {"doc_type": "recipe_book"}}
    question = "Which ingredients go into Massaman curry?"
    if args.agent_guide:
        if not args.agent_guide.is_file() or args.agent_guide.suffix.lower() != ".md":
            parser.error("--agent-guide expects a local Markdown file.")
        source = {
            "name": "Agents",
            "metadata": {"doc_type": "guide"},
            "text_content": args.agent_guide.read_text(encoding="utf-8"),
        }
        question = "What is the purpose of an Agno agent?"
    elif args.pdf:
        if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
            parser.error("--pdf expects a local PDF file.")
        source["path"] = str(args.pdf)
    else:
        source["text_content"] = (
            "Massaman curry uses coconut milk, potatoes, peanuts and curry paste."
        )

    from agno.db.sqlite import SqliteDb
    from agno.vectordb.clickhouse import Clickhouse, Distance

    if not environ.get("CLICKHOUSE_PASSWORD"):
        parser.error("Set CLICKHOUSE_PASSWORD for your local ClickHouse server.")
    store = Clickhouse(
        table_name=f"recipes_{uuid4().hex}",
        host="127.0.0.1",
        port=8123,
        username="ai",
        password=environ["CLICKHOUSE_PASSWORD"],
        distance=Distance.l2,
    )
    follow_up = "What was my last question?"
    with closing(store.client), TemporaryDirectory() as folder:
        if store.exists():
            raise SystemExit(
                "Generated table already exists. Run again for a new name."
            )
        print("Temporary table:", store.table_name)
        db = (
            SqliteDb(db_file=str(Path(folder) / "history.db")) if args.history else None
        )
        try:
            knowledge = Knowledge(vector_db=store, max_results=1)
            agent = Agent(
                model="openai:gpt-6.1-terra",
                db=db,
                session_id="kitchen",
                read_chat_history=args.history,
                knowledge=knowledge,
                search_knowledge=True,
                instructions="""\
Search the knowledge base and use the retrieved text for factual questions.
Use the chat history tool to recall earlier questions when asked.""",
            )
            if args.use_async:

                async def ask_async() -> RunOutput | None:
                    try:
                        await knowledge.ainsert(**source, upsert=False)
                        show_answer(await agent.arun(question))
                        return await agent.arun(follow_up) if args.history else None
                    finally:
                        if store.async_client is not None:
                            await store.async_client.close()

                recall = asyncio.run(ask_async())
            else:
                knowledge.insert(**source, upsert=False)
                show_answer(agent.run(question))
                recall = agent.run(follow_up) if args.history else None

            if recall:
                recall.raise_for_status()
                if not any(
                    tool.tool_name == "get_chat_history" for tool in recall.tools or []
                ):
                    raise SystemExit("The agent did not read the session history.")
                print("From session history:", recall.content)

            if args.remove_by:
                requested = (
                    store.delete_by_name(source["name"])
                    if args.remove_by == "name"
                    else store.delete_by_metadata(source["metadata"])
                )
                if not requested:
                    raise RuntimeError("ClickHouse did not accept the delete request.")
                print("Requested deletion by", args.remove_by)
        finally:
            if db:
                db.close()
            store.drop()
