"""Pause the planning step of an AgentOS workflow to collect two MCP answers."""

import os
import sys
from pathlib import Path

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow
from fastapi import FastAPI
from mcp import StdioServerParameters


def create_app() -> FastAPI:
    Path("tmp").mkdir(exist_ok=True)
    db = SqliteDb(
        id="mcp-workflow-pause-db", db_file="tmp/mcp_workflow_pause_agentos.db"
    )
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
        id="trip-planner",
        name="Trip Planner",
        model="openai:gpt-6.1-terra",
        tools=[trips],
        instructions="""\
Call plan_trip with the destination. Let the tool ask for trip details.
Report the itinerary it returns, or say the traveler declined.""",
    )
    workflow = Workflow(
        id="trip-workflow",
        name="Trip Workflow",
        steps=[Step(name="Plan", agent=planner)],
        db=db,
    )
    agent_os = AgentOS(
        id="mcp-workflow-pause-os",
        description=__doc__,
        workflows=[workflow],
        telemetry=False,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
