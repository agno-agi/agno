"""Serve a data agent with personal learning or a shared warehouse knowledge store."""

import argparse
import os

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge.knowledge import Knowledge
from agno.learn import LearningMachine
from agno.os import AgentOS
from agno.vectordb.pgvector import PgVector
from data_agent import connections
from fastapi import FastAPI


def create_app(*, shared: bool = False) -> FastAPI:
    if not os.getenv("OS_SECURITY_KEY", "").strip():
        raise RuntimeError("Set OS_SECURITY_KEY before starting the service.")
    app_url, warehouse = connections()
    db = PostgresDb(db_url=app_url)
    learning: bool | LearningMachine = True
    if shared:
        learning = LearningMachine(
            knowledge=Knowledge(
                vector_db=PgVector(
                    table_name="tutorial_warehouse_learnings", db_url=app_url
                )
            ),
        )
    agent = Agent(
        id="data-agent",
        name="Data Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[warehouse],
        learning=learning,
        add_history_to_context=True,
        instructions="""\
Answer analytics questions with read-only SELECT queries.
Use the subscriptions table and include the query and its result.
Never save customer rows, identifiers or credentials as learnings.""",
    )
    return AgentOS(agents=[agent], db=db, telemetry=False).get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--shared",
        action="store_true",
        help="Share saved rules across users of this demo.",
    )
    args = parser.parse_args()
    uvicorn.run(create_app(shared=args.shared), host="127.0.0.1", port=7777)
