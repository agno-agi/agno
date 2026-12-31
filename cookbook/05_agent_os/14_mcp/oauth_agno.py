"""Use Agno sign-in for MCP connections to a registered AgentOS."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, AgentOSAuth
from fastapi import FastAPI


def create_app() -> FastAPI:
    auth = AgentOSAuth.from_env()
    db = SqliteDb(id="mcp-oauth-agno-db", db_file="tmp/mcp_oauth_agno.db")
    assistant = Agent(
        id="signed-in-assistant",
        name="Signed-in Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Summarize the connector user's message in one sentence.
Keep the key decision and any due date.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-oauth-agno-os",
        description="MCP connections use Agno.",
        db=db,
        agents=[assistant],
        mcp=True,
        mcp_auth=auth,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
