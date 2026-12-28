"""Pause a Calendar Agent run in AgentOS while the user opens a local link."""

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
    db = SqliteDb(id="mcp-link-db", db_file="tmp/mcp_link_agentos.db")
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("link_server.py").resolve())],
        env={"LINK_SERVER_PORT": os.getenv("LINK_SERVER_PORT", "8765")},
    )
    calendar = MCPTools(
        transport="stdio",
        server_params=server,
        include_tools=["connect_calendar"],
        pause_on_elicitation=True,
    )
    calendar_agent = Agent(
        id="calendar-agent",
        name="Calendar Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[calendar],
        instructions="""\
Call connect_calendar when the user asks to connect their calendar.
Let the tool handle sign-in. Report whether the connection succeeded or was declined.""",
    )
    agent_os = AgentOS(
        id="mcp-link-os",
        description=__doc__,
        agents=[calendar_agent],
        telemetry=False,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
