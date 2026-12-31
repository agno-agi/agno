"""Serve an agent, refresh daily usage at /metrics/refresh and inspect /metrics."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(id="observability-metrics-db", db_file="tmp/observability_metrics.db")
    agent = Agent(
        id="metrics-agent",
        name="Metrics Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Answer in one short sentence.",
    )
    agent_os = AgentOS(id="observability-metrics-os", db=db, agents=[agent])
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
