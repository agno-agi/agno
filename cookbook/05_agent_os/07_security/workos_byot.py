"""Read permissions from an existing WorkOS token using a local public key set."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from agno.os.middleware import JWTMiddleware
from fastapi import FastAPI

OS_ID = "workos-security-demo"


def app() -> FastAPI:
    if environ.get("JWT_VERIFICATION_KEY") or environ.get("JWT_JWKS_FILE"):
        raise ValueError("Use a fresh shell without other JWT verification keys.")
    agent = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra"
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
    )
    api = agent_os.get_app()
    api.add_middleware(
        JWTMiddleware,
        jwks_file=environ["WORKOS_JWKS_FILE"],
        algorithm="RS256",
        issuer=environ["WORKOS_ISSUER"],
        verify_audience=True,
        audience=environ["WORKOS_CLIENT_ID"],
        scopes_claim="permissions",
        admin_scope="agent_os:admin",
        authorization=True,
    )
    return api


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
