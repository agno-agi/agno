"""Serve an Agno Docs assistant over MCP, optionally as a single tool."""

import argparse

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from agno.tools.mcp import MCPTools
from fastapi import FastAPI


def create_app(*, as_tool: bool = False) -> FastAPI:
    db = SqliteDb(db_file="tmp/docs_agent.db")
    assistant = Agent(
        id="docs-agent",
        name="Agno Docs Agent",
        model="openai:gpt-6.1-terra",
        tools=[MCPTools(url="https://mcp.agno.com", include_tools=["search_docs"])],
        instructions="""\
Search the Agno documentation before answering.
Include a short example when useful and link to the pages you used.
""",
        db=db,
        add_history_to_context=True,
    )

    if as_tool:
        ask_docs = assistant.as_tool(
            name="ask_docs",
            description="Search the Agno documentation and answer a question with sources.",
        )
        mcp = MCPConfig(tools=[ask_docs])
    else:
        mcp = MCPConfig(default_tools=True)

    agent_os = AgentOS(agents=[assistant], db=db, mcp=mcp, telemetry=False)
    return agent_os.get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-tool", action="store_true", help="Publish only ask_docs.")
    args = parser.parse_args()
    uvicorn.run(create_app(as_tool=args.as_tool), host="127.0.0.1", port=7777)
