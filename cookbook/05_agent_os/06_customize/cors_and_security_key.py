"""Serve a private AgentOS and allow requests from one browser origin.

Set OS_SECURITY_KEY before starting the server. Set RUNTIME_ENV=prod to
disable the API explorer and OpenAPI schema.
"""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, AgentOSSettings
from fastapi import FastAPI


def app() -> FastAPI:
    security_key = os.getenv("OS_SECURITY_KEY")
    if not security_key:
        raise ValueError("Set OS_SECURITY_KEY before starting the server.")

    agent = Agent(
        id="secured-agent",
        name="Secured Agent",
        model="openai:gpt-6.1-terra",
    )
    agent_os = AgentOS(
        id="cors-security-os",
        db=SqliteDb(id="cors-security-db", db_file="tmp/agent_os_cors_security.db"),
        agents=[agent],
        cors_allowed_origins=["https://console.example.com"],
        settings=AgentOSSettings(os_security_key=security_key),
        docs_enabled=os.getenv("RUNTIME_ENV", "dev") == "dev",
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
