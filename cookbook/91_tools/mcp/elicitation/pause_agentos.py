"""Pause a trip planner in AgentOS while its MCP tool asks two questions."""

import os
import sys
from pathlib import Path

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from fastapi import FastAPI
from mcp import StdioServerParameters


def create_app() -> FastAPI:
    Path("tmp").mkdir(exist_ok=True)
    db = SqliteDb(id="mcp-pause-db", db_file="tmp/mcp_pause_agentos.db")
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("pause_server.py").resolve())],
    )
    trips = MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["plan_trip"],
        pause_on_elicitation=True,
    )
    planner = Agent(
        id="trip-agent",
        name="Trip Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[trips],
        instructions="""\
Call plan_trip with the destination. Let the tool ask for trip details.
Report the itinerary it returns, or say the traveler declined.""",
    )

    agent_os = AgentOS(
        id="mcp-pause-os",
        description=__doc__,
        agents=[planner],
        telemetry=False,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
