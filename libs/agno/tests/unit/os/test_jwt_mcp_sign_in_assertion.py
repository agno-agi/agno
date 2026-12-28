"""The API-token check refuses an MCP sign-in assertion.

Agno signs a sign-in assertion with the same OS key that verifies the AgentOS's API
tokens, and the assertion lives a minute. Its audience is the AgentOS's sign-in callback
URL, so the check refuses it whether or not audience verification is on, while an
ordinary token from the same key still passes.
"""

import time

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.os import AgentOS
from agno.os.authz import Authorization
from agno.os.middleware.jwt import JWTValidator
from agno.utils.cryptography import generate_rsa_keys

OS_ID = "sign-in-assertion-os"
CALLBACK_URL = "https://my-os.example.com/mcp-auth/agno/callback"
_AUDIENCE_CHECK = [False, True]
_AUDIENCE_CHECK_IDS = ["audience check off", "audience check on"]


@pytest.fixture(scope="module")
def key_pair():
    """One RS256 key pair as (private PEM, public PEM): Agno's key for this AgentOS."""
    return generate_rsa_keys()


def _token(private_key, **claims) -> str:
    now = int(time.time())
    payload = {"sub": "ada@example.com", "scopes": ["agents:read"], "iat": now, "exp": now + 60, **claims}
    return jwt.encode(payload, private_key, algorithm="RS256")


def _assertion(private_key) -> str:
    """A token shaped like the one Agno issues for MCP sign-in."""
    return _token(
        private_key,
        iss="agent-os-api",
        aud=CALLBACK_URL,
        email="ada@example.com",
        email_verified=True,
        nonce="a-sign-in-state",
        os_id="6f1c2a9e-3b4d-4e5f-8a7b-9c0d1e2f3a4b",
    )


@pytest.mark.parametrize("verify_audience", _AUDIENCE_CHECK, ids=_AUDIENCE_CHECK_IDS)
def test_validator_refuses_a_sign_in_assertion(key_pair, verify_audience):
    private_key, public_key = key_pair
    validator = JWTValidator(verification_keys=[public_key])
    expected_audience = OS_ID if verify_audience else None

    with pytest.raises(jwt.InvalidAudienceError):
        validator.validate_token(_assertion(private_key), expected_audience)
    ordinary = validator.validate_token(_token(private_key, aud=OS_ID), expected_audience)
    assert ordinary["sub"] == "ada@example.com"


def test_validator_without_signature_checks_refuses_it_too(key_pair):
    private_key, _ = key_pair
    validator = JWTValidator(validate=False)

    with pytest.raises(jwt.InvalidAudienceError):
        validator.validate_token(_assertion(private_key))
    assert validator.validate_token(_token(private_key, aud=OS_ID))["sub"] == "ada@example.com"


@pytest.mark.parametrize("verify_audience", _AUDIENCE_CHECK, ids=_AUDIENCE_CHECK_IDS)
def test_rest_api_refuses_a_sign_in_assertion_as_a_bearer(monkeypatch, key_pair, verify_audience):
    private_key, public_key = key_pair
    monkeypatch.setenv("JWT_VERIFICATION_KEY", public_key)
    agent_os = AgentOS(
        id=OS_ID,
        agents=[Agent(id="research", name="Research")],
        authorization=Authorization(verify_audience=verify_audience),
        telemetry=False,
    )
    client = TestClient(agent_os.get_app())

    refused = client.get("/agents", headers={"Authorization": f"Bearer {_assertion(private_key)}"})
    accepted = client.get("/agents", headers={"Authorization": f"Bearer {_token(private_key, aud=OS_ID)}"})

    assert refused.status_code == 401
    assert accepted.status_code == 200
