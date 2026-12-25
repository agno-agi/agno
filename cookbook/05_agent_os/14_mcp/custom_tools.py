"""Expose one MCP tool that passes a workspace question to an agent."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from agno.tools import tool
from fastapi import FastAPI


def create_app() -> FastAPI:
    db = SqliteDb(id="mcp-custom-tools-db", db_file="tmp/mcp_custom_tools.db")
    workspace = Agent(
        id="workspace-agent",
        name="Workspace Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
The demo workspace has quiet rooms on floor two and meeting rooms on floor three.
Answer from those facts. Say when a detail is unknown.""",
    )

    @tool(
        name="ask_workspace",
        title="Ask the Workspace Agent",
        description="Find the floor for a quiet room or a meeting room.",
        # The agent calls a hosted model and appends to a local session.
        annotations={
            "readOnlyHint": False,
            "destructiveHint": False,
            "openWorldHint": True,
        },
    )
    async def ask_workspace(question: str, user_id: str | None = None) -> str:
        """AgentOS supplies the caller identity when authenticated."""
        response = await workspace.arun(question, user_id=user_id)
        response.raise_for_status()
        return response.get_content_as_string()

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-custom-tools-os",
        db=db,
        agents=[workspace],
        mcp=MCPConfig(tools=[ask_workspace]),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
