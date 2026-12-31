"""Save sessions in SQLite and send trace batches to a development ClickHouse database."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tracing import setup_tracing
from fastapi import FastAPI


def app() -> FastAPI:
    for name in ("CLICKHOUSE_USER", "CLICKHOUSE_PASSWORD", "CLICKHOUSE_DATABASE"):
        if not environ.get(name):
            raise ValueError(f"Set {name} for a disposable ClickHouse database.")

    from agno.db.clickhouse import ClickhouseDb

    sessions = SqliteDb(
        id="clickhouse-primary", db_file="tmp/observability_clickhouse_primary.db"
    )
    traces = ClickhouseDb(
        id="clickhouse-traces",
        host=environ.get("CLICKHOUSE_HOST", "127.0.0.1"),
        port=int(environ.get("CLICKHOUSE_PORT", "8123")),
        username=environ["CLICKHOUSE_USER"],
        password=environ["CLICKHOUSE_PASSWORD"],
        database=environ["CLICKHOUSE_DATABASE"],
    )
    setup_tracing(
        db=traces,
        batch_processing=True,
        max_queue_size=2048,
        max_export_batch_size=512,
        schedule_delay_millis=1000,
    )

    agent = Agent(
        id="clickhouse-traced-agent",
        name="ClickHouse Traced Agent",
        model="openai:gpt-6.1-terra",
        db=sessions,
        instructions="Answer in one short sentence.",
    )
    # Register the trace store on the OS and the session store on the agent.
    agent_os = AgentOS(id="clickhouse-tracing-os", db=traces, agents=[agent])
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
