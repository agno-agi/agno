import asyncio
import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient

from agno.os.interfaces.msteams import security
from agno.os.interfaces.msteams.router import attach_routes


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        "no-store",
        "read-only",
        "guest-existing",
        "guest-new",
        "member-existing",
        "slug",
        "race",
        "with-role",
        "new",
        "grant-failure",
    ],
)
async def test_teams_sender_provisioning(mode, caplog):
    principal = "private-principal"
    row = {"disabled": False}
    existing = row if mode in {"guest-existing", "member-existing", "read-only"} else None
    users = SimpleNamespace(
        aget=AsyncMock(return_value=existing),
        aset_disabled=AsyncMock(),
        aupsert=AsyncMock(return_value={"disabled": True}),
        aprovision_from_claims=AsyncMock(return_value=(row, mode != "race")),
    )
    roles = SimpleNamespace(
        aget_roles=AsyncMock(return_value=[]),
        aroles_of=AsyncMock(return_value=["admin"] if mode == "with-role" else []),
        adefault_role=AsyncMock(return_value="member"),
        aassign=AsyncMock(side_effect=RuntimeError("private-error") if mode == "grant-failure" else None),
    )
    app = SimpleNamespace(
        state=SimpleNamespace(
            user_store=None if mode == "no-store" else users, role_store=roles, user_auto_provision=mode != "read-only"
        )
    )
    outsider = mode.startswith("guest")
    with patch.object(security, "_ais_role_slug", return_value=mode == "slug"):
        result = await security.get_or_provision_sender(
            app, principal, email="user@example.com", name="User", outsider=outsider
        )
    assert result == (None if mode in {"no-store", "slug"} else {"disabled": True} if mode == "guest-new" else row)
    assert users.aprovision_from_claims.await_count == int(mode in {"race", "with-role", "new", "grant-failure"})
    assert roles.aassign.await_count == int(mode in {"new", "grant-failure"})
    if mode == "guest-new":
        assert [call[0] for call in users.aset_disabled.await_args_list] == [(principal, True)]
        users.aupsert.assert_awaited_once_with(principal, email="user@example.com", name="User", actor="system:jit")
    if mode == "grant-failure":
        assert "could not grant default role" in caplog.text and "RuntimeError" in caplog.text
    assert principal not in caplog.text and "private-error" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["off", "allow", "deny", "disabled", "fail-open", "fail-closed"])
async def test_teams_sender_authority(mode, caplog):
    principal = "private-principal"
    state = SimpleNamespace(
        user_store=SimpleNamespace(
            ais_disabled=AsyncMock(
                return_value=mode == "disabled",
                side_effect=RuntimeError("private-error") if mode.startswith("fail-") else None,
            )
        ),
        user_directory_fail_closed=mode == "fail-closed",
        role_store=SimpleNamespace(aroles_of=AsyncMock(return_value=["operator"] if mode == "allow" else [])),
    )
    app = SimpleNamespace(state=state)
    grant = AsyncMock(side_effect=PermissionError("private-error") if mode == "deny" else None)
    expected_errors = {
        "deny": PermissionError,
        "disabled": "UserDisabledError",
        "fail-closed": "UserDirectoryUnavailableError",
    }
    with (
        patch.object(security, "_authorization_enforced", return_value=mode != "off"),
        patch("agno.run.authorization.RunAuthorization.arequire", grant),
    ):
        roles = await security.sender_roles(app, "member", principal)
        assert roles == (None if mode == "allow" else ["member"])
        assert await security.sender_roles(app, None, principal) is None
        if mode in expected_errors:
            error = expected_errors[mode]
            with pytest.raises(getattr(security, error) if isinstance(error, str) else error):
                await security.resolve_principal_authorization(app, principal, "agents", "example", roles)
        else:
            authority = await security.resolve_principal_authorization(app, principal, "agents", "example", roles)
            assert (authority is None) == (mode == "off")
        assert grant.await_count == int(mode in {"allow", "deny", "fail-open"})
    assert principal not in caplog.text and "private-error" not in caplog.text


def test_teams_sender_security_import_without_slack():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['agno.os.interfaces.slack'] = None; from agno.os.interfaces.msteams.security import resolve_principal_authorization",
        ],
        check=True,
    )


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
    assert await security.validate_bot_framework_jwt(header, APP_ID, SERVICE_URL, "msteams") is None


@pytest.mark.asyncio
async def test_valid_signature_returns_claims(signing_key, claims, jwks):
    token = _token(signing_key, claims)
    for _ in range(2):
        assert await security.validate_bot_framework_jwt(f"bearer {token}", APP_ID, SERVICE_URL, "msteams") == claims
    jwks[1].assert_called_once()
    security._fetch_openid_metadata.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", [{"aud": "wrong"}, {"iss": "wrong"}, {"exp": 1}, {"serviceurl": None}, {"serviceurl": "https://other/"}]
)
async def test_invalid_claims_rejected(signing_key, claims, jwks, change):
    claims.update(change)
    if claims["serviceurl"] is None:
        del claims["serviceurl"]
    token = _token(signing_key, claims)
    assert await security.validate_bot_framework_jwt(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["exp", "aud", "iss", "serviceurl"])
async def test_required_claims(signing_key, claims, jwks, field):
    del claims[field]
    assert (
        await security.validate_bot_framework_jwt(
            f"Bearer {_token(signing_key, claims)}", APP_ID, SERVICE_URL, "msteams"
        )
        is None
    )


@pytest.mark.asyncio
async def test_missing_kid_rejected(signing_key, claims, jwks):
    token = jwt.encode(claims, signing_key, algorithm="RS256")
    assert await security.validate_bot_framework_jwt(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") is None
    jwks[1].assert_not_called()


@pytest.mark.asyncio
async def test_metadata_without_uri_is_not_accepted(signing_key, claims, jwks):
    security._fetch_openid_metadata.return_value = {}
    assert (
        await security.validate_bot_framework_jwt(
            f"Bearer {_token(signing_key, claims)}", APP_ID, SERVICE_URL, "msteams"
        )
        is None
    )
    jwks[1].assert_not_called()


@pytest.mark.asyncio
async def test_bad_signature_rejected(claims, jwks):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = _token(other_key, claims)
    assert await security.validate_bot_framework_jwt(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") is None


@pytest.mark.asyncio
async def test_expiry_within_leeway_accepted(signing_key, claims, jwks):
    claims["exp"] = int(time.time()) - 240
    token = _token(signing_key, claims)
    assert await security.validate_bot_framework_jwt(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") == claims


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
    result = await security.validate_bot_framework_jwt(
        f"Bearer {_token(signing_key, claims)}", APP_ID, SERVICE_URL, channel
    )
    assert (result is not None) == accepted


@pytest.mark.asyncio
async def test_unknown_kids_use_client_cooldown(signing_key, claims, jwks):
    key, fetch = jwks
    for kid in ["unknown-1", "unknown-2", "unknown-3"]:
        assert (
            await security.validate_bot_framework_jwt(
                f"Bearer {_token(signing_key, claims, kid)}", APP_ID, SERVICE_URL, "msteams"
            )
            is None
        )
    assert fetch.call_count == 1
    security._fetch_openid_metadata.assert_called_once()


@pytest.mark.asyncio
async def test_concurrent_first_requests_discover_metadata_once(signing_key, claims, jwks):
    metadata = security._fetch_openid_metadata

    def discover():
        assert threading.get_ident() != main_thread
        return {"jwks_uri": "https://example.com/keys"}

    main_thread = threading.get_ident()

    metadata.side_effect = discover
    token = _token(signing_key, claims)
    results = await asyncio.gather(
        *(security.validate_bot_framework_jwt(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") for _ in range(2))
    )
    assert results == [claims, claims]
    assert metadata.call_count == 1
    jwks[1].assert_called_once()


@pytest.mark.asyncio
async def test_signing_key_lookup_runs_off_loop(signing_key, claims, jwks):
    token = _token(signing_key, claims)
    await security.validate_bot_framework_jwt(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams")
    client = security._jwk_client
    original = client.get_signing_key
    threads = []

    def get_key(kid):
        threads.append(threading.get_ident())
        return original(kid)

    with patch.object(client, "get_signing_key", side_effect=get_key):
        assert await security.validate_bot_framework_jwt(f"Bearer {token}", APP_ID, SERVICE_URL, "msteams") == claims
    assert threads and threads[0] != threading.get_ident()


@pytest.mark.asyncio
async def test_missing_crypto_reports_configuration_error():
    with patch("jwt.algorithms.has_crypto", False):
        with pytest.raises(HTTPException) as exc:
            await security.validate_bot_framework_jwt("Bearer x.y.z", APP_ID, SERVICE_URL)
    assert exc.value.status_code == 500
    assert "pyjwt[crypto]" in exc.value.detail


@pytest.mark.asyncio
async def test_bypass_only_without_app_id():
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "True"}, clear=True):
        assert await security.validate_bot_framework_jwt(None, "", SERVICE_URL) == {}
        assert await security.validate_bot_framework_jwt(None, APP_ID, SERVICE_URL) is None
    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(HTTPException) as exc:
            await security.validate_bot_framework_jwt(None, "", SERVICE_URL)
        assert exc.value.status_code == 500


@pytest.mark.parametrize("body", [[], [1], "text", 12, True, None])
def test_webhook_rejects_non_object_before_auth(body):
    router = APIRouter()
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True):
        attach_routes(router, agent=SimpleNamespace(id="agent", name="Agent", db=None))
        app = FastAPI()
        app.include_router(router)
        with TestClient(app) as client:
            response = client.post("/messages", content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert response.status_code == 400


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
    from fastapi import BackgroundTasks

    router = APIRouter()
    with (
        patch.dict(
            "os.environ",
            {"MICROSOFT_APP_ID": APP_ID, "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
            clear=True,
        ),
        patch.object(BackgroundTasks, "add_task") as schedule,
    ):
        attach_routes(router, agent=SimpleNamespace(id="agent", name="Agent", db=None))
        app = FastAPI()
        app.include_router(router)
        activity = {
            "type": "conversationUpdate",
            "id": "same",
            "conversation": {"id": "chat"},
            "serviceUrl": SERVICE_URL,
        }
        headers = {"Authorization": f"Bearer {_token(signing_key, claims)}"}
        with TestClient(app) as client:
            response = client.post(
                "/messages", json={**activity, "channelId": channel, "channelData": channel_data}, headers=headers
            )
            assert response.status_code == 403
            schedule.assert_not_called()
            activity.update(channelId="msteams", channelData={"tenant": {"id": " TeNaNt "}})
            response = client.post("/messages", json=activity, headers=headers)
            assert response.json() == {"status": "processing"}
            schedule.assert_called_once()


def test_webhook_enforces_serviceurl(signing_key, claims, jwks):
    router = APIRouter()
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": APP_ID, "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        attach_routes(router, agent=SimpleNamespace(id="agent", name="Agent", db=None))
        app = FastAPI()
        app.include_router(router)
        with TestClient(app) as client:
            for url, status in [(SERVICE_URL, 200), ("https://other/", 403), (None, 403)]:
                response = client.post(
                    "/messages",
                    json={
                        "type": "conversationUpdate",
                        "serviceUrl": url,
                        "channelId": "msteams",
                        "channelData": {"tenant": {"id": "tenant"}},
                    },
                    headers={"Authorization": f"Bearer {_token(signing_key, claims)}"},
                )
                assert response.status_code == status
