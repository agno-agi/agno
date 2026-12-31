"""Compare a model-chosen recipe search with retrieval before the first model call."""

import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--traditional",
        action="store_true",
        help="Retrieve with the original question before generation.",
    )
    parser.add_argument(
        "--pgvector",
        action="store_true",
        help="Use hybrid search on the local development PostgreSQL server.",
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        help="Index a local recipe PDF instead of the sample recipes.",
    )
    args = parser.parse_args()
    if args.pdf and (not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf"):
        parser.error("--pdf expects a local PDF file.")

    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.search import SearchType

    embedder = OpenAIEmbedder(id="text-embedding-3-small")
    store: "PgVector | LanceDb"
    with ExitStack() as cleanup:
        if args.pgvector:
            from agno.vectordb.pgvector import PgVector

            store = PgVector(
                db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
                table_name=f"recipes_{uuid4().hex}",
                search_type=SearchType.hybrid,
                embedder=embedder,
            )
            if store.exists():
                raise RuntimeError(
                    "The generated table already exists. Run again for a new name."
                )
            print("Development table:", store.table_name)
            knowledge = Knowledge(vector_db=store, max_results=1)
            cleanup.callback(store.drop)
        else:
            from agno.vectordb.lancedb import LanceDb

            folder = cleanup.enter_context(TemporaryDirectory())
            store = LanceDb(
                uri=folder,
                table_name="recipes",
                search_type=SearchType.vector,
                embedder=embedder,
            )
            knowledge = Knowledge(vector_db=store, max_results=1)

        if args.pdf:
            knowledge.insert(name="Recipe book", path=str(args.pdf))
        else:
            knowledge.insert_many(
                [
                    {
                        "name": "Galangal soup",
                        "text_content": "Simmer sliced galangal and mushrooms in coconut milk. Take the soup off the heat before adding lime juice.",
                    },
                    {
                        "name": "Lime tea",
                        "text_content": "Steep green tea for two minutes, strain and add a slice of lime.",
                    },
                ]
            )
        if not store.get_count():
            raise RuntimeError(
                "No recipes indexed. Check the source and embedding setup."
            )

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=not args.traditional,
            add_knowledge_to_context=args.traditional,
            instructions="""\
Use only the supplied recipes. Search if a tool is available.
Give the answer in one sentence. Say when the recipe leaves out the detail.""",
        )

        answer = agent.run("When do I add lime juice to galangal soup?")
        answer.raise_for_status()
        if not answer.references or not any(
            search.references for search in answer.references
        ):
            raise SystemExit(
                "No recipe retrieved. Try --traditional or check the index."
            )
        for search in answer.references:
            print("Search query:", search.query)
        print(answer.content)
