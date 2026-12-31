"""Let AgentOS issue MCP tokens after a connector user enters the shared secret."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, AgentOSBuiltinAuth
from fastapi import FastAPI


def create_app() -> FastAPI:
    auth = AgentOSBuiltinAuth.from_env()
    db = SqliteDb(id="mcp-oauth-builtin-db", db_file="tmp/mcp_oauth_builtin.db")
    assistant = Agent(
        id="oauth-assistant",
        name="OAuth Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Summarize the connector user's message in one sentence.
Keep the key decision and any due date.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-oauth-builtin-os",
        description="MCP connections use the built-in authorization server.",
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
