"""Serve a ticket reviewer for the weekly schedule in the AgentOS guide."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from fastapi import FastAPI


def open_tickets() -> list[dict]:
    """Return two sample tickets and their ages in days."""
    return [{"id": 42, "days_open": 9}, {"id": 57, "days_open": 2}]


def app() -> FastAPI:
    db = PostgresDb(db_url=environ["AGENTOS_DEMO_DB_URL"])
    reviewer = Agent(
        id="ticket-review",
        model="openai:gpt-6.1-terra",
        tools=[open_tickets],
        instructions="""\
Call open_tickets to find the current ticket ages.
Apply the requested age limit and report matching IDs with their ages.
""",
        db=db,
    )
    agent_os = AgentOS(
        id="weekly-ticket-review",
        agents=[reviewer],
        db=db,
        tracing=True,
        scheduler=True,
        scheduler_poll_interval=15,
        scheduler_base_url="http://127.0.0.1:7777",
        telemetry=False,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
