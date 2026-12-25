"""Disable legacy MCP transport sessions while keeping the agent's conversation history."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from fastapi import FastAPI


def create_app() -> FastAPI:
    db = SqliteDb(id="mcp-stateless-db", db_file="tmp/mcp_stateless.db")
    agent = Agent(
        id="stateless-agent",
        name="Stateless Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
        instructions="""\
Use the project details already supplied in this conversation.
If a detail is missing, ask for it.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-stateless-os",
        db=db,
        agents=[agent],
        # Modern MCP is already sessionless. This also covers legacy clients.
        mcp=MCPConfig(default_tools=True, stateless=True),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
