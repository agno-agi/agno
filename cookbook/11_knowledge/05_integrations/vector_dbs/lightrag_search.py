"""Ask a LightRAG server for a sourced answer or upload one document."""

import argparse
import asyncio
from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lightrag import LightRag


async def upload(store: LightRag, pdf: Path | None, topic: str | None) -> None:
    if pdf:
        document_id = await store.insert_file_bytes(
            file_content=pdf.read_bytes(),
            filename=pdf.name,
            content_type="application/pdf",
            send_metadata=True,
        )
    elif topic:
        from agno.knowledge.reader.wikipedia_reader import WikipediaReader

        articles = await WikipediaReader(chunk=False, auto_suggest=False).async_read(
            topic
        )
        if not articles:
            raise SystemExit("No Wikipedia summary found. Try the exact article title.")
        document_id = await store.insert_text(
            file_source=topic, text=articles[0].content
        )
    else:
        raise SystemExit("Provide a PDF or a Wikipedia article title.")

    if not document_id:
        raise SystemExit("No document ID returned. Check LightRAG before retrying.")
    print("LightRAG document:", document_id)
    print("Wait for indexing on the server, then run again with --question.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", action="store_true", dest="use_async", help="Await the agent query."
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--question", default="What skills does Jordan Mitchell have?")
    action.add_argument(
        "--upload-pdf", type=Path, help="Send one PDF to the server and exit."
    )
    action.add_argument(
        "--upload-topic", help="Send a Wikipedia summary to the server and exit."
    )
    args = parser.parse_args()

    store = LightRag(
        server_url=getenv("LIGHTRAG_SERVER_URL", "http://localhost:9621").rstrip("/"),
        api_key=getenv("LIGHTRAG_API_KEY"),
    )
    if args.upload_pdf or args.upload_topic is not None:
        if args.upload_pdf and (
            not args.upload_pdf.is_file() or args.upload_pdf.suffix.lower() != ".pdf"
        ):
            parser.error("--upload-pdf expects a local PDF file.")
        asyncio.run(upload(store, args.upload_pdf, args.upload_topic))
    else:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=Knowledge(vector_db=store),
            search_knowledge=True,
            instructions="""\
Search LightRAG before answering. Use only the retrieved information.
If the sources do not answer the question, say so.""",
        )
        if args.use_async:
            answer = asyncio.run(agent.arun(args.question))
        else:
            answer = agent.run(args.question)

        answer.raise_for_status()
        if not answer.references:
            raise SystemExit(
                "No LightRAG result. Check the server and indexing status."
            )
        print(answer.content)
        for match in answer.references:
            print("Search query:", match.query)
            for doc in match.references or []:
                if isinstance(doc, dict):
                    print("References:", doc.get("meta_data", {}).get("references", []))
