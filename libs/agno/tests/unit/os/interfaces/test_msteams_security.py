import asyncio
import json
import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

# The Teams SDK loads a .env from the working directory when it is first imported; these tests must not read one
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
pytest.importorskip("microsoft_teams.apps", reason="microsoft-teams-apps not installed")
os.environ.pop("PYTHON_DOTENV_DISABLED")

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException
from fastapi.testclient import TestClient

from agno.os.interfaces.msteams import security
from agno.os.interfaces.msteams.router import attach_routes

from .test_msteams_helpers import teams_credentials

APP_ID = "test-app-id"
SERVICE_URL = "https://svc/"


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def claims():
    return {
        "aud": APP_ID,
        "iss": "https://api.botframework.com",
        "exp": int(time.time()) + 600,
        "serviceurl": SERVICE_URL,
    }


def _token(key, claims, kid="test-kid"):
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


async def _validate(auth_header, app_id, service_url, channel_id=None):
    """The whole check the webhook runs: the token, then the activity it was issued for."""
    token = await security.verify_bot_framework_token(auth_header, app_id)
    matches = token is not None and security.token_matches_activity(token, service_url, channel_id)
    return token.claims if matches else None


def _app() -> FastAPI:
    router = APIRouter()
    with teams_credentials(APP_ID):
        attach_routes(router, agent=SimpleNamespace(id="agent", name="Agent", db=None))
    app = FastAPI()
    app.include_router(router)
    return app


@pytest.fixture
def jwks(signing_key, monkeypatch):
    key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    key.update(kid="test-kid", use="sig", endorsements=["msteams"])
    monkeypatch.setattr(security, "_jwk_client", security._BotFrameworkJWKClient(security._OPENID_METADATA_URL))
    monkeypatch.setattr(
        security, "_fetch_openid_metadata", MagicMock(return_value={"jwks_uri": "https://example.com/keys"})
    )

    # Stub the network fetch, not token decoding or the subclass's endorsement capture.
    def fetch_data(client):
        client._last_successful_fetch = time.monotonic()
        return {"keys": [key]}

    with patch("jwt.PyJWKClient.fetch_data", autospec=True, side_effect=fetch_data) as fetch:
        yield key, fetch


@pytest.mark.asyncio
@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer malformed", "Bearer x.y.z"])
async def test_invalid_header_rejected(header):
    assert await _validate(header, APP_ID, SERVICE_URL, "msteams") is None


@pytest.mark.asyncio
async def test_valid_signature_returns_claims(signing_key, claims, jwks):
    token = _token(signing_key, claims)
    for _ in range(2):
        assert await _validate(f"bearer {token}", APP_ID, SERVICE_URL, "msteams") == claims
    jwks[1].assert_called_once()
    security._fetch_openid_metadata.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"aud": "wrong"},
        {"iss": "wrong"},
        {"exp": 1},
        {"serviceurl": "https://other/"},
        *({field: None} for field in ["exp", "aud", "iss", "serviceurl"]),
    ],
)
async def test_invalid_or_missing_claims_rejected(signing_key, claims, jwks, change):
    # None removes the claim: every one of them is required
    claims.update(change)
    claims = {name: value for name, value in claims.items() if value is not None}
    token = _token(signing_key, claims)
    assert await _validate(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") is None


@pytest.mark.asyncio
async def test_missing_kid_rejected(signing_key, claims, jwks):
    token = jwt.encode(claims, signing_key, algorithm="RS256")
    assert await _validate(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") is None
    jwks[1].assert_not_called()


@pytest.mark.asyncio
async def test_metadata_without_uri_is_not_accepted(signing_key, claims, jwks):
    security._fetch_openid_metadata.return_value = {}
    assert await _validate(f"Bearer {_token(signing_key, claims)}", APP_ID, SERVICE_URL, "msteams") is None
    jwks[1].assert_not_called()


@pytest.mark.asyncio
async def test_bad_signature_rejected(claims, jwks):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = _token(other_key, claims)
    assert await _validate(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("expired_for,accepted", [(240, True), (360, False)])
async def test_expiry_is_accepted_only_within_five_minutes_of_leeway(signing_key, claims, jwks, expired_for, accepted):
    claims["exp"] = int(time.time()) - expired_for
    token = _token(signing_key, claims)
    result = await _validate(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams")
    assert result == (claims if accepted else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("algorithm", ["HS256", "none"])
async def test_only_rs256_tokens_are_accepted(claims, jwks, algorithm):
    key = "a-shared-secret-of-at-least-32-bytes" if algorithm == "HS256" else None
    token = jwt.encode(claims, key, algorithm=algorithm, headers={"kid": "test-kid"})
    assert await _validate(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endorsements,channel,accepted",
    [
        (["msteams"], "msteams", True),
        (["other"], "msteams", False),
        (None, "msteams", True),
        ([], "msteams", True),
        (["other"], None, True),
    ],
)
async def test_endorsements_follow_bot_framework(signing_key, claims, jwks, endorsements, channel, accepted):
    key, _ = jwks
    if endorsements is None:
        key.pop("endorsements")
    else:
        key["endorsements"] = endorsements
    result = await _validate(f"Bearer {_token(signing_key, claims)}", APP_ID, SERVICE_URL, channel)
    assert (result is not None) == accepted


@pytest.mark.asyncio
async def test_unknown_kids_use_client_cooldown(signing_key, claims, jwks):
    key, fetch = jwks
    for kid in ["unknown-1", "unknown-2", "unknown-3"]:
        assert await _validate(f"Bearer {_token(signing_key, claims, kid)}", APP_ID, SERVICE_URL, "msteams") is None
    assert fetch.call_count == 1
    security._fetch_openid_metadata.assert_called_once()


@pytest.mark.asyncio
async def test_concurrent_first_requests_discover_metadata_once_off_the_loop(signing_key, claims, jwks):
    metadata = security._fetch_openid_metadata
    main_thread = threading.get_ident()
    key_threads = []
    get_signing_key = security._jwk_client.get_signing_key

    def discover():
        assert threading.get_ident() != main_thread
        return {"jwks_uri": "https://example.com/keys"}

    def get_key(kid):
        key_threads.append(threading.get_ident())
        return get_signing_key(kid)

    metadata.side_effect = discover
    token = _token(signing_key, claims)
    with patch.object(security._jwk_client, "get_signing_key", side_effect=get_key):
        results = await asyncio.gather(
            *(_validate(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") for _ in range(2))
        )
    assert results == [claims, claims]
    assert metadata.call_count == 1
    jwks[1].assert_called_once()
    assert key_threads and main_thread not in key_threads


@pytest.mark.asyncio
async def test_missing_crypto_reports_configuration_error():
    with patch("jwt.algorithms.has_crypto", False):
        with pytest.raises(HTTPException) as exc:
            await _validate("Bearer x.y.z", APP_ID, SERVICE_URL)
    assert exc.value.status_code == 500
    assert "pyjwt[crypto]" in exc.value.detail


@pytest.mark.asyncio
async def test_bypass_only_without_app_id():
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "True"}, clear=True):
        assert await _validate(None, "", SERVICE_URL) == {}
        assert await _validate(None, APP_ID, SERVICE_URL) is None
    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(HTTPException) as exc:
            await _validate(None, "", SERVICE_URL)
        assert exc.value.status_code == 500


@pytest.mark.parametrize("body", [[], [1], "text", 12, True, None, "{not valid json"])
@pytest.mark.parametrize("header", [None, "Bearer x.y.z", "valid"])
def test_the_token_is_checked_before_the_body_is_read(signing_key, claims, jwks, body, header, caplog):
    content = body if body == "{not valid json" else json.dumps(body)
    headers = {"Content-Type": "application/json"}
    if header:
        headers["Authorization"] = f"Bearer {_token(signing_key, claims)}" if header == "valid" else header
    with TestClient(_app()) as client:
        response = client.post("/messages", content=content, headers=headers)
    # Without a valid token the body is never read, so junk from anyone gets 403 and logs nothing about the body
    assert response.status_code == (400 if header == "valid" else 403)
    assert ("malformed" in caplog.text) is (header == "valid" and body == "{not valid json")


@pytest.mark.parametrize(
    "channel,channel_data",
    [
        ("webchat", {"tenant": {"id": "tenant"}}),
        ("msteams", {"tenant": {"id": "other"}}),
        ("msteams", None),
        ("msteams", {"tenant": {"id": ["tenant"]}}),
    ],
)
def test_webhook_requires_teams_and_configured_tenant(signing_key, claims, jwks, channel, channel_data):
    with patch.object(BackgroundTasks, "add_task") as schedule:
        activity = {
            "type": "conversationUpdate",
            "id": "same",
            "conversation": {"id": "chat"},
            "serviceUrl": SERVICE_URL,
        }
        headers = {"Authorization": f"Bearer {_token(signing_key, claims)}"}
        with TestClient(_app()) as client:
            response = client.post(
                "/messages", json={**activity, "channelId": channel, "channelData": channel_data}, headers=headers
            )
            assert response.status_code == 403
            schedule.assert_not_called()
            activity.update(channelId="msteams", channelData={"tenant": {"id": " TeNaNt "}})
            response = client.post("/messages", json=activity, headers=headers)
            assert response.json() == {"status": "processing"}
            schedule.assert_called_once()


def test_webhook_enforces_token_and_serviceurl(signing_key, claims, jwks, caplog):
    secret_url = "https://example.com/doc?sig=SECRET123"
    tokens = []
    with TestClient(_app()) as client:
        for url, kid, status in [
            (SERVICE_URL, "test-kid", 200),
            ("https://other/", "test-kid", 403),
            (None, "test-kid", 403),
            # A key id is untrusted input, so a rejected token never logs it
            (SERVICE_URL, secret_url, 403),
            (SERVICE_URL, None, 403),
        ]:
            tokens.append(_token(signing_key, claims, kid) if kid else "")
            response = client.post(
                "/messages",
                json={
                    "type": "conversationUpdate",
                    "serviceUrl": url,
                    "channelId": "msteams",
                    "channelData": {"tenant": {"id": "tenant"}},
                },
                headers={"Authorization": f"Bearer {tokens[-1]}"} if kid else {},
            )
            assert response.status_code == status
    assert "SECRET123" not in caplog.text
    assert not any(token and token in caplog.text for token in tokens)
