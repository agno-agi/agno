"""Ask the same recipe question with different PDF chunk boundaries."""

import argparse
from pathlib import Path
from uuid import uuid4

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path", type=Path, help="Local recipe PDF with selectable text."
    )
    parser.add_argument(
        "--strategy",
        choices=("fixed", "document", "recursive", "agentic"),
        default="fixed",
    )
    args = parser.parse_args()
    if not args.path.is_file() or args.path.suffix.lower() != ".pdf":
        parser.error("Provide a local recipe PDF.")

    from agno.agent import Agent
    from agno.knowledge.chunking.agentic import AgenticChunking
    from agno.knowledge.chunking.document import DocumentChunking
    from agno.knowledge.chunking.fixed import FixedSizeChunking
    from agno.knowledge.chunking.recursive import RecursiveChunking
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reader.pdf_reader import PDFReader
    from agno.vectordb.pgvector import PgVector

    strategies = {
        "fixed": FixedSizeChunking(chunk_size=1000, overlap=0),
        "recursive": RecursiveChunking(chunk_size=1000),
        "document": DocumentChunking(chunk_size=1000),
        "agentic": AgenticChunking(model="openai:gpt-6.1-terra", max_chunk_size=1000),
    }
    reader = PDFReader(
        split_on_pages=False,
        chunking_strategy=strategies[args.strategy],
    )
    store = PgVector(
        table_name=f"recipes_{uuid4().hex[:24]}",
        db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
    )
    if store.exists():
        raise SystemExit(
            "The generated table already exists. Run again for a new name."
        )
    print("Development table:", store.table_name)
    knowledge = Knowledge(vector_db=store)
    try:
        knowledge.insert(path=str(args.path), reader=reader)
        count = store.get_count()
        if not count:
            raise SystemExit("No recipes indexed. Check the PDF and OPENAI_API_KEY.")
        print(f"{args.strategy} produced {count} chunks")
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            instructions="""\
Search the recipe book before answering.
Use only the retrieved text and name the recipe.""",
        )
        answer = agent.run("How do I make Thai curry?")
        answer.raise_for_status()
        if not answer.references:
            raise SystemExit("No recipe retrieved.")
        print(answer.content)
    finally:
        store.drop()
