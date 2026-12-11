import asyncio
import json
import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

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

from .test_msteams_helpers import ROSTER, debug_logs, teams_credentials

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


_OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _header(kind, signing_key, claims):
    if kind == "unsigned-kid":
        return f"Bearer {jwt.encode(claims, signing_key, algorithm='RS256')}"
    if kind == "other-key":
        return f"Bearer {_token(_OTHER_KEY, claims)}"
    if kind in ("HS256", "none"):
        key = "a-shared-secret-of-at-least-32-bytes" if kind == "HS256" else None
        return f"Bearer {jwt.encode(claims, key, algorithm=kind, headers={'kid': 'test-kid'})}"
    return kind


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind",
    [
        None,
        "",
        "Basic abc",
        "Bearer malformed",
        "Bearer x.y.z",
        "unsigned-kid",
        "other-key",
        "HS256",
        "none",
        "no-jwks",
    ],
)
async def test_a_token_that_is_not_a_bot_framework_token_is_rejected(signing_key, claims, jwks, kind):
    if kind == "no-jwks":
        # Microsoft's metadata without a keys URL
        security._fetch_openid_metadata.return_value = {}
    header = _header(kind, signing_key, claims) if kind != "no-jwks" else f"Bearer {_token(signing_key, claims)}"
    assert await _validate(header, APP_ID, SERVICE_URL, "msteams") is None
    if kind in ("unsigned-kid", "no-jwks"):
        jwks[1].assert_not_called()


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
@pytest.mark.parametrize("expired_for,accepted", [(240, True), (360, False)])
async def test_expiry_is_accepted_only_within_five_minutes_of_leeway(signing_key, claims, jwks, expired_for, accepted):
    claims["exp"] = int(time.time()) - expired_for
    token = _token(signing_key, claims)
    result = await _validate(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams")
    assert result == (claims if accepted else None)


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


# === Teams-local copies of the Slack interface's sender helpers ===


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        "no-store",
        "read-only",
        "outsider-existing",
        "outsider-new",
        "member-existing",
        "slug",
        "race",
        "with-role",
        "new",
        "grant-failure",
    ],
)
async def test_get_or_provision_sender(mode, caplog):
    principal = "private-principal"
    row = {"disabled": False}
    existing = row if mode in {"outsider-existing", "member-existing", "read-only"} else None
    users = SimpleNamespace(
        aget=AsyncMock(return_value=existing),
        aset_disabled=AsyncMock(),
        aupsert=AsyncMock(return_value={"disabled": True}),
        aprovision_from_claims=AsyncMock(return_value=(row, mode != "race")),
    )
    roles = SimpleNamespace(
        aroles_of=AsyncMock(return_value=["admin"] if mode == "with-role" else []),
        adefault_role=AsyncMock(return_value="member"),
        aassign=AsyncMock(side_effect=RuntimeError("private-error") if mode == "grant-failure" else None),
    )
    app = SimpleNamespace(
        state=SimpleNamespace(
            user_store=None if mode == "no-store" else users, role_store=roles, user_auto_provision=mode != "read-only"
        )
    )
    with debug_logs(caplog), patch.object(security, "_ais_role_slug", AsyncMock(return_value=mode == "slug")):
        result = await security.get_or_provision_sender(
            app, principal, email="user@example.com", name="User", outsider=mode.startswith("outsider")
        )
    assert result == (None if mode in {"no-store", "slug"} else {"disabled": True} if mode == "outsider-new" else row)
    assert users.aprovision_from_claims.await_count == int(mode in {"race", "with-role", "new", "grant-failure"})
    assert [call.args for call in roles.aassign.await_args_list] == (
        [(principal, "member")] if mode in {"new", "grant-failure"} else []
    )
    if mode == "outsider-new":
        users.aset_disabled.assert_awaited_once_with(principal, True, actor="system:jit")
        users.aupsert.assert_awaited_once_with(principal, email="user@example.com", name="User", actor="system:jit")
    else:
        users.aset_disabled.assert_not_awaited()
    if mode == "grant-failure":
        assert "MSTeams: could not grant the default role to a sender: RuntimeError" in caplog.text
    if mode == "slug":
        assert "MSTeams: sender not provisioned: the id is a role name" in caplog.text
    assert principal not in caplog.text and "private-error" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["fail-open", "fail-closed"])
async def test_resolve_principal_authorization(mode, caplog):
    principal = "private-principal"
    state = SimpleNamespace(
        user_store=SimpleNamespace(ais_disabled=AsyncMock(side_effect=RuntimeError("private-error"))),
        user_directory_fail_closed=mode == "fail-closed",
    )
    app = SimpleNamespace(state=state)
    grant = AsyncMock()
    with (
        debug_logs(caplog),
        patch.object(security, "_authorization_enforced", return_value=True),
        patch("agno.run.authorization.RunAuthorization.arequire", grant),
    ):
        if mode == "fail-closed":
            with pytest.raises(security.UserDirectoryUnavailableError):
                await security.resolve_principal_authorization(app, principal, "agents", "agent-1", ["member"])
        else:
            authority = await security.resolve_principal_authorization(app, principal, "agents", "agent-1", ["member"])
            assert authority is not None
            assert authority.context.principal_id == principal
            assert authority.context.roles == ["member"]
    assert [call.args for call in grant.await_args_list] == (
        [("agents", "run", "agent-1")] if mode == "fail-open" else []
    )
    assert "MSTeams: user directory check failed: RuntimeError" in caplog.text
    assert principal not in caplog.text and "private-error" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "default_role,held,expected", [(None, [], None), ("member", ["admin"], None), ("member", [], ["member"])]
)
async def test_sender_roles(default_role, held, expected):
    role_store = SimpleNamespace(aroles_of=AsyncMock(return_value=held))
    app = SimpleNamespace(state=SimpleNamespace(role_store=role_store))
    assert await security.sender_roles(app, default_role, "principal") == expected


def test_security_imports_without_slack():
    import subprocess
    import sys

    script = (
        "import sys\n"
        "sys.modules['agno.os.interfaces.slack'] = None\n"
        "from agno.os.interfaces.msteams.security import get_or_provision_sender, resolve_principal_authorization\n"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env={**os.environ, "PYTHON_DOTENV_DISABLED": "1"})


@pytest.mark.parametrize(
    "roster,activity_oid,expected",
    [
        ({}, None, ("tenant-123", "object-1")),
        ({"aadObjectId": None, "objectId": "object-1"}, None, ("tenant-123", "object-1")),
        ({"objectId": "object-1"}, None, ("tenant-123", "object-1")),
        ({"objectId": "object-2"}, None, None),
        ({}, "object-1", ("tenant-123", "object-1")),
        ({}, "object-2", None),
        ({}, " ", None),
        ({"aadObjectId": None}, "object-9", ("tenant-123", "object-9")),
        ({"aadObjectId": None}, None, None),
        ({"aadObjectId": " "}, None, None),
        ({"id": "29:someone-else"}, None, None),
        ({"tenantId": " "}, None, None),
        ({"tenantId": None}, None, None),
    ],
    ids=[
        "aad",
        "object-only",
        "both-agree",
        "both-disagree",
        "activity-oid-matches",
        "activity-oid-differs",
        "activity-oid-blank",
        "activity-oid-without-roster-oid",
        "no-oid",
        "blank-oid",
        "other-account",
        "blank-tenant",
        "no-tenant",
    ],
)
def test_validate_member(roster, activity_oid, expected):
    from microsoft_teams.api.models import TeamsChannelAccount

    member = TeamsChannelAccount.model_validate({**ROSTER, **roster})
    validated = security.validate_member(member, "29:sender", activity_oid)
    assert (validated[:2] if validated else None) == expected
    if validated:
        assert validated[2] is member
    assert security.validate_member(None, "29:sender", activity_oid) is None
