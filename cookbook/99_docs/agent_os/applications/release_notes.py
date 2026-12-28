"""Serve three release notes so you can filter a search by status and year."""

from argparse import ArgumentParser
from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge.knowledge import Knowledge
from agno.os import AgentOS
from agno.vectordb.pgvector import PgVector
from fastapi import FastAPI


def create_app(*, seed: bool = False) -> FastAPI:
    db = PostgresDb(
        db_url=environ["AGENTOS_DEMO_DB_URL"], knowledge_table="demo_release_contents"
    )
    index = PgVector(db=db, table_name="demo_release_vectors")
    notes = Knowledge(name="Release notes", content_db=db, vector_db=index)
    if seed:
        for status, year, change in [
            ("published", 2023, "Added API keys."),
            ("published", 2024, "Added API pagination."),
            ("draft", 2024, "Proposed API batching."),
        ]:
            notes.insert(
                name=f"{year} {status}",
                text_content=change,
                metadata={"status": status, "year": year},
                skip_if_exists=True,
            )
        if index.get_count() != 3:
            raise SystemExit(
                "Expected three notes. Check the database and embedding key."
            )

    agent = Agent(
        id="release-notes",
        model="openai:gpt-6.1-terra",
        knowledge=notes,
        instructions="""\
Search the release notes before answering. Use only the returned passages.
Cite the name of each matching note and say if none match.
""",
    )
    return AgentOS(agents=[agent], telemetry=False).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", help="Embed three sample notes.")
    uvicorn.run(create_app(seed=parser.parse_args().seed), host="127.0.0.1", port=7777)
