"""Inspect verified profile claims in request state and use them in an agent tool."""

from os import environ
from typing import Any

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from agno.os.middleware import JWTMiddleware
from agno.run import RunContext
from fastapi import FastAPI, Request

OS_ID = "claims-security-demo"


def get_user_details(run_context: RunContext) -> dict[str, Any]:
    """Return the trusted profile claims injected into the run context."""
    dependencies = run_context.dependencies or {}
    return {
        "name": dependencies.get("name"),
        "email": dependencies.get("email"),
        "roles": dependencies.get("roles", []),
    }


def app() -> FastAPI:
    if environ.get("JWT_VERIFICATION_KEY") or environ.get("JWT_JWKS_FILE"):
        raise ValueError("Use a fresh shell without other JWT verification keys.")
    routes = FastAPI()

    @routes.get("/whoami")
    async def whoami(request: Request) -> dict[str, Any]:
        return {
            "user_id": request.state.user_id,
            "audience": request.state.audience,
            "dependencies": request.state.dependencies,
            "session_state": request.state.session_state,
        }

    agent = Agent(
        id="profile-agent",
        name="Profile Agent",
        model="openai:gpt-6.1-terra",
        tools=[get_user_details],
        instructions="Use get_user_details when asked about the authenticated user.",
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
        base_app=routes,
    )
    api = agent_os.get_app()
    api.add_middleware(
        JWTMiddleware,
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        dependencies_claims=["name", "email", "roles"],
        session_state_claims=["organization_id"],
    )
    return api


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
