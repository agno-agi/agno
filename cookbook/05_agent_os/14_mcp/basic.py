"""
Serve AgentOS over MCP
======================

Run this file with OPENAI_API_KEY set. In another terminal, run mcp_client.py
to continue or cancel a simulated service restart.
"""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI


@tool(requires_confirmation=True)
def restart_service(service: str) -> str:
    """Simulate restarting a service after confirmation."""
    return f"Simulated restart of {service}."


def app() -> FastAPI:
    db = SqliteDb(id="mcp-basic-db", db_file="tmp/mcp_basic.db")
    agent = Agent(
        id="operations-agent",
        name="Operations Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[restart_service],
        instructions="""\
When asked to restart a service, call restart_service with the service name.
The tool asks for confirmation. Report the simulation result afterwards.""",
    )
    return AgentOS(id="mcp-basic-os", db=db, agents=[agent], mcp=True).get_app()


if __name__ == "__main__":
    uvicorn.run(app(), host="127.0.0.1", port=7777)
