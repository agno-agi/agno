"""
Secure and scope an AgentOS MCP server
======================================

Set the same private OS_SECURITY_KEY in both terminals. Set OPENAI_API_KEY
on the server. Run this file, then run it with --client in the second terminal
to make one request with a temporary service account.
"""

import argparse
import asyncio
import os
from uuid import uuid4

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, AgentOSSettings, MCPConfig
from fastapi import FastAPI
from fastmcp import Client

BASE_URL = "http://127.0.0.1:7777"
SERVICE_ACCOUNT_PREFIX = "secure-mcp-client-"


def authorize_service_account(user_id: str | None) -> bool:
    """Only service accounts for this integration may call MCP tools."""
    return bool(user_id and user_id.startswith(f"sa:{SERVICE_ACCOUNT_PREFIX}"))


def app(key: str) -> FastAPI:
    db = SqliteDb(id="secure-mcp-db", db_file="tmp/secure_mcp.db")
    agent = Agent(
        id="secure-assistant",
        name="Secure Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Answer authenticated callers concisely.",
    )
    hosts = os.getenv("MCP_ALLOWED_HOSTS", "").split(",")
    return AgentOS(
        id="secure-mcp-os",
        db=db,
        agents=[agent],
        settings=AgentOSSettings(os_security_key=key),
        mcp=MCPConfig(
            default_tools=True,
            include_tags={"core", "session"},
            exclude_tags={"session"},
            result_mode="full",
            authorize=authorize_service_account,
            allowed_hosts=[host.strip() for host in hosts if host.strip()],
        ),
    ).get_app()


async def call_scoped_tools(token: str) -> None:
    async with Client(f"{BASE_URL}/mcp", auth=token, timeout=120) as client:
        print(
            "Scoped tools:", ", ".join(tool.name for tool in await client.list_tools())
        )
        result = await client.call_tool(
            "run_agent",
            {"agent_id": "secure-assistant", "message": "What is a service account?"},
        )
        run = result.structured_content or {}
        print("Run:", run["run_id"], run["status"])
        print("Messages in the full result:", len(run.get("messages") or []))
        print(run.get("content"))


async def run_client(key: str) -> None:
    # Use the root key only to manage the account. MCP receives only its token.
    async with httpx.AsyncClient(
        base_url=BASE_URL, headers={"Authorization": f"Bearer {key}"}, timeout=30
    ) as http:
        created = await http.post(
            "/service-accounts",
            json={
                "name": f"{SERVICE_ACCOUNT_PREFIX}{uuid4().hex[:10]}",
                "expires_in_days": 1,
            },
        )
        created.raise_for_status()
        account = created.json()
        try:
            print("Service principal:", account["principal"])
            await call_scoped_tools(account["token"])
        finally:
            revoked = await http.delete(f"/service-accounts/{account['id']}")
            revoked.raise_for_status()
            print("Revoked the demo service account.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--client", action="store_true", help="Run one authenticated MCP session."
    )
    args = parser.parse_args()
    key = os.getenv("OS_SECURITY_KEY")
    if not key:
        parser.error("Set OS_SECURITY_KEY in both terminals.")
    if args.client:
        asyncio.run(run_client(key))
    else:
        uvicorn.run(app(key), host="127.0.0.1", port=7777)
