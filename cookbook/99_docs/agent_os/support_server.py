"""Serve a support agent that remembers conversations and records local traces."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(db_file="tmp/support.db")
    support = Agent(
        id="support",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""Answer product questions using the information the user provides.
Ask for missing details before suggesting a solution.""",
        add_history_to_context=True,
    )
    return AgentOS(agents=[support], db=db, tracing=True).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
