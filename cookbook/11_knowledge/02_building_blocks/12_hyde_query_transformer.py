"""Compare searching with a question and searching with a hypothetical answer."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.query_transformer.hyde import HyDE
from agno.vectordb.pgvector import PgVector

NOTES = [
    (
        "revenue-policy",
        "This document explains how revenue is recognised, and when a drop in revenue "
        "must be reported to the finance committee.",
    ),
    (
        "q3-review",
        "Enterprise renewals slipped last quarter as three large accounts delayed "
        "signing, and churn in the mid market ran higher than forecast.",
    ),
    (
        "hiring",
        "Headcount grew by 40, concentrated in the platform and support teams.",
    ),
]

QUERY = "Why did revenue drop?"


if __name__ == "__main__":
    vector_db = PgVector(
        table_name=f"hyde_{uuid4().hex[:24]}",
        db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
    )
    if vector_db.exists():
        raise SystemExit(
            "The generated table already exists. Run again to choose a new name."
        )
    print("Development table:", vector_db.table_name)
    transformer = HyDE()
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
        rewritten = await knowledge.asearch(QUERY, max_results=3)
        for label, results in (
            ("Question", original),
            ("Hypothetical answer", rewritten),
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
