"""
Sync documentation and keep separate working notes
==================================================

AgentOS reads the documentation from a coordinated PostgreSQL page store.
The agent can take notes without changing the published pages.

Prerequisites: local PostgreSQL with pgvector, OPENAI_API_KEY for indexing and runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/27_filesystem/knowledge_fs.py
Try: Use --sync-pages to fetch and index the docs before serving. See README.md for costs.
"""

from agno.agent import Agent
from agno.fs import FileSystem
from agno.os import AgentOS
from fastapi import FastAPI


def app(*, sync_pages: bool = False) -> FastAPI:
    from agno.db.postgres import PostgresDb
    from agno.knowledge import Knowledge
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.vectordb.pgvector import PgVector

    db = PostgresDb(
        id="filesystem-db",
        db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
    )

    docs = FileSystem(db=db, namespace="product-docs", read_only=True)
    knowledge = Knowledge(
        content_db=db,
        page_store=docs,
        vector_db=PgVector(
            db=db,
            table_name="product_doc_vectors",
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )
    knowledge.setup()
    if sync_pages:
        report = knowledge.sync_pages(url="https://docs.agno.com/llms.txt")
        print(report.model_dump_json(indent=2))
        if report.status == "partial":
            raise RuntimeError("Some documentation pages could not be synchronized")

    agent = Agent(
        id="filesystem-agent",
        name="File System Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        filesystem=[docs, FileSystem(db=db, namespace="working-notes")],
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the documentation for Agno questions and cite the pages you used.
If the index is empty, say so. Save requested notes in working-notes.
""",
    )
    agent_os = AgentOS(
        id="filesystem-os",
        description="Search indexed product docs and keep separate working notes.",
        db=db,
        agents=[agent],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    from argparse import ArgumentParser
    from functools import partial

    import uvicorn

    parser = ArgumentParser(description="Serve the local documentation index.")
    parser.add_argument(
        "--sync-pages",
        action="store_true",
        help="Download the documentation, update the page store and pay for embeddings.",
    )
    args = parser.parse_args()
    uvicorn.run(
        partial(app, sync_pages=args.sync_pages),
        factory=True,
        host="127.0.0.1",
        port=7777,
    )
