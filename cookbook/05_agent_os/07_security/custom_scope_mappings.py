"""Require an application scope to see config and two scopes to start a run."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from agno.os.middleware import JWTMiddleware
from fastapi import FastAPI

OS_ID = "custom-scope-demo"


def app() -> FastAPI:
    if environ.get("JWT_VERIFICATION_KEY") or environ.get("JWT_JWKS_FILE"):
        raise ValueError("Use a fresh shell without other JWT verification keys.")
    agent = Agent(
        id="security-agent", name="Security Agent", model="openai:gpt-6.1-terra"
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
    )
    api = agent_os.get_app()
    api.add_middleware(
        JWTMiddleware,
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        authorization=True,
        scope_mappings={
            "GET /config": ["app:read"],
            "POST /agents/*/runs": ["agents:run", "app:execute"],
            "GET /sessions": ["app:admin"],
        },
    )
    return api


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
