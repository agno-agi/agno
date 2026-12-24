"""Verify a local issuer's RS256 token using only its public key."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, Authorization, create_dev_token
from agno.utils.cryptography import generate_rsa_keys
from fastapi import FastAPI

OS_ID = "asymmetric-security-demo"


def reader_token(private_key: str) -> str:
    """Sign a temporary token on behalf of a local issuer."""
    return create_dev_token(
        "reader",
        secret=private_key,
        algorithm="RS256",
        audience=OS_ID,
        scopes=["agents:read"],
        expires_in=900,
    )


def app(public_key: str) -> FastAPI:
    agent = Agent(
        id="security-agent", name="Security Agent", model="openai:gpt-6.1-terra"
    )
    authz = Authorization(
        verification_keys=[public_key],
        algorithm="RS256",
        verify_audience=True,
        audience=OS_ID,
    )

    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if environ.get("JWT_VERIFICATION_KEY") or environ.get("JWT_JWKS_FILE"):
        raise ValueError("Use a fresh shell without other JWT verification keys.")
    private_key, public_key = generate_rsa_keys()
    print("Temporary reader token")
    print(reader_token(private_key))
    uvicorn.run(app(public_key), host="127.0.0.1", port=7777)
