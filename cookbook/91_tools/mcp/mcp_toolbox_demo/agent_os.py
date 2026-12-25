"""Serve a local AgentOS hotel assistant with two read-only database tools."""

import os

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    from agno.tools.mcp_toolbox import MCPToolbox

    searches = MCPToolbox(
        url="http://127.0.0.1:5001",
        toolsets=["hotel-management"],
        include_tools=["search-hotels-by-name", "search-hotels-by-location"],
    )
    agent = Agent(
        id="hotel-assistant",
        name="Hotel Assistant",
        model="openai:gpt-6.1-terra",
        tools=[searches],
        instructions="""\
Search the sample hotels by name or location before answering.
Give IDs, names and price tiers. Report missing data honestly.
This assistant cannot book, cancel or update a reservation.""",
    )
    return AgentOS(name="Hotel Assistant", agents=[agent], telemetry=False).get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
