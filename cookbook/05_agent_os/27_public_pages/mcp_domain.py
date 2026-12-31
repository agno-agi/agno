"""Serve one MCP tool at a dedicated hostname and the native endpoint."""

import argparse

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, MCPConfig
from fastapi import FastAPI


def documentation_home() -> str:
    """Return the documentation homepage."""
    return "https://docs.example.com"


def app() -> FastAPI:
    agent = Agent(id="docs", model="openai:gpt-6.1-terra")
    agent_os = AgentOS(
        telemetry=False,
        agents=[agent],
        name="Documentation MCP",
        mcp=MCPConfig(
            tools=[documentation_home],
            default_tools=False,
            stateless=True,
            root_host="mcp.example.com",
            server_card_url="https://mcp.example.com",
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Build the app without starting the server.",
    )
    args = parser.parse_args()
    application = app()
    if args.check:
        print("MCP serves documentation_home at mcp.example.com and /mcp.")
    else:
        uvicorn.run(application, host="127.0.0.1", port=8000)
