"""Persist a background run in PostgreSQL and inspect its status after a restart."""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, QueueConfig
from fastapi import FastAPI


def app() -> FastAPI:
    url = getenv("DATABASE_URL")
    if not url:
        raise SystemExit("Set DATABASE_URL to a dedicated demo PostgreSQL database.")
    if not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY before starting the queue worker.")

    db = PostgresDb(db_url=url)
    agent = Agent(
        name="Durable Agent",
        id="durable-agent",
        model="openai:gpt-6.1-terra",
        description="An agent whose background runs survive crashes and deploys",
        db=db,
    )

    agent_os = AgentOS(
        description="AgentOS with a durable job queue",
        agents=[agent],
        db=db,
        queue=QueueConfig(
            durable=True,  # queue table lives in the Postgres above
            max_concurrency=8,  # per replica
            max_queue_depth=1000,  # global bound -> 429 beyond it
            # A crashed attempt can already have performed external work.
            # Retrying it automatically could repeat those effects.
            max_attempts=1,
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app(), host="127.0.0.1", port=7777)
