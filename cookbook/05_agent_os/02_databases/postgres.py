"""Compare sync and async PostgreSQL persistence for the same agent."""

from os import getenv

from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.db.postgres import AsyncPostgresDb, PostgresDb

    db: AsyncPostgresDb | PostgresDb
    if getenv("AGENTOS_USE_ASYNC_POSTGRES", "false").lower() == "true":
        db = AsyncPostgresDb(
            id="agent-os-postgres-async",
            db_url="postgresql+psycopg_async://ai:ai@localhost:5532/ai",
        )
    else:
        db = PostgresDb(
            id="agent-os-postgres-sync",
            db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
        )

    postgres_agent = Agent(
        id="postgres-agent",
        name="Postgres Agent",
        model="openai:gpt-6.1-terra",
        instructions="Answer questions concisely.",
    )

    agent_os = AgentOS(
        id="postgres-agent-os",
        description="AgentOS backed by sync or async Postgres.",
        db=db,
        agents=[postgres_agent],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
