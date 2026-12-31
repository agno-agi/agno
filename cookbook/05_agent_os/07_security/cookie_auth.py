"""Set and clear a secure, HTTP-only reader cookie on a local HTTPS server."""

from os import environ
from secrets import token_hex

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, create_dev_token
from agno.os.middleware import JWTMiddleware, TokenSource
from fastapi import FastAPI, Response

OS_ID = "cookie-security-demo"
COOKIE_NAME = "agent_os_token"


def app() -> FastAPI:
    if environ.get("JWT_VERIFICATION_KEY") or environ.get("JWT_JWKS_FILE"):
        raise ValueError("Use a fresh shell without other JWT verification keys.")
    key = token_hex(32)
    routes = FastAPI()

    # Stand in for a completed sign-in. Anyone on this demo can obtain read access.
    @routes.post("/auth/cookie")
    async def sign_in(response: Response) -> dict[str, str]:
        token = create_dev_token(
            "cookie-user",
            secret=key,
            audience=OS_ID,
            scopes=["agents:read"],
            expires_in=900,
        )
        response.set_cookie(
            COOKIE_NAME,
            token,
            secure=True,
            httponly=True,
            samesite="strict",
            max_age=900,
        )
        return {"message": "Reader cookie set"}

    @routes.delete("/auth/cookie")
    async def sign_out(response: Response) -> dict[str, str]:
        response.delete_cookie(
            COOKIE_NAME, secure=True, httponly=True, samesite="strict"
        )
        return {"message": "Reader cookie cleared"}

    agent = Agent(
        id="profile-agent", name="Profile Agent", model="openai:gpt-6.1-terra"
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
        base_app=routes,
    )
    api = agent_os.get_app()
    api.add_middleware(
        JWTMiddleware,
        verification_keys=[key],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        token_source=TokenSource.COOKIE,
        cookie_name=COOKIE_NAME,
        authorization=True,
        excluded_route_paths=["/auth/cookie", "/health"],
    )
    return api


if __name__ == "__main__":
    uvicorn.run(
        app,
        factory=True,
        host="127.0.0.1",
        port=7777,
        ssl_certfile=environ["DEMO_TLS_CERT"],
        ssl_keyfile=environ["DEMO_TLS_KEY"],
    )
