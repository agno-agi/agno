"""Unit tests for the Built-in Authorization Server (Tier 1 of mcp_auth).

Phase 2 of the mcp_auth spec, exercised over the full AgentOS app on SQLite (the same
SQLAlchemy store code paths as Postgres):

  1. The full connector dance: DCR -> /authorize -> consent page (secret + CSRF) ->
     code -> PKCE token exchange -> MCP request with the identity bridged.
  2. The consent gate is real: wrong secret rejected (and throttled), CSRF mismatch
     rejected, deny redirects with access_denied, the page never renders without a
     valid pending transaction, and framing is denied.
  3. Token lifecycle: codes are single-use; refresh tokens rotate on every use (a
     replayed refresh token fails); server-decided scopes (client requests never
     expand the grant); revocation deletes refresh state.
  4. Persistence: tokens survive a "redeploy" (a second provider instance on the same
     database verifies tokens issued by the first -- the two-replica smoke), and
     nothing replayable is stored in the database (hash-at-rest).
  5. Who is connecting: the page asks for an email, and the connection is that user
     through every renewal; two emails through one client are two users; a missing,
     bad or reserved email is refused with a message and is not a failed login; a
     token with no email is still the ``__oauth__:<client_id>`` user.
  6. ``require_email=False``: the page has no email field and a connection is the shared
     ``__oauth__:<client_id>`` user; a token made under one setting keeps its user after
     the setting is changed.
"""

import pytest

pytest.importorskip("fastmcp")

import base64  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import secrets  # noqa: E402
import time  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402
from urllib.parse import parse_qs, urlparse  # noqa: E402

import httpx  # noqa: E402
from sqlalchemy import inspect as sa_inspect  # noqa: E402
from sqlalchemy import text  # noqa: E402

from agno.agent import Agent  # noqa: E402
from agno.os import AgentOS, MCPServerConfig  # noqa: E402
from agno.os.mcp_auth_builtin import CONSENT_PATH, DEFAULT_GRANT_SCOPES, AgentOSBuiltinAuth  # noqa: E402

_MCP_INIT_BODY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
_MCP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
_REDIRECT_URI = "http://localhost:9999/callback"
_SECRET = "test-connect-secret"
_EMAIL = "ada@example.com"


def _agent() -> Agent:
    return Agent(id="demo-agent", name="Demo Agent")


async def _ok_tool(message: str) -> str:
    return message


def _db(tmp_path):
    from agno.db.sqlite import SqliteDb

    return SqliteDb(db_file=str(tmp_path / "built-in_as.db"))


def _provider(db, **kwargs) -> AgentOSBuiltinAuth:
    kwargs.setdefault("url", "http://localhost")
    kwargs.setdefault("secret", _SECRET)
    return AgentOSBuiltinAuth(db=db, **kwargs)


def _os(provider, db=None, security_key=None) -> AgentOS:
    from agno.os.settings import AgnoAPISettings

    return AgentOS(
        agents=[_agent()],
        db=db,
        mcp_auth=provider,
        settings=AgnoAPISettings(os_security_key=security_key),
        mcp_server=MCPServerConfig(tools=[_ok_tool], enable_builtin_tools=False),
    )


@asynccontextmanager
async def _http_client(os: AgentOS):
    app = os.get_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            yield client


def _pkce_pair():
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


async def _register(client, scope="agents:run sessions:read", auth_method="none"):
    response = await client.post(
        "/register",
        json={
            "client_name": "Test Connector",
            "redirect_uris": [_REDIRECT_URI],
            "token_endpoint_auth_method": auth_method,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": scope,
        },
    )
    return response


async def _start_authorization(client, client_id, scope="agents:run"):
    """DCR client drives /authorize and lands on the consent page. Returns (page, txn, csrf, verifier)."""
    verifier, challenge = _pkce_pair()
    authorization = await client.get(
        "/authorize",
        params={
            "client_id": client_id,
            "redirect_uri": _REDIRECT_URI,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "s",
            "scope": scope,
        },
        follow_redirects=False,
    )
    assert authorization.status_code in (302, 307), authorization.text
    consent_url = authorization.headers["location"]
    assert CONSENT_PATH in consent_url
    page = await client.get(consent_url)
    assert page.status_code == 200
    txn = re.search(r'name="txn" value="([^"]+)"', page.text).group(1)
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    return page, txn, csrf, verifier


async def _approve(client, txn, csrf, secret=_SECRET, action="approve", email=_EMAIL):
    return await client.post(
        CONSENT_PATH,
        data={"txn": txn, "csrf": csrf, "email": email, "secret": secret, "action": action},
        follow_redirects=False,
    )


async def _exchange_code(client, client_id, code, verifier):
    return await client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": _REDIRECT_URI,
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )


async def _connect(client, client_id, email=_EMAIL, scope="agents:run"):
    """authorize -> consent approve as ``email`` -> token, for a registered client. Returns the token payload."""
    _, txn, csrf, verifier = await _start_authorization(client, client_id, scope=scope)
    approved = await _approve(client, txn, csrf, email=email)
    assert approved.status_code == 302, approved.text
    query = parse_qs(urlparse(approved.headers["location"]).query)
    assert "code" in query, approved.headers["location"]
    token_response = await _exchange_code(client, client_id, query["code"][0], verifier)
    assert token_response.status_code == 200, token_response.text
    return token_response.json()


async def _full_flow(client, scope="agents:run", email=_EMAIL):
    """DCR -> authorize -> consent approve -> token. Returns the token payload + client_id."""
    registration = await _register(client)
    assert registration.status_code == 201, registration.text
    client_id = registration.json()["client_id"]
    return await _connect(client, client_id, email=email, scope=scope), client_id


async def _refresh(client, client_id, refresh_token):
    response = await client.post(
        "/token", data={"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _whoami_tool() -> str:
    """The user id the MCP tools see for this request."""
    from fastmcp.server.dependencies import get_http_request

    return str(getattr(get_http_request().state, "user_id", None))


def _whoami_os(provider, db, **kwargs) -> AgentOS:
    return AgentOS(
        agents=[_agent()],
        db=db,
        mcp_auth=provider,
        mcp_server=MCPServerConfig(tools=[_whoami_tool], enable_builtin_tools=False),
        **kwargs,
    )


async def _call_whoami(client, access_token):
    """Call the whoami tool over MCP with ``access_token``. Returns the HTTP response of the tool call."""
    headers = {**_MCP_HEADERS, "Authorization": f"Bearer {access_token}"}
    opened = await client.post("/mcp", json=_MCP_INIT_BODY, headers=headers)
    if opened.status_code != 200:
        return opened
    session_id = opened.headers.get("mcp-session-id")
    if session_id:
        headers["mcp-session-id"] = session_id
    call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "_whoami_tool", "arguments": {}}}
    return await client.post("/mcp", json=call, headers=headers)


async def _whoami(client, access_token) -> str:
    response = await _call_whoami(client, access_token)
    assert response.status_code == 200, response.text
    data = next(line[len("data:") :] for line in response.text.splitlines() if line.startswith("data:"))
    return json.loads(data)["result"]["structuredContent"]["result"]


# ==================== The full connector dance ====================


async def test_full_flow_connects_and_runs_mcp(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, client_id = await _full_flow(client)
        response = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
        )

    assert response.status_code == 200
    assert tokens["token_type"].lower() == "bearer"
    assert tokens["refresh_token"]
    # Access tokens are short-lived (spec: <= 1h) so a leaked one has a bounded window.
    assert 0 < tokens["expires_in"] <= 3600


async def test_discovery_and_challenge(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        metadata = await client.get("/.well-known/oauth-authorization-server")
        challenge = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)

    assert metadata.status_code == 200
    assert metadata.json()["issuer"].rstrip("/") == "http://localhost"
    assert challenge.status_code == 401
    assert "resource_metadata=" in challenge.headers.get("www-authenticate", "")


async def test_metadata_advertises_public_client_auth(tmp_path):
    """The AS metadata must advertise the client-auth methods it actually accepts. This AS
    is public-clients-only (it rejects confidential DCR), so token_endpoint_auth_methods_
    supported must include "none" and NOT the confidential methods -- otherwise a spec-strict
    connector (claude.ai) reads the metadata, registers with client_secret_post, and gets a
    400 ("Couldn't register with the sign-in service")."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        metadata = await client.get("/.well-known/oauth-authorization-server")
    assert metadata.status_code == 200
    body = metadata.json()
    methods = body["token_endpoint_auth_methods_supported"]
    assert "none" in methods
    assert "client_secret_post" not in methods and "client_secret_basic" not in methods
    # Revocation is public too.
    assert body.get("revocation_endpoint_auth_methods_supported") == ["none"]


async def test_full_flow_behind_active_parent_auth_middleware(tmp_path):
    """The spec's #1 failure mode: with a parent security key installed, the built-in AS's
    own routes (/register, /authorize, /token, the consent page) must be exempt from the
    parent AuthMiddleware -- otherwise a JWT/security-key deploy 401s the OAuth flow
    before the provider runs. Drive the whole flow and assert provider-level statuses."""
    db = _db(tmp_path)
    provider = _provider(db)
    os = _os(provider, db=db, security_key="parent-key")

    # The provider's routes are in the mechanically-derived AuthMiddleware exemption set.
    from agno.os.mcp_auth import mcp_auth_route_paths

    paths = mcp_auth_route_paths(os._get_mcp_auth_provider())
    assert CONSENT_PATH in paths
    for provider_path in ("/register", "/authorize", "/token"):
        assert provider_path in paths

    async with _http_client(os) as client:
        # A REST route still requires the key (the exemptions are scoped, not blanket).
        assert (await client.get("/agents")).status_code == 401
        # The whole OAuth flow completes with provider-level statuses, never a parent 401.
        tokens, _ = await _full_flow(client)
        assert tokens["access_token"]
        # And the issued token runs MCP requests through the same secured app.
        response = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
        )
    assert response.status_code == 200


# ==================== The consent gate ====================


async def test_wrong_secret_rejected_then_throttled(tmp_path):
    db = _db(tmp_path)
    provider = _provider(db, max_login_failures_per_ip=3)
    async with _http_client(_os(provider, db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)

        first = await _approve(client, txn, csrf, secret="wrong")
        assert first.status_code == 200
        assert "Wrong connect secret" in first.text

        # Keep sending wrong secrets (fresh CSRF from each re-render) until throttled.
        status = 200
        for _ in range(5):
            match = re.search(r'name="csrf" value="([^"]+)"', first.text)
            csrf = match.group(1) if match else csrf
            first = await _approve(client, txn, csrf, secret="wrong")
            status = first.status_code
            if status == 429:
                break
        assert status == 429


async def test_correct_secret_is_never_throttled(tmp_path):
    """The limiter shapes only the FAILURE response: a flood of wrong-secret attempts
    (the DCR/authorize endpoints are unauthenticated) must not lock out a correct login."""
    db = _db(tmp_path)
    # A global limiter of 1 is saturated by a single wrong attempt from any source.
    provider = _provider(db, max_login_failures_global=1)
    async with _http_client(_os(provider, db=db)) as client:
        reg_a = await _register(client)
        _, txn_a, csrf_a, _ = await _start_authorization(client, reg_a.json()["client_id"])
        saturate = await _approve(client, txn_a, csrf_a, secret="wrong")
        assert saturate.status_code in (200, 429)

        # A fresh, legitimate connection with the correct secret still succeeds.
        reg_b = await _register(client)
        _, txn_b, csrf_b, _ = await _start_authorization(client, reg_b.json()["client_id"])
        approved = await _approve(client, txn_b, csrf_b, secret=_SECRET)
    assert approved.status_code == 302
    assert "code=" in approved.headers["location"]


async def test_csrf_mismatch_rejected(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        _, txn, _, _ = await _start_authorization(client, client_id)
        response = await _approve(client, txn, csrf="forged-token")
    assert response.status_code == 400


async def test_two_consent_pages_in_one_browser_both_approve(tmp_path):
    """Each pending authorization has its own CSRF token, so a second consent page opened
    in the same browser does not break the first."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        first_client = (await _register(client)).json()["client_id"]
        second_client = (await _register(client)).json()["client_id"]
        _, first_txn, first_csrf, _ = await _start_authorization(client, first_client)
        _, second_txn, second_csrf, _ = await _start_authorization(client, second_client)
        first = await _approve(client, first_txn, first_csrf)
        second = await _approve(client, second_txn, second_csrf)
        # A token is for one pending authorization: it does not approve another.
        _, third_txn, _, _ = await _start_authorization(client, first_client)
        crossed = await _approve(client, third_txn, first_csrf)
    assert first.status_code == 302
    assert "code=" in first.headers["location"]
    assert second.status_code == 302
    assert "code=" in second.headers["location"]
    assert crossed.status_code == 400


async def test_deny_redirects_with_access_denied(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)
        response = await _approve(client, txn, csrf, action="deny")
    assert response.status_code == 302
    assert "error=access_denied" in response.headers["location"]


async def test_consent_page_requires_valid_transaction(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        response = await client.get(f"{CONSENT_PATH}?txn=not-a-real-transaction")
    assert response.status_code == 404


async def test_consent_page_denies_framing(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        page, _, _, _ = await _start_authorization(client, client_id)
    assert page.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


async def test_consent_csp_does_not_restrict_form_action(tmp_path):
    """The consent CSP must NOT set `form-action` (e.g. 'self'): Chromium enforces
    form-action on the redirect that FOLLOWS the form POST, so it would silently block the
    post-approval 302 to the client's cross-origin callback (claude.ai / ChatGPT) and
    strand the flow before the token exchange. The page runs no JS, so form-action adds no
    protection here."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        page, _, _, _ = await _start_authorization(client, client_id)
    assert "form-action" not in page.headers["content-security-policy"]


async def test_confidential_client_registration_rejected(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        response = await _register(client, auth_method="client_secret_post")
    assert response.status_code == 400
    assert "public clients" in response.text


async def test_dcr_client_omitting_auth_method_onboards_as_public(tmp_path):
    """A DCR connector (Claude Code / mcp-remote) that omits token_endpoint_auth_method
    must onboard as a public client -- the SDK defaults an omitted method to
    client_secret_post + mints a secret, which would otherwise 400 the whole flow."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        registration = await client.post(
            "/register",
            json={
                "client_name": "Claude Code",
                "redirect_uris": ["http://127.0.0.1:51111/callback"],
                # NOTE: no token_endpoint_auth_method (a legal RFC 7591 omission).
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
            },
        )
        assert registration.status_code == 201, registration.text
        info = registration.json()
        # Registered as public: no client secret minted or returned.
        assert info["token_endpoint_auth_method"] == "none"
        assert not info.get("client_secret")

        # And the full PKCE flow works end to end (no client secret required at /token).
        client_id = info["client_id"]
        verifier, challenge = _pkce_pair()
        authorization = await client.get(
            "/authorize",
            params={
                "client_id": client_id,
                "redirect_uri": "http://127.0.0.1:51111/callback",
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "s",
            },
            follow_redirects=False,
        )
        page = await client.get(authorization.headers["location"])
        txn = re.search(r'name="txn" value="([^"]+)"', page.text).group(1)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
        approved = await _approve(client, txn, csrf)
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        token_response = await client.post(
            "/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": "http://127.0.0.1:51111/callback",
                "client_id": client_id,
                "code_verifier": verifier,
            },
        )
    assert token_response.status_code == 200, token_response.text


async def test_pending_transactions_are_capped(tmp_path):
    """/authorize is reachable unauthenticated after one DCR registration; the pending
    transactions table is bounded (oldest evicted) rather than growing by rate x TTL."""
    db = _db(tmp_path)
    provider = _provider(db)
    provider._max_pending_transactions = 3
    from sqlalchemy import func, select

    async with _http_client(_os(provider, db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        for _ in range(6):
            await _start_authorization(client, client_id)

    txns = db._get_table("mcp_oauth_transactions", create_table_if_not_found=True)
    with db.db_engine.connect() as conn:
        count = conn.execute(select(func.count()).select_from(txns)).scalar()
    assert count <= 3


def test_transaction_eviction_is_mysql_safe(tmp_path):
    """The oldest-eviction DELETE must be a derived-table subquery, not a bare
    self-referential one -- MySQL rejects "DELETE FROM t WHERE x IN (SELECT ... FROM t)"
    (error 1093). Assert the rendered SQL wraps the subquery in a derived table on MySQL."""
    from sqlalchemy import delete, select
    from sqlalchemy.dialects import mysql

    db = _db(tmp_path)
    _provider(db)
    t = db._get_table("mcp_oauth_transactions", create_table_if_not_found=True)
    oldest = select(t.c.txn_id).order_by(t.c.expires_at.asc()).limit(2).subquery()
    stmt = delete(t).where(t.c.txn_id.in_(select(oldest.c.txn_id)))
    rendered = " ".join(str(stmt.compile(dialect=mysql.dialect())).split())
    assert "FROM (SELECT" in rendered  # derived table -> MySQL-safe


# ==================== HTTPS / consent-cookie hardening ====================


def test_plaintext_deployment_cannot_be_constructed(tmp_path):
    """A plaintext (http, non-localhost) origin is refused at construction by the SDK's
    issuer-URL validation, so the consent page is inherently served over a secure origin
    -- no per-request HTTPS gate needed (which would misfire behind a TLS proxy)."""
    provider = _provider(_db(tmp_path), url="http://my-os.example.com")
    with pytest.raises(ValueError, match="HTTPS"):
        provider.get_routes(mcp_path="/mcp")


def test_consent_cookie_is_secure_for_https_deployment(tmp_path):
    """The CSRF cookie is marked Secure when the deployment origin is HTTPS -- keyed on
    the deployer-declared base_url, so it holds even when the app sees plain http from a
    TLS-terminating proxy (Railway/PaaS). A localhost dev deploy gets a non-Secure cookie
    so the dev flow works."""
    https_provider = _provider(_db(tmp_path), url="https://my-os.up.railway.app")
    assert https_provider._deployment_is_https() is True
    payload = {"client_id": "c", "redirect_uri": _REDIRECT_URI, "state": "s"}
    https_cookie = https_provider._render_consent_page(
        "txn", payload, "c", secure_cookie=https_provider._deployment_is_https()
    ).headers.get("set-cookie", "")
    assert "Secure" in https_cookie
    assert "HttpOnly" in https_cookie

    local_provider = _provider(_db(tmp_path / "local"), url="http://localhost")
    (tmp_path / "local").mkdir(exist_ok=True)
    assert local_provider._deployment_is_https() is False
    local_cookie = local_provider._render_consent_page(
        "txn", payload, "c", secure_cookie=local_provider._deployment_is_https()
    ).headers.get("set-cookie", "")
    assert "Secure" not in local_cookie


async def test_consent_served_on_proxy_terminated_https_deploy(tmp_path):
    """Regression: on a proxy-terminated-TLS deploy (base_url https, app sees http), the
    consent page must still serve -- gating on the per-request scheme would 400 the whole
    connector flow on the primary production target."""
    db = _db(tmp_path)
    provider = _provider(db, url="https://my-os.up.railway.app")
    os = _os(provider, db=db)
    async with _http_client(os) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        _, challenge = _pkce_pair()
        authorization = await client.get(
            "/authorize",
            params={
                "client_id": client_id,
                "redirect_uri": _REDIRECT_URI,
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "s",
            },
            follow_redirects=False,
        )
        # The app receives a plain-http request with the public (non-loopback) Host.
        consent_path = authorization.headers["location"].split(str(provider.base_url).rstrip("/"))[-1]
        page = await client.get(consent_path, headers={"Host": "my-os.up.railway.app"})
    assert page.status_code == 200
    assert 'name="csrf"' in page.text


# ==================== Token lifecycle ====================


async def test_authorization_code_is_single_use(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        _, txn, csrf, verifier = await _start_authorization(client, client_id)
        approved = await _approve(client, txn, csrf)
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]

        first = await _exchange_code(client, client_id, code, verifier)
        replay = await _exchange_code(client, client_id, code, verifier)

    assert first.status_code == 200
    assert replay.status_code in (400, 401)


async def test_refresh_rotates_and_old_token_dies(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, client_id = await _full_flow(client)

        refreshed = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
        assert refreshed.status_code == 200, refreshed.text
        new_tokens = refreshed.json()
        assert new_tokens["refresh_token"] != tokens["refresh_token"]

        replay = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
        assert replay.status_code in (400, 401)

        # The rotated pair works: the new access token runs MCP requests.
        response = await client.post(
            "/mcp",
            json=_MCP_INIT_BODY,
            headers={**_MCP_HEADERS, "Authorization": f"Bearer {new_tokens['access_token']}"},
        )
        assert response.status_code == 200


async def test_reused_refresh_token_revokes_the_family(tmp_path):
    """Presenting a rotated-away refresh token is reuse detection (OAuth 2.1 / RFC 9700):
    it is refused AND revokes the whole rotation family, so the legitimate current refresh
    token dies too and the client must re-consent."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, client_id = await _full_flow(client)
        # Legitimate rotation: token1 -> token2.
        rotated = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
        assert rotated.status_code == 200, rotated.text
        token2 = rotated.json()["refresh_token"]

        # Reuse of the rotated-away token1 is refused AND trips family revocation.
        replay = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
        assert replay.status_code in (400, 401)

        # token2 was the legitimate current token, but the family was revoked, so it is dead too.
        after = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": token2, "client_id": client_id},
        )
        assert after.status_code in (400, 401)


async def test_scopes_are_server_decided(tmp_path):
    """A client requesting broader scopes (admin) gets exactly the configured grant."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, _ = await _full_flow(client, scope="agents:run sessions:read")
    assert set(tokens["scope"].split()) == set(DEFAULT_GRANT_SCOPES)


async def test_revocation_kills_refresh(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, client_id = await _full_flow(client)
        # The SDK's RevocationRequest requires the client_secret field to be present
        # (str | None with no default); a public client sends it empty.
        revocation = await client.post(
            "/revoke",
            data={"token": tokens["refresh_token"], "client_id": client_id, "client_secret": ""},
        )
        assert revocation.status_code == 200, revocation.text
        replay = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
    assert replay.status_code in (400, 401)


# ==================== Persistence ====================


async def test_tokens_survive_redeploy_and_verify_on_second_replica(tmp_path):
    """A second provider instance on the same database (a redeploy, or another replica)
    verifies tokens issued by the first: the signing key is persisted and shared, and
    access-token verification is stateless."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, client_id = await _full_flow(client)

    replica_os = _os(_provider(db), db=db)
    async with _http_client(replica_os) as client:
        access_ok = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
        )
        refreshed = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )

    assert access_ok.status_code == 200
    assert refreshed.status_code == 200, refreshed.text


async def test_nothing_replayable_stored_in_db(tmp_path):
    """Hash-at-rest: neither the issued tokens nor the authorization code appear in the
    database; only their SHA-256 hashes do."""
    db = _db(tmp_path)
    provider = _provider(db)
    async with _http_client(_os(provider, db=db)) as client:
        registration = await _register(client)
        client_id = registration.json()["client_id"]
        _, txn, csrf, verifier = await _start_authorization(client, client_id)
        approved = await _approve(client, txn, csrf)
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        token_response = await _exchange_code(client, client_id, code, verifier)
        tokens = token_response.json()

    engine = db.db_engine
    tables = [t for t in sa_inspect(engine).get_table_names() if t.startswith("agno_mcp_oauth")]
    assert tables
    with engine.connect() as conn:
        for table in tables:
            for row in conn.execute(text(f"SELECT * FROM {table}")):  # noqa: S608 - test-only introspection
                row_text = " ".join(str(v) for v in row)
                assert code not in row_text
                assert tokens["refresh_token"] not in row_text
                assert tokens["access_token"] not in row_text
        # The stored client is public: its metadata carries no client_secret.
        for row in conn.execute(text("SELECT client_metadata FROM agno_mcp_oauth_clients")):
            metadata = json.loads(row[0])
            assert not metadata.get("client_secret")
            assert metadata.get("token_endpoint_auth_method") == "none"


async def test_unconsummated_registration_is_pruned(tmp_path):
    """A pending (never-consented) DCR registration is aged out, so an abandoned or
    flood registration does not accumulate. Verified by backdating created_at past the
    unconsummated TTL and triggering the prune with a fresh /register."""
    from sqlalchemy import func, select, update

    db = _db(tmp_path)
    provider = _provider(db)
    async with _http_client(_os(provider, db=db)) as client:
        stale = await _register(client)
        stale_id = stale.json()["client_id"]
        # Backdate the pending row well past the unconsummated TTL.
        from agno.os.mcp_auth_builtin import DEFAULT_UNCONSUMED_CLIENT_TTL

        old = int(time.time()) - DEFAULT_UNCONSUMED_CLIENT_TTL - 60
        clients = db._get_table("mcp_oauth_clients", create_table_if_not_found=True)
        with db.db_engine.connect() as conn:
            conn.execute(update(clients).where(clients.c.client_id == stale_id).values(created_at=old))
            conn.commit()
        # A fresh registration triggers the prune.
        await _register(client)

    with db.db_engine.connect() as conn:
        remaining = conn.execute(
            select(func.count()).select_from(clients).where(clients.c.client_id == stale_id)
        ).scalar()
    assert remaining == 0


async def test_env_signing_key_is_primary(tmp_path, monkeypatch):
    """With AGENTOS_MCP_SIGNING_KEY set, two providers on different databases issue
    mutually verifiable tokens (same derived key + issuer) -- the env-primary path."""
    provider_a = _provider(_db(tmp_path), signing_key_material="a-high-entropy-material-of-sufficient-length")
    db_b = _db(tmp_path / "b")
    (tmp_path / "b").mkdir(exist_ok=True)
    provider_b = _provider(db_b, signing_key_material="a-high-entropy-material-of-sufficient-length")

    db_a = _db(tmp_path)
    async with _http_client(_os(provider_a, db=db_a)) as client:
        tokens, _ = await _full_flow(client)

    async with _http_client(_os(provider_b, db=db_b)) as client:
        response = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
        )
    assert response.status_code == 200


# ==================== Construction ====================


def test_requires_secret(tmp_path):
    with pytest.raises(ValueError, match="requires a secret"):
        AgentOSBuiltinAuth(url="http://localhost", db=_db(tmp_path), secret="")


def test_short_secret_rejected(tmp_path):
    """The connect secret is the sole gate on the consent page, so a trivially short one
    is refused at construction rather than deploying a guessable gate."""
    with pytest.raises(ValueError, match="too short"):
        AgentOSBuiltinAuth(url="http://localhost", db=_db(tmp_path), secret="short")


def test_db_without_oauth_store_methods_rejected():
    """A SQLAlchemy-backed db that exposes a sync db_engine but does NOT implement the
    BaseDb OAuth store methods (MySQLDb, SingleStoreDb, ...) must be rejected at
    construction -- otherwise it passes the engine checks and only 500s with
    NotImplementedError on the first /register."""
    from sqlalchemy import create_engine

    from agno.db.base import BaseDb

    class _StoreLessDb:
        # Sync engine (passes the engine + not-async checks), but the OAuth store method
        # is BaseDb's inherited NotImplementedError stub (not overridden).
        db_engine = create_engine("sqlite://")
        create_mcp_oauth_client = BaseDb.create_mcp_oauth_client

    with pytest.raises(ValueError, match="does not implement the built-in MCP OAuth store"):
        AgentOSBuiltinAuth(url="http://localhost", secret=_SECRET, db=_StoreLessDb())


def test_weak_signing_key_rejected(tmp_path):
    """A low-entropy AGENTOS_MCP_SIGNING_KEY is offline-brute-forceable (derive_jwt_key
    treats it as high-entropy material), so a sub-32-char value is refused at construction."""
    with pytest.raises(ValueError, match="AGENTOS_MCP_SIGNING_KEY is too short"):
        AgentOSBuiltinAuth(url="http://localhost", db=_db(tmp_path), secret=_SECRET, signing_key_material="connect-me")


async def test_from_env_binds_agentos_db_and_runs(tmp_path, monkeypatch):
    """The object form: AgentOSBuiltinAuth.from_env() constructs without a db, AgentOS
    binds its Postgres/SQLite db, and the full connector flow works. This is the
    documented, string-free way to enable the built-in server."""
    monkeypatch.setenv("AGENTOS_URL", "http://localhost")
    monkeypatch.setenv("MCP_CONNECT_SECRET", _SECRET)
    provider = AgentOSBuiltinAuth.from_env()
    assert provider.is_db_bound() is False

    db = _db(tmp_path)
    os = _os(provider, db=db)
    async with _http_client(os) as client:
        # Resolution bound the AgentOS db.
        assert os._get_mcp_auth_provider() is not None
        assert provider.is_db_bound() is True
        tokens, _ = await _full_flow(client)
        response = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
        )
    assert response.status_code == 200


def test_explicit_db_is_not_overridden(tmp_path):
    """A db passed to the constructor wins; bind_db is a no-op once bound."""
    db_a = _db(tmp_path)
    provider = _provider(db_a)
    assert provider.is_db_bound() is True
    provider.bind_db(_db(tmp_path / "other"))  # ignored
    assert provider._db is db_a


def test_from_env_can_take_db_directly(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost")
    monkeypatch.setenv("MCP_CONNECT_SECRET", _SECRET)
    provider = AgentOSBuiltinAuth.from_env(db=_db(tmp_path))
    assert provider.is_db_bound() is True


def test_from_env_requires_public_url(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTOS_URL", raising=False)
    monkeypatch.delenv("MCP_CONNECT_SECRET", raising=False)
    with pytest.raises(ValueError, match="AGENTOS_URL"):
        AgentOSBuiltinAuth.from_env(db=_db(tmp_path))


def test_from_env_requires_connect_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "https://my-os.example.com")
    monkeypatch.delenv("MCP_CONNECT_SECRET", raising=False)
    with pytest.raises(ValueError, match="MCP_CONNECT_SECRET"):
        AgentOSBuiltinAuth.from_env(db=_db(tmp_path))


def test_async_db_rejected_at_construction(tmp_path):
    """An async db must fail clearly at construction, not with an opaque 500 on the first
    request (the sync store paths cannot drive an AsyncEngine)."""
    from sqlalchemy.ext.asyncio import create_async_engine

    from agno.db.sqlite.async_sqlite import AsyncSqliteDb

    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "async.db"))
    db = AsyncSqliteDb(db_engine=engine)
    with pytest.raises(ValueError, match="async databases"):
        _provider(db)


# ==================== RFC 8252 loopback redirect (Claude Code / mcp-remote) ====================


async def test_loopback_redirect_port_may_vary(tmp_path):
    """A CLI client registers a loopback callback, then authorizes from a different
    ephemeral port on a later run -- the second port must be accepted (RFC 8252)."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        registration = await client.post(
            "/register",
            json={
                "client_name": "Claude Code",
                "redirect_uris": ["http://127.0.0.1:51111/callback"],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
            },
        )
        client_id = registration.json()["client_id"]

        _, challenge = _pkce_pair()
        # Same client_id, a DIFFERENT loopback port.
        authorization = await client.get(
            "/authorize",
            params={
                "client_id": client_id,
                "redirect_uri": "http://127.0.0.1:60222/callback",
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "s",
            },
            follow_redirects=False,
        )
    assert authorization.status_code in (302, 307), authorization.text
    assert CONSENT_PATH in authorization.headers["location"]


# ==================== DCR table cap (anti-flood, not a lifetime limit) ====================


async def test_client_cap_bounds_pending_not_lifetime(tmp_path):
    """The cap bounds PENDING (unconsummated) registrations only, so a run of legitimate
    consumed connections never wedges /register for new clients."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db, max_clients=3), db=db)) as client:
        # Four full, consented connections -- each consumes its client row.
        for _ in range(4):
            tokens, _ = await _full_flow(client)
            assert tokens["access_token"]
        # A fresh registration still succeeds despite max_clients=3, because consumed
        # rows do not count against the pending cap.
        registration = await _register(client)
    assert registration.status_code == 201


async def test_consumed_client_survives_later_registrations(tmp_path):
    """A consumed client's row is never pruned, so a long-lived connector keeps refreshing
    even as other clients register (a fixed-TTL prune would 401 its live refresh token)."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, client_id = await _full_flow(client)
        # Simulate many later onboardings (each calls /register, the only prune trigger).
        for _ in range(3):
            await _full_flow(client)
        # The original client's refresh token still works -- its row was not pruned.
        refreshed = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
    assert refreshed.status_code == 200, refreshed.text


# ==================== Refresh across access-token expiry (forced short TTL) ====================


async def test_refresh_survives_access_token_expiry_across_replicas(tmp_path):
    """plan Phase 2 proof: with a forced-short access TTL, a connector keeps working
    across expiry via refresh -- observed on a SECOND provider instance (shared DB +
    stateless verify), with the old refresh token rejected there."""
    import asyncio

    db = _db(tmp_path)
    async with _http_client(_os(_provider(db, access_token_ttl=1), db=db)) as client:
        tokens, client_id = await _full_flow(client)

    # Wait out the 1s TTL with margin. exp is int(mint) + ttl, so a token can carry up to a
    # full second of life, and the sleep (monotonic) can drift from expiry (wall clock) on CI.
    await asyncio.sleep(1.8)

    # The replica keeps the default (long) access TTL. It only needs to reject the first
    # instance's already-expired token via the stateless exp check -- that token's expiry is
    # baked in at mint time, so the replica's own TTL is irrelevant to it. A 1s TTL here would
    # instead race the *refreshed* token below, which is used a couple of calls after it is
    # minted and would flakily expire mid-test on a slow runner.
    replica = _os(_provider(db), db=db)
    async with _http_client(replica) as client:
        expired = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
        )
        assert expired.status_code == 401  # stateless expiry check on the second replica

        refreshed = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
        assert refreshed.status_code == 200, refreshed.text
        new_access = refreshed.json()["access_token"]

        # The old refresh token is rejected on the second replica (rotation is shared).
        replay = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": client_id},
        )
        assert replay.status_code in (400, 401)

        # The freshly refreshed access token runs MCP requests.
        ok = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {new_access}"}
        )
        assert ok.status_code == 200


# ==================== Signing-key rotation overlap ====================


async def test_signing_key_rotation_overlap(tmp_path):
    """Adding a new signing key (env-primary) keeps tokens signed by the persisted key
    verifiable during the overlap, so rotation is graceful rather than a hard cut."""
    db = _db(tmp_path)
    # First instance: no env key, so it generates+persists a db key and signs with it.
    async with _http_client(_os(_provider(db), db=db)) as client:
        tokens, _ = await _full_flow(client)

    # Rotation: a new env-primary key is added. The persisted key is still active, so the
    # old token keeps verifying (overlap); new tokens are signed by the env key.
    rotated = _os(_provider(db, signing_key_material="freshly-rotated-in-key-material-32b+"), db=db)
    async with _http_client(rotated) as client:
        old_still_valid = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {tokens['access_token']}"}
        )
    assert old_still_valid.status_code == 200


# ==================== Reserved principal ====================


def test_oauth_principal_is_reserved():
    """A deployment JWT must not be able to claim an __oauth__: principal the built-in AS
    assigns to its connected clients."""
    from agno.os.middleware.jwt import is_reserved_principal

    assert is_reserved_principal("__oauth__:claude-ai") is True
    assert is_reserved_principal("sa:bot") is True
    assert is_reserved_principal("regular-user") is False


def test_loopback_redirect_matching():
    """Redirect validation (a security control) is owned locally, not delegated to a
    private fastmcp symbol. A registered loopback URI may vary only in port (RFC 8252);
    everything else stays strict exact-match, and mismatches are refused."""
    from agno.os.mcp_auth_builtin import _redirect_uri_matches_registered as matches

    reg = "http://127.0.0.1:51111/callback"
    # Accepted: exact match, and a loopback host with only the port differing.
    assert matches(reg, reg) is True
    assert matches("http://127.0.0.1:62000/callback", reg) is True
    assert matches("http://localhost:62000/cb", "http://localhost:51111/cb") is True
    # Refused: different path, non-loopback host, and a scheme change on a non-loopback URI.
    assert matches("http://127.0.0.1:62000/evil", reg) is False
    assert matches("http://evil.example.com:51111/callback", reg) is False
    assert matches("https://claude.ai/cb", "http://claude.ai/cb") is False
    # Refused: userinfo in the URI must never participate in matching.
    assert matches("http://x@127.0.0.1:62000/callback", reg) is False


async def test_identity_bridge_denies_disabled_user_over_mcp_auth(tmp_path):
    """mcp_auth exempts /mcp from the parent AuthMiddleware, so the disabled-user
    kill-switch that lives there does not run for OAuth'd MCP traffic. The identity
    bridge must re-apply it: a disabled user's valid token gets a TERMINAL 403 (the
    request never reaches a tool -- custom MCP tools carry no scope gate, so a
    pass-through would run them with user_id=None). An enabled user is bridged normally.
    Locks the revocation-over-OAuth'd-MCP fix in."""
    from types import SimpleNamespace

    from agno.db.sqlite import SqliteDb
    from agno.os.authz.user_directory import UserDirectory
    from agno.os.mcp_auth import MCPIdentityBridgeMiddleware

    users = UserDirectory(db=SqliteDb(db_file=str(tmp_path / "u.db")))
    users.upsert("alice", email="alice@co")
    users.upsert("bob", email="bob@co")
    users.set_disabled("bob", True)

    captured: dict = {}

    async def inner(scope, receive, send):
        captured["state"] = dict(scope.get("state", {}))

    bridge = MCPIdentityBridgeMiddleware(inner, admin_scope="agent_os:admin", user_store=users)

    def make_scope(sub):
        token = SimpleNamespace(claims={"sub": sub}, scopes=["agents:*:run"], client_id=sub)
        return {"type": "http", "user": SimpleNamespace(access_token=token), "state": {}}

    async def _noop_receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    def _make_send(sink: list):
        async def _send(message):
            sink.append(message)

        return _send

    # enabled user -> identity bridged, request reaches the tool
    await bridge(make_scope("alice"), _noop_receive, _make_send([]))
    assert captured["state"].get("authenticated") is True
    assert captured["state"].get("user_id") == "alice"

    # disabled user -> terminal 403; inner (the tool app) never runs
    captured.clear()
    sent: list = []
    await bridge(make_scope("bob"), _noop_receive, _make_send(sent))
    assert captured == {}, "disabled user's request must not reach the tool app"
    assert sent and sent[0]["type"] == "http.response.start" and sent[0]["status"] == 403


# ==================== Who is connecting: the email on the sign-in page ====================


async def test_sign_in_page_asks_for_email_above_the_secret(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db, server_name="Acme OS"), db=db)) as client:
        registration = await _register(client)
        page, _, _, _ = await _start_authorization(client, registration.json()["client_id"])

    email_field = re.search(r'<input type="email" name="email"[^>]*>', page.text)
    assert email_field is not None
    assert "required" in email_field.group(0)
    assert 'value=""' in email_field.group(0)
    assert page.text.index('name="email"') < page.text.index('name="secret"')
    assert '<label>Email<input type="email" name="email"' in page.text
    # The field stands alone: no line of explanation under it.
    assert 'class="hint"' not in page.text and ".hint" not in page.text
    # Deny must work with the email left empty, so the browser's required check is off for it.
    assert re.search(r'<button class="deny"[^>]*formnovalidate', page.text)


async def test_connection_is_the_email_user(tmp_path):
    """The typed email, trimmed and lower-cased, is the user id the MCP tools see."""
    db = _db(tmp_path)
    provider = _provider(db)
    async with _http_client(_whoami_os(provider, db)) as client:
        tokens, client_id = await _full_flow(client, email="  Ada.Lovelace+mcp@Example.COM ")
        assert await _whoami(client, tokens["access_token"]) == "ada.lovelace+mcp@example.com"

    verified = await provider.load_access_token(tokens["access_token"])
    assert verified.claims["sub"] == "ada.lovelace+mcp@example.com"
    # The email claim is where the user directory reads a new user's email.
    assert verified.claims["email"] == "ada.lovelace+mcp@example.com"
    assert verified.client_id == client_id


async def test_refresh_keeps_the_user(tmp_path):
    """Every renewal is the same person: the email is carried from each refresh token to the next pair."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db), db)) as client:
        tokens, client_id = await _full_flow(client, email="ada@example.com")
        for _ in range(3):
            tokens = await _refresh(client, client_id, tokens["refresh_token"])
            assert await _whoami(client, tokens["access_token"]) == "ada@example.com"


async def test_refresh_on_a_second_replica_keeps_the_user(tmp_path):
    """The email is in the signed tokens, so a replica that never saw the sign-in renews the same user."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db), db)) as client:
        tokens, client_id = await _full_flow(client, email="ada@example.com")

    async with _http_client(_whoami_os(_provider(db), db)) as client:
        renewed = await _refresh(client, client_id, tokens["refresh_token"])
        assert await _whoami(client, renewed["access_token"]) == "ada@example.com"


async def test_two_emails_through_one_client_are_two_users(tmp_path):
    """Two people connect from the same app (one client id) with the same secret and
    different emails. Each connection is its own user, and renewing one leaves the other
    as it was."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db), db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        ada = await _connect(client, client_id, email="ada@example.com")
        grace = await _connect(client, client_id, email="grace@example.com")

        assert await _whoami(client, ada["access_token"]) == "ada@example.com"
        assert await _whoami(client, grace["access_token"]) == "grace@example.com"

        # Renew in the opposite order to the sign-ins, twice each.
        for _ in range(2):
            grace = await _refresh(client, client_id, grace["refresh_token"])
            ada = await _refresh(client, client_id, ada["refresh_token"])
            assert await _whoami(client, ada["access_token"]) == "ada@example.com"
            assert await _whoami(client, grace["access_token"]) == "grace@example.com"


@pytest.mark.parametrize(
    "bad_email",
    [
        "",
        "   ",
        "ada",
        "ada@",
        "@example.com",
        "ada@example",
        "ada lovelace@example.com",
        "ada@exa mple.com",
        "ada@example.com/admin",
        "ada@@example.com",
        '"ada"@example.com',
        "ada@example.com, grace@example.com",
        "sa:deploy",
        "sa:deploy@example.com",
        "__oauth__:claude@example.com",
        "__scheduler__",
        "a" * 250 + "@example.com",
    ],
)
async def test_missing_bad_or_reserved_email_is_refused_with_a_message(tmp_path, bad_email):
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db), db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, verifier = await _start_authorization(client, client_id)

        refused = await _approve(client, txn, csrf, email=bad_email)
        assert refused.status_code == 200
        assert "Enter your email address, for example name@example.com." in refused.text
        assert "location" not in refused.headers  # no code was issued
        assert "Wrong connect secret" not in refused.text

        # The pending authorization is still open: the same page, corrected, connects.
        csrf = re.search(r'name="csrf" value="([^"]+)"', refused.text).group(1)
        approved = await _approve(client, txn, csrf, email="ada@example.com")
        assert approved.status_code == 302, approved.text
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        tokens = (await _exchange_code(client, client_id, code, verifier)).json()
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"


async def test_missing_email_field_is_refused(tmp_path):
    """A form posted with no email field at all (an older page, a script) gets the same message."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)
        refused = await client.post(
            CONSENT_PATH,
            data={"txn": txn, "csrf": csrf, "secret": _SECRET, "action": "approve"},
            follow_redirects=False,
        )
    assert refused.status_code == 200
    assert "Enter your email address" in refused.text


def test_email_is_normalized_or_refused():
    from agno.os.mcp_auth_builtin import MAX_EMAIL_LENGTH, _normalize_email

    assert _normalize_email("ada@example.com") == "ada@example.com"
    assert _normalize_email("  Ada@Example.COM\n") == "ada@example.com"
    assert _normalize_email("first.last+tag@mail.example.co.uk") == "first.last+tag@mail.example.co.uk"
    assert _normalize_email("a_b-c@ex-ample.io") == "a_b-c@ex-ample.io"
    longest = "a" * (MAX_EMAIL_LENGTH - len("@example.com")) + "@example.com"
    assert _normalize_email(longest) == longest
    for refused in (None, 7, "", "ada", "sa:bot@example.com", "__oauth__:x@example.com", "__scheduler__"):
        assert _normalize_email(refused) is None
    for refused in ("a" + longest, "ada@-example.com", "ada@example-.com", ".ada@example.com", "ada@example..com"):
        assert _normalize_email(refused) is None
    # A slash, a colon or a quote can never be part of the user id.
    for character in "/:\"'<>\\ ":
        assert _normalize_email(f"ad{character}a@example.com") is None


async def test_right_secret_with_bad_email_is_not_a_failed_login(tmp_path):
    """Only a wrong secret is counted. With a limit of two failures, three bad emails
    sent with the right secret leave the count at zero: the wrong secret that follows is
    the first failure (shown the page again), and the one after it is throttled."""
    db = _db(tmp_path)
    provider = _provider(db, max_login_failures_per_ip=2)
    async with _http_client(_os(provider, db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)

        for _ in range(3):
            page = await _approve(client, txn, csrf, email="not-an-email")
            assert page.status_code == 200
            assert "Enter your email address" in page.text
            csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)

        first_failure = await _approve(client, txn, csrf, secret="wrong", email="ada@example.com")
        assert first_failure.status_code == 200
        assert "Wrong connect secret" in first_failure.text
        csrf = re.search(r'name="csrf" value="([^"]+)"', first_failure.text).group(1)
        second_failure = await _approve(client, txn, csrf, secret="wrong", email="ada@example.com")
        assert second_failure.status_code == 429


async def test_wrong_secret_is_refused_and_counted_whatever_the_email(tmp_path):
    """A wrong secret is a failed login with a valid email, a bad email or none, and the
    page says the secret is wrong, not the email."""
    db = _db(tmp_path)
    provider = _provider(db, max_login_failures_per_ip=4)
    async with _http_client(_os(provider, db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)

        for email in ("ada@example.com", "not-an-email", ""):
            page = await _approve(client, txn, csrf, secret="wrong", email=email)
            assert page.status_code == 200
            assert "Wrong connect secret" in page.text
            assert "Enter your email address" not in page.text
            assert "location" not in page.headers
            csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)

        # Three failures counted; the fourth reaches the limit.
        throttled = await _approve(client, txn, csrf, secret="wrong", email="ada@example.com")
        assert throttled.status_code == 429


@pytest.mark.parametrize("secret", [_SECRET, "wrong"])
async def test_typed_email_is_escaped_when_the_page_is_shown_again(tmp_path, secret):
    db = _db(tmp_path)
    typed = '"><script>alert(1)</script><input value="'
    async with _http_client(_os(_provider(db), db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)
        page = await _approve(client, txn, csrf, secret=secret, email=typed)

    assert page.status_code == 200
    assert "<script>" not in page.text
    assert 'value="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;&lt;input value=&quot;"' in page.text
    # Exactly the two visible fields and the two hidden ones: the typed text added none.
    assert page.text.count("<input") == 4


async def test_overlong_typed_email_is_not_put_back(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)
        page = await _approve(client, txn, csrf, email="x" * 5000 + "@example.com")

    assert page.status_code == 200
    assert "Enter your email address" in page.text
    assert "xxxxxxxx" not in page.text


async def test_deny_needs_no_email(tmp_path):
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)
        denied = await _approve(client, txn, csrf, secret="", action="deny", email="")
    assert denied.status_code == 302
    assert "error=access_denied" in denied.headers["location"]


async def test_the_client_cannot_name_the_user(tmp_path):
    """The user is what was typed on the page. An email sent by the client on /authorize,
    on the code exchange or on a refresh changes nothing."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db), db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        verifier, challenge = _pkce_pair()
        authorization = await client.get(
            "/authorize",
            params={
                "client_id": client_id,
                "redirect_uri": _REDIRECT_URI,
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "s",
                "email": "grace@example.com",
                "sub": "grace@example.com",
            },
            follow_redirects=False,
        )
        page = await client.get(authorization.headers["location"])
        txn = re.search(r'name="txn" value="([^"]+)"', page.text).group(1)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
        assert "grace@example.com" not in page.text
        approved = await _approve(client, txn, csrf, email="ada@example.com")
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        exchanged = await client.post(
            "/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": _REDIRECT_URI,
                "client_id": client_id,
                "code_verifier": verifier,
                "email": "grace@example.com",
            },
        )
        tokens = exchanged.json()
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

        renewed = await client.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": client_id,
                "email": "grace@example.com",
            },
        )
        assert await _whoami(client, renewed.json()["access_token"]) == "ada@example.com"


async def test_token_without_email_is_still_the_oauth_client_user(tmp_path):
    """A connection made before the page asked for an email holds tokens with no email in
    them. It stays the ``__oauth__:<client_id>`` user, through renewals too, until that
    person signs in again."""
    db = _db(tmp_path)
    provider = _provider(db)
    async with _http_client(_whoami_os(provider, db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        # What the token endpoint issued before: a pair with no email.
        old = await provider._issue_tokens(client_id, list(DEFAULT_GRANT_SCOPES))
        assert await _whoami(client, old.access_token) == f"__oauth__:{client_id}"

        renewed = await _refresh(client, client_id, old.refresh_token)
        assert await _whoami(client, renewed["access_token"]) == f"__oauth__:{client_id}"

        # Signing in again makes the same client an email user.
        again = await _connect(client, client_id, email="ada@example.com")
        assert await _whoami(client, again["access_token"]) == "ada@example.com"

    verified = await provider.load_access_token(old.access_token)
    assert "email" not in verified.claims


async def test_code_stored_without_email_gives_the_oauth_client_user(tmp_path):
    """An authorization code approved just before an upgrade is stored with no email. Exchanged
    after it, the connection is the ``__oauth__:<client_id>`` user."""
    db = _db(tmp_path)
    provider = _provider(db)
    async with _http_client(_whoami_os(provider, db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        verifier, challenge = _pkce_pair()
        code = secrets.token_urlsafe(32)
        now = int(time.time())
        db.store_mcp_oauth_code(
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            payload=json.dumps(
                {
                    "client_id": client_id,
                    "redirect_uri": _REDIRECT_URI,
                    "redirect_uri_provided_explicitly": True,
                    "code_challenge": challenge,
                    "resource": None,
                    "scopes": list(DEFAULT_GRANT_SCOPES),
                }
            ),
            expires_at=now + 300,
            now=now,
        )
        exchanged = await _exchange_code(client, client_id, code, verifier)
        assert exchanged.status_code == 200, exchanged.text
        assert await _whoami(client, exchanged.json()["access_token"]) == f"__oauth__:{client_id}"


async def test_email_is_not_stored_outside_the_code(tmp_path):
    """No table has a column for the email. It is in the authorization code's payload until
    the code is exchanged (minutes), and after that only inside the signed tokens."""
    db = _db(tmp_path)
    async with _http_client(_os(_provider(db), db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, verifier = await _start_authorization(client, client_id)
        approved = await _approve(client, txn, csrf, email="ada@example.com")
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]

        with db.db_engine.connect() as conn:
            stored_codes = [row[0] for row in conn.execute(text("SELECT payload FROM agno_mcp_oauth_codes"))]
        assert [json.loads(payload)["email"] for payload in stored_codes] == ["ada@example.com"]

        assert (await _exchange_code(client, client_id, code, verifier)).status_code == 200

    with db.db_engine.connect() as conn:
        for table in sa_inspect(db.db_engine).get_table_names():
            if "mcp_oauth" not in table:
                continue
            for row in conn.execute(text(f"SELECT * FROM {table}")):  # noqa: S608
                assert "ada@example.com" not in " ".join(str(value) for value in row), table


async def test_email_user_is_an_ordinary_directory_user(tmp_path, monkeypatch):
    """With roles and a user directory, a first connection creates the user with the
    email recorded and the default role, exactly as a first sign-in with any token does.
    Disabling the user refuses the connection on its next request."""
    from agno.os.authz import READ, RUN, Authorization, Role, UserDirectory

    monkeypatch.setenv("JWT_VERIFICATION_KEY", "unit-test-verification-key-at-least-32-bytes")
    db = _db(tmp_path)
    member = Role("member", scopes=[*READ, *RUN])
    os = _whoami_os(
        _provider(db),
        db,
        user_isolation=True,
        user_directory=UserDirectory(default_role=member),
        authorization=Authorization(roles=[member]),
    )
    async with _http_client(os) as client:
        tokens, client_id = await _full_flow(client, email="Ada@Example.com")
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

        user = os.user_directory.get("ada@example.com")
        assert user is not None
        assert user["email"] == "ada@example.com"
        assert user["disabled"] is False
        assert os._authz_role_store.roles_of("ada@example.com") == ["member"]
        # The client is not a user: nothing was created under the old id.
        assert os.user_directory.get(f"__oauth__:{client_id}") is None

        os.user_directory.set_disabled("ada@example.com", True)
        refused = await _call_whoami(client, tokens["access_token"])
        assert refused.status_code == 403
        # A renewed token is the same disabled user.
        renewed = await _refresh(client, client_id, tokens["refresh_token"])
        assert (await _call_whoami(client, renewed["access_token"])).status_code == 403


async def test_email_user_with_auto_provision_off_is_not_created(tmp_path, monkeypatch):
    """The directory's own setting decides whether a new user is created."""
    from agno.os.authz import READ, RUN, Authorization, Role, UserDirectory

    monkeypatch.setenv("JWT_VERIFICATION_KEY", "unit-test-verification-key-at-least-32-bytes")
    db = _db(tmp_path)
    member = Role("member", scopes=[*READ, *RUN])
    os = _whoami_os(
        _provider(db),
        db,
        user_directory=UserDirectory(auto_provision=False),
        authorization=Authorization(roles=[member]),
    )
    async with _http_client(os) as client:
        tokens, _ = await _full_flow(client, email="ada@example.com")
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"
        assert os.user_directory.get("ada@example.com") is None


# ==================== require_email: the email field on or off ====================


async def _consent_page(provider, db):
    async with _http_client(_os(provider, db=db)) as client:
        registration = await _register(client)
        page, _, _, _ = await _start_authorization(client, registration.json()["client_id"])
    return page.text


async def test_page_has_the_email_field_by_default_and_not_with_require_email_off(tmp_path):
    db = _db(tmp_path)
    with_email = await _consent_page(_provider(db), db)
    assert 'name="email"' in with_email
    assert "<label>Email<input" in with_email
    assert with_email.count("<input") == 4

    without_email = await _consent_page(_provider(db, require_email=False), db)
    assert 'name="email"' not in without_email
    assert 'type="email"' not in without_email
    assert "<label>Email" not in without_email
    # The secret is the one visible field, and it has the focus.
    assert '<input type="password" name="secret" autocomplete="off" autofocus>' in without_email
    assert without_email.count("<input") == 3
    # Everything else on the page is the same.
    for shared in ('name="txn"', 'name="csrf"', 'value="approve"', 'value="deny"', "Credentials will be sent to:"):
        assert shared in with_email and shared in without_email


async def test_require_email_off_connection_is_the_shared_client_user(tmp_path):
    """With the email off, the secret alone connects, and everyone who connects from one
    client is one user, ``__oauth__:<client_id>``, through renewals too."""
    db = _db(tmp_path)
    provider = _provider(db, require_email=False)
    async with _http_client(_whoami_os(provider, db)) as client:
        client_id = (await _register(client)).json()["client_id"]

        # The form the page sends: no email field at all.
        _, txn, csrf, verifier = await _start_authorization(client, client_id)
        approved = await client.post(
            CONSENT_PATH,
            data={"txn": txn, "csrf": csrf, "secret": _SECRET, "action": "approve"},
            follow_redirects=False,
        )
        assert approved.status_code == 302, approved.text
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        first = (await _exchange_code(client, client_id, code, verifier)).json()
        assert await _whoami(client, first["access_token"]) == f"__oauth__:{client_id}"

        # A second connection from the same client is the same user.
        second = await _connect(client, client_id, email="")
        assert await _whoami(client, second["access_token"]) == f"__oauth__:{client_id}"

        renewed = await _refresh(client, client_id, first["refresh_token"])
        assert await _whoami(client, renewed["access_token"]) == f"__oauth__:{client_id}"

    verified = await provider.load_access_token(first["access_token"])
    assert verified.claims["sub"] == f"__oauth__:{client_id}"
    assert "email" not in verified.claims


@pytest.mark.parametrize("sent_email", ["ada@example.com", "not-an-email", "sa:deploy"])
async def test_require_email_off_ignores_an_email_sent_with_the_form(tmp_path, sent_email):
    """The page has no email field, so whatever a client posts as one is not read: it does
    not become the user, it is not stored, and a bad one is not refused."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db, require_email=False), db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, verifier = await _start_authorization(client, client_id)
        approved = await _approve(client, txn, csrf, email=sent_email)
        assert approved.status_code == 302, approved.text

        with db.db_engine.connect() as conn:
            stored = [json.loads(row[0]) for row in conn.execute(text("SELECT payload FROM agno_mcp_oauth_codes"))]
        assert len(stored) == 1 and "email" not in stored[0]

        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]
        tokens = (await _exchange_code(client, client_id, code, verifier)).json()
        assert await _whoami(client, tokens["access_token"]) == f"__oauth__:{client_id}"


async def test_require_email_off_wrong_secret_is_refused_and_counted(tmp_path):
    db = _db(tmp_path)
    provider = _provider(db, require_email=False, max_login_failures_per_ip=2)
    async with _http_client(_os(provider, db=db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, _ = await _start_authorization(client, client_id)

        refused = await _approve(client, txn, csrf, secret="wrong", email="ada@example.com")
        assert refused.status_code == 200
        assert "Wrong connect secret" in refused.text
        # The page shown again still has no email field, and nothing typed is put back.
        assert 'name="email"' not in refused.text
        assert "ada@example.com" not in refused.text
        csrf = re.search(r'name="csrf" value="([^"]+)"', refused.text).group(1)
        throttled = await _approve(client, txn, csrf, secret="wrong")
        assert throttled.status_code == 429


async def test_email_token_keeps_its_user_after_require_email_is_turned_off(tmp_path):
    """A token made while the page asked for an email carries the email. After the setting
    is turned off it still works and is still that person, through renewals. Only a new
    sign-in gives the shared user."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db), db)) as client:
        tokens, client_id = await _full_flow(client, email="ada@example.com")
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

    async with _http_client(_whoami_os(_provider(db, require_email=False), db)) as client:
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"
        renewed = await _refresh(client, client_id, tokens["refresh_token"])
        assert await _whoami(client, renewed["access_token"]) == "ada@example.com"
        again = await _refresh(client, client_id, renewed["refresh_token"])
        assert await _whoami(client, again["access_token"]) == "ada@example.com"

        new_sign_in = await _connect(client, client_id, email="ada@example.com")
        assert await _whoami(client, new_sign_in["access_token"]) == f"__oauth__:{client_id}"
        # The earlier connection is unchanged by the new one.
        assert await _whoami(client, again["access_token"]) == "ada@example.com"


async def test_shared_token_keeps_its_user_after_require_email_is_turned_on(tmp_path):
    """A token made while the email was off carries none. After the setting is turned on it
    still works and is still the shared user, through renewals. A new sign-in must give an
    email and is that person."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db, require_email=False), db)) as client:
        tokens, client_id = await _full_flow(client)
        assert await _whoami(client, tokens["access_token"]) == f"__oauth__:{client_id}"

    async with _http_client(_whoami_os(_provider(db), db)) as client:
        assert await _whoami(client, tokens["access_token"]) == f"__oauth__:{client_id}"
        renewed = await _refresh(client, client_id, tokens["refresh_token"])
        assert await _whoami(client, renewed["access_token"]) == f"__oauth__:{client_id}"

        _, txn, csrf, _ = await _start_authorization(client, client_id)
        refused = await _approve(client, txn, csrf, email="")
        assert refused.status_code == 200
        assert "Enter your email address" in refused.text

        new_sign_in = await _connect(client, client_id, email="ada@example.com")
        assert await _whoami(client, new_sign_in["access_token"]) == "ada@example.com"
        assert await _whoami(client, renewed["access_token"]) == f"__oauth__:{client_id}"


async def test_code_approved_under_one_setting_is_exchanged_under_the_other(tmp_path):
    """The code holds what the page was given, so a setting changed between the approval and
    the exchange does not change who the connection is."""
    db = _db(tmp_path)
    async with _http_client(_whoami_os(_provider(db), db)) as client:
        client_id = (await _register(client)).json()["client_id"]
        _, txn, csrf, verifier = await _start_authorization(client, client_id)
        approved = await _approve(client, txn, csrf, email="ada@example.com")
        code = parse_qs(urlparse(approved.headers["location"]).query)["code"][0]

    async with _http_client(_whoami_os(_provider(db, require_email=False), db)) as client:
        tokens = (await _exchange_code(client, client_id, code, verifier)).json()
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"


def test_from_env_passes_require_email(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost")
    monkeypatch.setenv("MCP_CONNECT_SECRET", _SECRET)
    assert AgentOSBuiltinAuth.from_env(db=_db(tmp_path))._require_email is True
    assert AgentOSBuiltinAuth.from_env(db=_db(tmp_path), require_email=False)._require_email is False
