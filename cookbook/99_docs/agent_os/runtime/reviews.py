"""Keep review conversations and traces in the same local database."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    reviewer = Agent(
        id="code-reviewer",
        model="openai:gpt-6.1-terra",
        instructions="Review the supplied diff for bugs and missing tests.",
        add_history_to_context=True,
        num_history_runs=3,
    )
    db = SqliteDb(db_file="reviews.db")
    return AgentOS(agents=[reviewer], db=db, tracing=True, telemetry=False).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
