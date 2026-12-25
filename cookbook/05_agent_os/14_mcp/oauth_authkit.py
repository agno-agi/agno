"""Use WorkOS AuthKit to authorize MCP clients for AgentOS."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    from fastmcp.server.auth.providers.workos import AuthKitProvider

    if not os.getenv("AUTHKIT_DOMAIN") or not os.getenv("AGENTOS_URL"):
        raise ValueError(
            "Set AUTHKIT_DOMAIN and AGENTOS_URL to the tenant and AgentOS origins."
        )
    auth = AuthKitProvider(
        authkit_domain=os.environ["AUTHKIT_DOMAIN"],
        base_url=os.environ["AGENTOS_URL"],
    )
    db = SqliteDb(id="mcp-oauth-authkit-db", db_file="tmp/mcp_oauth_authkit.db")
    assistant = Agent(
        id="authkit-assistant",
        name="AuthKit Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Summarize the connector user's message in one sentence.
Keep the key decision and any due date.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-oauth-authkit-os",
        description="MCP connections use WorkOS AuthKit.",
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
