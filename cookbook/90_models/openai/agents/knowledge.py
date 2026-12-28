"""Index a local PDF in a development PgVector database and ask a question."""

from argparse import ArgumentParser
from hashlib import sha256
from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.pgvector import PgVector
from pypdf import PdfReader

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="A PDF with selectable text")
    parser.add_argument("question", help="A question the PDF can answer")
    args = parser.parse_args()
    if not args.pdf.is_file() or args.pdf.suffix.lower() != ".pdf":
        parser.error("Provide the path to a local PDF.")
    db_url = getenv("PGVECTOR_DB_URL")
    if not db_url:
        parser.error("Set PGVECTOR_DB_URL to a development database with pgvector.")

    pages = PdfReader(args.pdf).pages
    text = "\n\n".join(page.extract_text() for page in pages).strip()
    if not text:
        parser.error("The PDF has no selectable text.")

    # Keep each document in its own table so a new question can reuse its index.
    fingerprint = sha256(text.encode()).hexdigest()[:24]
    vectors = PgVector(
        table_name=f"cookbook_pdf_{fingerprint}",
        db_url=db_url,
        embedder=OpenAIEmbedder(),
    )
    knowledge = Knowledge(vector_db=vectors)
    knowledge.insert(text_content=text, skip_if_exists=True)
    if not vectors.get_count():
        raise RuntimeError("No text was indexed. Check the PDF and embedding setup.")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        add_knowledge_to_context=True,
        search_knowledge=False,
        instructions="""Answer using only the retrieved passages.
Quote the phrase that supports your answer.
If the answer is missing, say so.""",
    )
    result = agent.run(args.question)
    result.raise_for_status()
    print(result.content)
