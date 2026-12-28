"""Ask about a local recipe PDF using pages, semantic chunks or Docling."""

import argparse
import asyncio
from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Local PDF with selectable text.")
    parser.add_argument(
        "--question", default="Which ingredients go into Massaman curry?"
    )
    parser.add_argument(
        "--async",
        action="store_true",
        dest="use_async",
        help="Await ingestion and the agent run.",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--semantic",
        action="store_true",
        help="Group related sentences across page breaks.",
    )
    modes.add_argument(
        "--docling",
        action="store_true",
        help="Convert the PDF to Markdown with Docling.",
    )
    args = parser.parse_args()
    if not args.path.is_file() or args.path.suffix.lower() != ".pdf":
        parser.error("Provide the path to a local PDF.")

    from agno.knowledge.reader.base import Reader
    from agno.run.agent import RunOutput
    from agno.vectordb.chroma import ChromaDb

    store = ChromaDb(collection="recipes")
    reader: Reader
    if args.docling:
        from agno.knowledge.reader.docling_reader import DoclingReader

        reader = DoclingReader(output_format="markdown")
    else:
        from agno.knowledge.reader.pdf_reader import PDFReader

        if args.semantic:
            from agno.knowledge.chunking.semantic import SemanticChunking

            reader = PDFReader(
                split_on_pages=False,
                chunking_strategy=SemanticChunking(
                    embedder=store.embedder, chunk_size=500
                ),
            )
        else:
            reader = PDFReader(split_on_pages=True, chunk_size=1000)
    knowledge = Knowledge(vector_db=store)
    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the recipe book before answering.
Use only the retrieved text and say if a detail is missing.""",
    )

    def show_count() -> None:
        count = store.get_count()
        if not count:
            raise SystemExit("No text indexed. Check the PDF and OPENAI_API_KEY.")
        print("Indexed chunks:", count)

    if args.use_async:

        async def ask_async() -> RunOutput:
            await knowledge.ainsert(path=str(args.path), reader=reader)
            show_count()
            return await agent.arun(args.question)

        answer = asyncio.run(ask_async())
    else:
        knowledge.insert(path=str(args.path), reader=reader)
        show_count()
        answer = agent.run(args.question)
    answer.raise_for_status()
    if not answer.references:
        raise SystemExit("No passage retrieved.")
    print("Search query:", answer.references[0].query)
    print(answer.content)
