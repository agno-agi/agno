"""Serve a local customer agent with a shared demo key and in-memory history."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    if not os.getenv("OS_SECURITY_KEY", "").strip():
        raise RuntimeError("Set OS_SECURITY_KEY before starting the local demo.")
    db = InMemoryDb()
    agent = Agent(
        id="customer-agent",
        name="Workshop desk",
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
        num_history_runs=5,
        enable_agentic_memory=True,
        instructions="""\
Help customers plan a workshop. Ask which topic they want to cover.
Save a preference only when asked. Do not claim to book anything.
""",
    )
    return AgentOS(
        agents=[agent],
        db=db,
        telemetry=False,
        cors_allowed_origins=["http://localhost:3000"],
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
