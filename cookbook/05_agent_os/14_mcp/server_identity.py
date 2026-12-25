"""Give an MCP server a client-facing name, version and usage instructions."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from fastapi import FastAPI


def create_app() -> FastAPI:
    db = SqliteDb(id="mcp-server-identity-db", db_file="tmp/mcp_server_identity.db")
    support = Agent(
        id="support-agent",
        name="Support Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Acme's demo plan includes five seats and email support.
Answer from this plan description. Say when a detail is unknown.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-server-identity-os",
        name="Support AgentOS",
        version="1.4.0",
        description="Answers questions about Acme's demo plan.",
        db=db,
        agents=[support],
        mcp=MCPConfig(
            default_tools=True,
            name="Acme Support",
            version="1.4.0",
            instructions="""\
Use run_agent with support-agent for questions about Acme's plan.
Answer from the agent's reply and flag any unknowns.""",
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
