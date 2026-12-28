"""Serve an A2A lodging specialist using the OpenBNB MCP server."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI
from agno.tools.mcp import MCPTools


def create_app() -> FastAPI:
    db = SqliteDb(
        id="a2a-airbnb-db",
        db_file="tmp/a2a_airbnb.db",
    )

    airbnb_tools = MCPTools(
        command="npx -y @openbnb/mcp-server-airbnb",
        timeout_seconds=30,
    )

    airbnb_agent = Agent(
        id="airbnb-agent",
        name="Airbnb Agent",
        description="An A2A specialist for Airbnb accommodation searches.",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[airbnb_tools],
        instructions="""\
Call airbnb_search exactly once to find stays that match the request.
Use airbnb_listing_details only when more detail is needed.
If a tool returns an error, do not retry it; report the error and search URL.
Return a short shortlist with dates, prices, and listing links.""",
    )

    agent_os = AgentOS(
        id="a2a-airbnb-os",
        description="AgentOS serving the Airbnb specialist.",
        agents=[airbnb_agent],
        a2a_interface=True,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=7783)
