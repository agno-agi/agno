"""Keep background turns in order within a session while other sessions run."""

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
        name="Ordered Agent",
        id="ordered-agent",
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
    )

    agent_os = AgentOS(
        telemetry=False,
        description="AgentOS durable queue with one live run per session",
        agents=[agent],
        db=db,
        queue=QueueConfig(
            durable=True,  # the queue table lives in the Postgres above
            queue_per_session=True,
            max_concurrency=8,  # per replica, across sessions
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app(), host="127.0.0.1", port=7777)
