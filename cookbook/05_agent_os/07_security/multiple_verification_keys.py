"""Trust two signing keys and compare them with a key outside the rotation."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.os import AgentOS, Authorization, create_dev_token
from agno.utils.cryptography import generate_rsa_keys
from fastapi import FastAPI

OS_ID = "several-keys-demo"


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


def app() -> FastAPI:
    agent = Agent(
        id="security-agent", name="Security Agent", model="openai:gpt-6.1-terra"
    )
    authz = Authorization(
        # The verifier reads the comma-separated public keys from JWT_VERIFICATION_KEY.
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
    first, first_public = generate_rsa_keys()
    second, second_public = generate_rsa_keys()
    other, _ = generate_rsa_keys()
    environ["JWT_VERIFICATION_KEY"] = f"{first_public},{second_public}"

    for label, key in [
        ("First key", first),
        ("Second key", second),
        ("Untrusted key", other),
    ]:
        print(label)
        print(reader_token(key))
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
