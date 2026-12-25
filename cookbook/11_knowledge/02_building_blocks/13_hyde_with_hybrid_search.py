"""Keep the original words alongside a hypothetical answer in hybrid search."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.query_transformer.hyde import HyDE
from agno.models.openai import OpenAIResponses
from agno.vectordb.pgvector import PgVector
from agno.vectordb.search import SearchType

NOTES = [
    (
        "refund-policy",
        "This policy explains when a refund request is approved and which team owns the "
        "decision for orders above the standard threshold.",
    ),
    (
        "q3-support-review",
        "Customers waited an average of six days for money back last quarter because "
        "approvals queued behind a single reviewer in the billing team.",
    ),
    (
        "shipping",
        "Orders ship within two business days, and tracking is emailed once the carrier "
        "scans the parcel.",
    ),
]

QUERY = "Why are refunds slow?"


if __name__ == "__main__":
    vector_db = PgVector(
        table_name=f"hyde_hybrid_{uuid4().hex[:24]}",
        db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
        search_type=SearchType.hybrid,
    )
    if vector_db.exists():
        raise SystemExit(
            "The generated table already exists. Run again to choose a new name."
        )
    print("Development table:", vector_db.table_name)
    transformer = HyDE(model=OpenAIResponses(id="gpt-6.1-terra"), include_query=True)
    knowledge = Knowledge(vector_db=vector_db, query_transformer=transformer)

    async def main() -> None:
        for name, text in NOTES:
            await knowledge.ainsert(text_content=text, name=name)
        if vector_db.get_count() != len(NOTES):
            raise SystemExit(
                "Expected three notes. Check the database and OPENAI_API_KEY."
            )

        plain = Knowledge(vector_db=vector_db)
        original = await plain.asearch(QUERY, max_results=3)
        # Generate once so the printed text is the exact input to both search methods.
        combined = await transformer.atransform(QUERY)
        print("Hybrid search text:", combined)
        rewritten = await plain.asearch(combined, max_results=3)
        for label, results in (
            ("Question", original),
            ("Question and passage", rewritten),
        ):
            print(label)
            for doc in results:
                print(f"  {doc.name}: {doc.content[:70]}...")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            instructions="""\
Search the notes before answering.
Base your answer on the retrieved notes and name the source.""",
        )
        answer = await agent.arun(QUERY)
        answer.raise_for_status()
        if not answer.references:
            raise SystemExit("No notes retrieved.")
        print(answer.content)

    try:
        asyncio.run(main())
    finally:
        vector_db.drop()
