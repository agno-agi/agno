"""Unit tests for AgentOSAuth: MCP sign-in through Agno.

Every test drives the AgentOS over HTTP the way a connector client and a person's browser
do: DCR -> /authorize -> consent -> sign-in on Agno -> the callback -> approve -> PKCE
token exchange -> an MCP call. Agno is a stand-in that serves key sets over real HTTP and
signs assertions with real RSA keys, to the contract the control plane implements.

  1. The happy path: the connection is the verified email, with its case preserved.
  2. The approve step: it names the client, the redirect target, the scopes and the
     email; Deny returns access_denied; approving without signing in is refused; a typed
     email or secret is ignored.
  3. The callback refuses: another browser, a state that does not match, a replayed
     assertion, Agno's error answer, and every kind of bad assertion.
  4. JWT auth off: the key set Agno publishes for the assertion's os_id, cached, read again
     for a new key id, bounded, and a clear refusal when Agno is down. Tokens already
     issued keep working while Agno is down.
  5. JWT auth on: the redirect names the keys' thumbprints, and the assertion verifies with
     the AgentOS's own keys from every source, with no call to Agno.
  6. Startup: the refusal when a security key stands in for JWT auth.
  7. Configuration: Agno's URLs from arguments or the environment.
"""

import pytest

pytest.importorskip("fastmcp")

import asyncio  # noqa: E402
import base64  # noqa: E402
import hashlib  # noqa: E402
import hmac  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import re  # noqa: E402
import secrets  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402
from functools import lru_cache  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
from typing import Any, Dict, Optional  # noqa: E402
from urllib.parse import parse_qs, urlparse  # noqa: E402

import httpx  # noqa: E402
import jwt  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402
from jwt.algorithms import RSAAlgorithm  # noqa: E402

from agno.agent import Agent  # noqa: E402
from agno.os import AgentOS, MCPServerConfig  # noqa: E402
from agno.os.mcp_auth_agno import CALLBACK_PATH, AgentOSAuth, _state_cookie  # noqa: E402
from agno.os.mcp_auth_builtin import CONSENT_PATH, DEFAULT_GRANT_SCOPES, _csrf_cookie  # noqa: E402

_OS_ID = "6f1c2a9e-3b4d-4e5f-8a7b-9c0d1e2f3a4b"
_OTHER_OS_ID = "0b6d1e8f-7a2c-4d3e-9f10-2a3b4c5d6e7f"
_CALLBACK_URL = "http://localhost/mcp-auth/agno/callback"
_SIGN_IN_URL = "https://os.agno.test/connect/mcp"
_REDIRECT_URI = "http://localhost:9999/callback"
_MCP_INIT_BODY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}
_MCP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
# A claim the stand-in leaves out of an assertion.
_DROP = object()


@lru_cache(maxsize=None)
def _rsa_key(n: int) -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _Agno:
    """A stand-in for Agno's control plane.

    It serves each operating system's key set at
    ``{api_url}/operating-systems/{os_id}/jwks.json`` over real HTTP and signs sign-in
    assertions the way the control plane does. ``os_id`` is the AgentOS the assertions
    name; ``others`` are more operating systems, each with its own key under ``key-1``.
    """

    def __init__(self, os_id: str = _OS_ID) -> None:
        self.os_id = os_id
        self.kid, self.key = "key-1", _rsa_key(0)
        self.published: Dict[str, rsa.RSAPrivateKey] = {self.kid: self.key}
        self.others: Dict[str, rsa.RSAPrivateKey] = {}
        self.requests = 0
        self.reads: Dict[str, int] = {}
        self.key_set_status = 200
        self.key_set_body: Optional[bytes] = None
        agno = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                agno.requests += 1
                match = re.fullmatch(r"/api/v1/operating-systems/([^/]+)/jwks\.json", self.path)
                os_id = match.group(1) if match else None
                if os_id != agno.os_id and os_id not in agno.others:
                    self.send_response(404)
                    self.end_headers()
                    return
                agno.reads[os_id] = agno.reads.get(os_id, 0) + 1
                body = agno.key_set_body if agno.key_set_body is not None else json.dumps(agno.jwks(os_id)).encode()
                self.send_response(agno.key_set_status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._stopped = False
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    @property
    def api_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/api/v1"

    @property
    def key_set_reads(self) -> int:
        return self.reads.get(self.os_id, 0)

    def jwks(self, os_id: str) -> Dict[str, Any]:
        published = self.published if os_id == self.os_id else {"key-1": self.others[os_id]}
        keys = []
        for kid, key in published.items():
            jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
            keys.append({**jwk, "kid": kid, "use": "sig", "alg": "RS256"})
        return {"keys": keys}

    def rotate(self) -> None:
        """Sign with a new key and publish only that one."""
        self.kid, self.key = "key-2", _rsa_key(1)
        self.published = {self.kid: self.key}

    def stop(self) -> None:
        if not self._stopped:
            self._stopped = True
            self._server.shutdown()
            self._server.server_close()

    def claims(self, state: str, email: str = "ada@example.com", iat_offset: int = 0, lifetime: int = 60, **overrides):
        now = int(time.time()) + iat_offset
        claims = {
            "iss": "agent-os-api",
            "aud": _CALLBACK_URL,
            "sub": email,
            "email": email,
            "email_verified": True,
            "nonce": state,
            "os_id": self.os_id,
            "iat": now,
            "exp": now + lifetime,
            **overrides,
        }
        return {k: v for k, v in claims.items() if v is not _DROP}

    def assertion(self, state: str, key: Any = None, kid: Any = None, **claims: Any) -> str:
        headers = {} if kid is _DROP else {"kid": kid or self.kid}
        return jwt.encode(self.claims(state, **claims), key or self.key, algorithm="RS256", headers=headers)


def _pem(key: rsa.RSAPrivateKey) -> str:
    return key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()


def _contract_thumbprint(key: rsa.RSAPrivateKey) -> str:
    """The thumbprint as the sign-in contract writes it out."""
    der = key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unsigned(header: Dict[str, Any], claims: Dict[str, Any], sign: Any) -> str:
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
    return f"{signing_input}.{_b64(sign(signing_input.encode()))}"


def _hs256_with_public_key(agno: _Agno, state: str) -> str:
    """The algorithm-confusion forgery: HS256 keyed with Agno's published public key."""
    public_pem = agno.key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return _unsigned(
        {"alg": "HS256", "typ": "JWT", "kid": agno.kid},
        agno.claims(state),
        lambda data: hmac.new(public_pem, data, hashlib.sha256).digest(),
    )


def _alg_none(agno: _Agno, state: str) -> str:
    return _unsigned({"alg": "none", "typ": "JWT", "kid": agno.kid}, agno.claims(state), lambda data: b"")


@pytest.fixture(autouse=True)
def _no_deployment_auth(monkeypatch):
    """Each test sets the JWT keys and security key it is about, and no others."""
    for name in ("JWT_VERIFICATION_KEY", "JWT_JWKS_FILE", "OS_SECURITY_KEY", "AGNO_SIGN_IN_URL", "AGNO_OS_API_URL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def agno():
    stand_in = _Agno()
    yield stand_in
    stand_in.stop()


def _db(tmp_path):
    from agno.db.sqlite import SqliteDb

    return SqliteDb(db_file=str(tmp_path / "agno_sign_in.db"))


def _provider(db, agno: _Agno, **kwargs) -> AgentOSAuth:
    kwargs.setdefault("url", "http://localhost")
    kwargs.setdefault("sign_in_url", _SIGN_IN_URL)
    kwargs.setdefault("api_url", agno.api_url)
    return AgentOSAuth(db=db, **kwargs)


async def _whoami_tool() -> str:
    """The user id the MCP tools see for this request."""
    from fastmcp.server.dependencies import get_http_request

    return str(getattr(get_http_request().state, "user_id", None))


def _os(provider, db, **agentos_kwargs) -> AgentOS:
    return AgentOS(
        agents=[Agent(id="demo-agent", name="Demo Agent")],
        db=db,
        mcp_auth=provider,
        mcp_server=MCPServerConfig(tools=[_whoami_tool], enable_builtin_tools=False),
        **agentos_kwargs,
    )


@asynccontextmanager
async def _browser(os: AgentOS):
    app = os.get_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            yield client


@asynccontextmanager
async def _two_browsers(os: AgentOS):
    """Two browsers with their own cookies, on one running AgentOS."""
    app = os.get_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as first:
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as second:
                yield first, second


@asynccontextmanager
async def _connected(tmp_path, agno: _Agno, **kwargs):
    db = _db(tmp_path)
    async with _browser(_os(_provider(db, agno, **kwargs), db)) as client:
        yield client


def _pkce_pair():
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


async def _register(client) -> str:
    response = await client.post(
        "/register",
        json={
            "client_name": "Test Connector",
            "redirect_uris": [_REDIRECT_URI],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["client_id"]


async def _authorize(client, client_id):
    """/authorize for a registered client. Returns (consent URL, PKCE verifier)."""
    verifier, challenge = _pkce_pair()
    response = await client.get(
        "/authorize",
        params={
            "client_id": client_id,
            "redirect_uri": _REDIRECT_URI,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "client-state",
        },
    )
    assert response.status_code in (302, 307), response.text
    return response.headers["location"], verifier


async def _leave_for_sign_in(client, client_id=None):
    """Register (unless given a client) and follow the consent page to Agno.

    Returns (client_id, PKCE verifier, the sign-in URL, the state it carries).
    """
    client_id = client_id or await _register(client)
    consent_url, verifier = await _authorize(client, client_id)
    response = await client.get(consent_url)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    state = parse_qs(urlparse(location).query)["state"][0]
    return client_id, verifier, location, state


def _cookie_for(state: str) -> str:
    """The name of the cookie the browser keeps ``state`` in."""
    return _state_cookie(state.split(".", 1)[0])


async def _come_back(client, assertion: str, state: str):
    """The browser's return from Agno to the callback."""
    return await client.get(CALLBACK_PATH, params={"assertion": assertion, "state": state})


def _form_fields(page) -> Dict[str, str]:
    return {
        "txn": re.search(r'name="txn" value="([^"]+)"', page.text).group(1),
        "csrf": re.search(r'name="csrf" value="([^"]+)"', page.text).group(1),
    }


async def _submit(client, page, action="approve", **extra):
    return await client.post(CONSENT_PATH, data={**_form_fields(page), "action": action, **extra})


async def _exchange_response(client, client_id, approved, verifier):
    query = parse_qs(urlparse(approved.headers["location"]).query)
    return await client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": query["code"][0],
            "redirect_uri": _REDIRECT_URI,
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )


async def _exchange(client, client_id, approved, verifier):
    response = await _exchange_response(client, client_id, approved, verifier)
    assert response.status_code == 200, response.text
    return response.json()


async def _connect(client, agno: _Agno, email="ada@example.com", client_id=None, typed=None, **assertion):
    """The whole connector flow, signing in on Agno as ``email``. ``typed`` adds fields to
    the approve form; ``assertion`` changes how Agno signs. Returns (tokens, client_id)."""
    client_id, verifier, _, state = await _leave_for_sign_in(client, client_id)
    page = await _come_back(client, agno.assertion(state, email=email, **assertion), state)
    assert page.status_code == 200, page.text
    approved = await _submit(client, page, **(typed or {}))
    assert approved.status_code == 302, approved.text
    return await _exchange(client, client_id, approved, verifier), client_id


async def _call_tool(client, access_token, name, arguments):
    headers = {**_MCP_HEADERS, "Authorization": f"Bearer {access_token}"}
    opened = await client.post("/mcp", json=_MCP_INIT_BODY, headers=headers)
    assert opened.status_code == 200, opened.text
    if opened.headers.get("mcp-session-id"):
        headers["mcp-session-id"] = opened.headers["mcp-session-id"]
    call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    response = await client.post("/mcp", json=call, headers=headers)
    assert response.status_code == 200, response.text
    data = next(line[len("data:") :] for line in response.text.splitlines() if line.startswith("data:"))
    return json.loads(data)["result"]


async def _whoami(client, access_token) -> str:
    result = await _call_tool(client, access_token, "_whoami_tool", {})
    return result["structuredContent"]["result"]


async def _refresh_response(client, client_id, refresh_token):
    return await client.post(
        "/token", data={"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client_id}
    )


async def _refresh(client, client_id, refresh_token):
    response = await _refresh_response(client, client_id, refresh_token)
    assert response.status_code == 200, response.text
    return response.json()


def _is_approve_page(response) -> bool:
    return "Signed in as" in response.text or 'name="csrf"' in response.text


# ==================== The happy path ====================


async def test_sign_in_on_agno_connects_as_the_verified_email(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        tokens, _ = await _connect(client, agno, email="Ada@Example.com")
        assert await _whoami(client, tokens["access_token"]) == "Ada@Example.com"
        unauthenticated = await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)

    # JWT auth off: the key set Agno publishes for the assertion's os_id, read once.
    assert agno.reads == {_OS_ID: 1}
    assert tokens["token_type"].lower() == "bearer"
    assert tokens["refresh_token"]
    assert set(tokens["scope"].split()) == set(DEFAULT_GRANT_SCOPES)
    assert unauthenticated.status_code == 401


async def test_consent_sends_the_browser_to_agno_with_a_state_it_keeps(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        consent_url, _ = await _authorize(client, await _register(client))
        response = await client.get(consent_url)

    location = urlparse(response.headers["location"])
    query = parse_qs(location.query)
    assert response.status_code == 302
    assert f"{location.scheme}://{location.netloc}{location.path}" == _SIGN_IN_URL
    # JWT auth off: no key, and no os id to set.
    assert set(query) == {"redirect_uri", "state"}
    assert query["redirect_uri"] == [_CALLBACK_URL]
    state = query["state"][0]
    assert 0 < len(state) <= 512
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{_cookie_for(state)}={state};")
    assert re.fullmatch(r"agno_mcp_sign_in_[0-9a-f]{16}", _cookie_for(state))
    assert f"Path={CALLBACK_PATH}" in cookie
    assert "HttpOnly" in cookie
    assert "Secure" not in cookie  # http://localhost: a Secure cookie would not come back
    assert response.headers["referrer-policy"] == "no-referrer"


async def test_state_cookie_is_secure_on_an_https_deployment(tmp_path, agno):
    async with _connected(tmp_path, agno, url="https://my-os.up.railway.app") as client:
        consent_url, _ = await _authorize(client, await _register(client))
        response = await client.get(consent_url)

    assert response.status_code == 302
    assert "Secure" in response.headers["set-cookie"]
    assert parse_qs(urlparse(response.headers["location"]).query)["redirect_uri"] == [
        "https://my-os.up.railway.app/mcp-auth/agno/callback"
    ]


# ==================== The approve step ====================


async def test_approve_page_names_the_client_target_scopes_and_email(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        page = await _come_back(client, agno.assertion(state, email="Ada@Example.com"), state)

    assert page.status_code == 200
    assert "Test Connector" in page.text
    assert _REDIRECT_URI in page.text
    for scope in DEFAULT_GRANT_SCOPES:
        assert f"<code>{scope}</code>" in page.text
    assert "Signed in as <strong>Ada@Example.com</strong>" in page.text
    # Nothing to type: no secret and no email field.
    assert 'type="password"' not in page.text
    assert 'name="email"' not in page.text
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["cache-control"] == "no-store"
    # The state cookie is spent.
    assert f'{_cookie_for(state)}=""' in page.headers.get("set-cookie", "")


async def test_deny_returns_access_denied_to_the_client(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        page = await _come_back(client, agno.assertion(state), state)
        denied = await _submit(client, page, action="deny")
        assert (await _submit(client, page)).status_code == 404

    query = parse_qs(urlparse(denied.headers["location"]).query)
    assert denied.status_code == 302
    assert denied.headers["location"].startswith(_REDIRECT_URI)
    assert query["error"] == ["access_denied"]
    assert query["state"] == ["client-state"]
    assert "code" not in query


async def test_approve_without_signing_in_is_refused(tmp_path, agno):
    """A pending authorization that did not go through sign-in cannot be approved: not
    with the CSRF token of another approve page, and not with a CSRF pair the caller made
    up for it, whatever email and secret are typed."""
    async with _connected(tmp_path, agno) as client:
        client_id, _, _, state = await _leave_for_sign_in(client)
        signed_in_page = await _come_back(client, agno.assertion(state, email="mallory@example.com"), state)
        consent_url, _ = await _authorize(client, client_id)
        not_signed_in = parse_qs(urlparse(consent_url).query)["txn"][0]
        typed = {"action": "approve", "email": "root@example.com", "secret": "a-connect-secret-1234"}
        borrowed = await client.post(
            CONSENT_PATH,
            data={"txn": not_signed_in, "csrf": _form_fields(signed_in_page)["csrf"], **typed},
        )
        # A browser can set its own cookies, so the CSRF check alone must not be the gate.
        made_up = await client.post(
            CONSENT_PATH,
            data={"txn": not_signed_in, "csrf": "made-up", **typed},
            headers={"Cookie": f"{_csrf_cookie(not_signed_in)}=made-up"},
        )

    assert signed_in_page.status_code == 200
    assert borrowed.status_code == 400
    assert "location" not in borrowed.headers
    assert made_up.status_code == 404
    assert "location" not in made_up.headers


async def test_the_consent_url_id_cannot_approve_after_sign_in(tmp_path, agno):
    """The id in the consent URL is known to the client that started the flow. After the
    person signs in it is spent, so it cannot approve on their behalf."""
    async with _connected(tmp_path, agno) as client:
        client_id = await _register(client)
        consent_url, _ = await _authorize(client, client_id)
        leaving = await client.get(consent_url)
        state = parse_qs(urlparse(leaving.headers["location"]).query)["state"][0]
        page = await _come_back(client, agno.assertion(state), state)
        response = await _submit(client, page, txn=parse_qs(urlparse(consent_url).query)["txn"][0])

    assert page.status_code == 200
    assert response.status_code == 404
    assert "location" not in response.headers


async def test_a_typed_email_or_secret_is_ignored(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        typed = {"email": "root@example.com", "secret": "a-connect-secret-1234"}
        tokens, _ = await _connect(client, agno, email="ada@example.com", typed=typed)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"


async def test_a_signed_in_authorization_cannot_start_sign_in_again(tmp_path, agno):
    """The approve page's pending authorization lives under an id only that page holds;
    it cannot be sent to sign-in again under another person."""
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        page = await _come_back(client, agno.assertion(state), state)
        again = await client.get(CONSENT_PATH, params={"txn": _form_fields(page)["txn"]})

    assert again.status_code == 404
    assert "location" not in again.headers


# ==================== What the callback refuses ====================


async def test_callback_in_another_browser_is_refused(tmp_path, agno):
    db = _db(tmp_path)
    async with _two_browsers(_os(_provider(db, agno), db)) as (client, other_browser):
        _, _, _, state = await _leave_for_sign_in(client)
        assertion = agno.assertion(state)
        elsewhere = await _come_back(other_browser, assertion, state)
        # The pending authorization is untouched: the browser that left can still finish.
        page = await _come_back(client, assertion, state)

    assert elsewhere.status_code == 400
    assert not _is_approve_page(elsewhere)
    assert page.status_code == 200


async def test_state_that_does_not_match_the_cookie_is_refused(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        _, _, _, first_state = await _leave_for_sign_in(client)
        client_id = await _register(client)
        consent_url, _ = await _authorize(client, client_id)
        other_state = f"{parse_qs(urlparse(consent_url).query)['txn'][0]}.made-up"
        # The browser holds first_state; Agno answers for a pending authorization it has
        # no state for, then for the right one with another random part.
        response = await _come_back(client, agno.assertion(other_state), other_state)
        altered_state = f"{first_state.split('.', 1)[0]}.made-up"
        altered = await _come_back(client, agno.assertion(altered_state), altered_state)

    assert first_state != other_state
    assert response.status_code == 400
    assert not _is_approve_page(response)
    assert altered.status_code == 400
    assert not _is_approve_page(altered)


async def test_two_sign_ins_in_one_browser_both_finish(tmp_path, agno):
    """Each pending authorization keeps its own state cookie, so a second sign-in started
    in the same browser does not strand the first."""
    async with _connected(tmp_path, agno) as client:
        first_client, first_verifier, _, first_state = await _leave_for_sign_in(client)
        second_client, second_verifier, _, second_state = await _leave_for_sign_in(client)
        first = await _come_back(client, agno.assertion(first_state), first_state)
        second = await _come_back(client, agno.assertion(second_state, email="grace@example.com"), second_state)
        # Both approve pages are open. The first is approved after the second was served,
        # so each needs its own CSRF token too.
        first_approved = await _submit(client, first)
        second_approved = await _submit(client, second)
        assert first_approved.status_code == 302, first_approved.text
        assert second_approved.status_code == 302, second_approved.text
        first_tokens = await _exchange(client, first_client, first_approved, first_verifier)
        second_tokens = await _exchange(client, second_client, second_approved, second_verifier)
        assert await _whoami(client, first_tokens["access_token"]) == "ada@example.com"
        assert await _whoami(client, second_tokens["access_token"]) == "grace@example.com"

    assert first.status_code == 200
    assert "Signed in as <strong>ada@example.com</strong>" in first.text
    assert second.status_code == 200
    assert "Signed in as <strong>grace@example.com</strong>" in second.text


async def test_an_assertion_is_used_once(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        assertion = agno.assertion(state)
        first = await _come_back(client, assertion, state)
        # A replay that sends the spent state cookie back by hand.
        second = await client.get(
            CALLBACK_PATH,
            params={"assertion": assertion, "state": state},
            headers={"Cookie": f"{_cookie_for(state)}={state}"},
        )

    assert first.status_code == 200
    assert second.status_code == 404
    assert not _is_approve_page(second)


async def test_concurrent_returns_with_one_assertion_give_one_approve_page(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        assertion = agno.assertion(state)
        responses = await asyncio.gather(*(_come_back(client, assertion, state) for _ in range(4)))

    assert sorted(r.status_code for r in responses) == [200, 404, 404, 404]


async def test_agno_error_answer_returns_access_denied_to_the_client(tmp_path, agno, caplog):
    caplog.set_level(logging.INFO)
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        response = await client.get(CALLBACK_PATH, params={"error": "access_denied", "state": state})
        # The pending authorization is closed: the same state cannot sign in afterwards.
        late = await client.get(
            CALLBACK_PATH,
            params={"assertion": agno.assertion(state), "state": state},
            headers={"Cookie": f"{_cookie_for(state)}={state}"},
        )

    query = parse_qs(urlparse(response.headers["location"]).query)
    assert response.status_code == 302
    assert response.headers["location"].startswith(_REDIRECT_URI)
    assert query["error"] == ["access_denied"]
    assert query["state"] == ["client-state"]
    assert "code" not in query
    assert f'{_cookie_for(state)}=""' in response.headers.get("set-cookie", "")
    assert [(r.levelname, r.message) for r in caplog.records if "cancelled" in r.message] == [
        ("INFO", "MCP sign-in cancelled")
    ]
    assert late.status_code == 404
    assert not _is_approve_page(late)


async def test_agno_error_answer_in_another_browser_is_refused(tmp_path, agno):
    """Only the browser that left for sign-in can end the pending authorization, and the
    error text is not shown back."""
    db = _db(tmp_path)
    async with _two_browsers(_os(_provider(db, agno), db)) as (client, other_browser):
        _, _, _, state = await _leave_for_sign_in(client)
        elsewhere = await other_browser.get(CALLBACK_PATH, params={"error": "made-up-error", "state": state})
        # The pending authorization is untouched: the browser that left can still finish.
        page = await _come_back(client, agno.assertion(state), state)

    assert elsewhere.status_code == 400
    assert "made-up-error" not in elsewhere.text
    assert "location" not in elsewhere.headers
    assert page.status_code == 200


_BAD_ASSERTIONS = {
    "signed by another key under the published key id": lambda a, s: a.assertion(s, key=_rsa_key(2)),
    "signed with a key Agno does not publish": lambda a, s: a.assertion(s, key=_rsa_key(2), kid="key-unknown"),
    "with no key id": lambda a, s: a.assertion(s, kid=_DROP),
    "an ordinary token for this AgentOS": lambda a, s: a.assertion(s, aud=_OS_ID),
    "issued for another AgentOS's callback": lambda a, s: a.assertion(
        s, aud="https://other-os.example.com/mcp-auth/agno/callback"
    ),
    "with this origin but not the callback as audience": lambda a, s: a.assertion(s, aud="http://localhost"),
    "with the callback URL plus a trailing slash": lambda a, s: a.assertion(s, aud=f"{_CALLBACK_URL}/"),
    "with an audience list": lambda a, s: a.assertion(s, aud=[_CALLBACK_URL, "other"]),
    "with no audience": lambda a, s: a.assertion(s, aud=_DROP),
    "from another issuer": lambda a, s: a.assertion(s, iss="someone-else"),
    "with no issuer": lambda a, s: a.assertion(s, iss=_DROP),
    "issued for another sign-in": lambda a, s: a.assertion(s, nonce="someone-elses-state"),
    "with no nonce": lambda a, s: a.assertion(s, nonce=_DROP),
    "with an unverified email": lambda a, s: a.assertion(s, email_verified=False),
    "with no email_verified": lambda a, s: a.assertion(s, email_verified=_DROP),
    "with email_verified as a string": lambda a, s: a.assertion(s, email_verified="true"),
    "that lives a day": lambda a, s: a.assertion(s, lifetime=24 * 3600),
    "that has expired": lambda a, s: a.assertion(s, iat_offset=-600),
    "issued in the future": lambda a, s: a.assertion(s, iat_offset=600),
    "with iat that is not a number": lambda a, s: a.assertion(s, iat=[1]),
    "with no email": lambda a, s: a.assertion(s, email=_DROP),
    "with an email that is not an address": lambda a, s: a.assertion(s, email="not-an-email"),
    "with a control character in the address": lambda a, s: a.assertion(s, email="reader\x00@example.org"),
    "with a path separator in the address": lambda a, s: a.assertion(s, email="reader/admin@example.org"),
    "with a service account prefix": lambda a, s: a.assertion(s, email="sa:robot@example.org"),
    "with a connector principal prefix": lambda a, s: a.assertion(s, email="__oauth__:robot@example.org"),
    "with a reserved id for an email": lambda a, s: a.assertion(s, email="sa:admin"),
    "HS256 keyed with the public key": _hs256_with_public_key,
    "with alg none": _alg_none,
    "that is not a JWT": lambda a, s: "not-a-jwt",
    "that is empty": lambda a, s: "",
}


@pytest.mark.parametrize("make", list(_BAD_ASSERTIONS.values()), ids=list(_BAD_ASSERTIONS))
async def test_bad_assertion_is_refused(tmp_path, agno, make):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        response = await _come_back(client, make(agno, state), state)

    assert response.status_code == 400
    assert "Sign-in could not be confirmed" in response.text
    assert not _is_approve_page(response)


# ==================== JWT auth off: the key set Agno publishes ====================


@pytest.mark.parametrize("os_id", ["not-a-uuid", "../../admin", 12345, _DROP], ids=["word", "path", "number", "none"])
async def test_os_id_that_is_not_a_uuid_is_refused_without_a_call_to_agno(tmp_path, agno, os_id):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        response = await _come_back(client, agno.assertion(state, os_id=os_id), state)

    assert response.status_code == 400
    assert not _is_approve_page(response)
    assert agno.requests == 0


async def test_os_id_must_name_the_os_whose_key_signed(tmp_path, agno):
    agno.others[_OTHER_OS_ID] = _rsa_key(2)
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        # Signed with this OS's key, but naming another OS that publishes another key-1.
        response = await _come_back(client, agno.assertion(state, os_id=_OTHER_OS_ID), state)

    assert response.status_code == 400
    assert not _is_approve_page(response)
    assert agno.reads == {_OTHER_OS_ID: 1}


async def test_any_registration_of_this_address_can_sign_in(tmp_path, agno):
    """Without verification keys, an assertion Agno signed for another registration of this
    address (another organization's) is accepted: that is what JWT auth off allows."""
    agno.others[_OTHER_OS_ID] = _rsa_key(2)
    async with _connected(tmp_path, agno) as client:
        tokens, _ = await _connect(client, agno, email="grace@example.com", key=_rsa_key(2), os_id=_OTHER_OS_ID)
        assert await _whoami(client, tokens["access_token"]) == "grace@example.com"


async def test_key_sets_held_are_bounded(tmp_path, agno, monkeypatch):
    monkeypatch.setattr("agno.os.mcp_auth_agno.KEY_SETS_HELD", 2)
    second, third = _OTHER_OS_ID, "5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d"
    agno.others = {second: _rsa_key(1), third: _rsa_key(2)}
    signers = {_OS_ID: agno.key, **agno.others}
    async with _connected(tmp_path, agno) as client:
        for os_id in (_OS_ID, second, third, third, _OS_ID):
            await _connect(client, agno, key=signers[os_id], os_id=os_id)

    # The first OS's key set was dropped for the third, so it was read again; the third's
    # was still held.
    assert agno.reads == {_OS_ID: 2, second: 1, third: 1}


async def test_cold_sign_in_after_an_unrelated_key_lookup(tmp_path, agno, monkeypatch):
    monkeypatch.setattr("agno.os.mcp_auth_agno.KEY_DISCOVERY_BURST", 1)
    monkeypatch.setattr("agno.os.mcp_auth_agno.KEY_DISCOVERY_INTERVAL", 0.5)
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        missing = agno.assertion(state, os_id=_OTHER_OS_ID)
        assert (await _come_back(client, missing, state)).status_code == 400
        assert (await _come_back(client, missing, state)).status_code == 404
        assert agno.requests == 1
        tokens, _ = await _connect(client, agno)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"
        assert agno.requests == 2


async def test_key_discovery_paces_reads_after_the_initial_burst(tmp_path, agno, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from agno.os import mcp_auth_agno

    provider = _provider(_db(tmp_path), agno)
    wait = AsyncMock()
    monkeypatch.setattr(mcp_auth_agno, "time", SimpleNamespace(monotonic=lambda: 100.0))
    monkeypatch.setattr(mcp_auth_agno, "asyncio", SimpleNamespace(sleep=wait))
    for _ in range(mcp_auth_agno.KEY_DISCOVERY_BURST):
        await provider._admit_discovery("office")
    wait.assert_not_awaited()
    await provider._admit_discovery("office")
    wait.assert_awaited_once_with(mcp_auth_agno.KEY_DISCOVERY_INTERVAL)


async def test_key_discovery_reserves_space_for_another_peer(tmp_path, agno):
    from agno.os.mcp_auth_agno import _DiscoveryBusy

    provider = _provider(_db(tmp_path), agno)
    async with provider._discovery_lock:
        first = asyncio.create_task(provider._admit_discovery("office"))
        second = asyncio.create_task(provider._admit_discovery("office"))
        await asyncio.sleep(0)
        with pytest.raises(_DiscoveryBusy):
            await provider._admit_discovery("office")
        other = asyncio.create_task(provider._admit_discovery("other-office"))
        await asyncio.sleep(0)
        assert not other.done()
    await asyncio.gather(first, second, other)
    assert not provider._waiting_peers


async def test_callbacks_behind_one_unread_key_set_are_bounded(tmp_path, agno, monkeypatch):
    """Callbacks that name one os id wait behind its key set while it waits for a discovery
    slot. Only a few may queue there, however many arrive for one pending authorization."""
    from agno.os import mcp_auth_agno

    monkeypatch.setattr(mcp_auth_agno, "KEY_DISCOVERY_INTERVAL", 0.5)
    burst = mcp_auth_agno.KEY_DISCOVERY_BURST
    async with _connected(tmp_path, agno) as client:
        for _ in range(burst):
            _, _, _, state = await _leave_for_sign_in(client)
            await _come_back(client, agno.assertion(state, key=_rsa_key(2), os_id=str(uuid.uuid4())), state)
        _, _, _, state = await _leave_for_sign_in(client)
        forged = agno.assertion(state, key=_rsa_key(2), os_id=str(uuid.uuid4()))
        requests_before = agno.requests
        responses = await asyncio.gather(*(_come_back(client, forged, state) for _ in range(30)))

    busy = [response for response in responses if response.status_code == 429]
    assert sorted(response.status_code for response in responses) == [400] * burst + [429] * (30 - burst)
    assert all(response.headers["retry-after"] for response in busy)
    assert agno.requests == requests_before + 1


async def test_missing_registration_keeps_cached_sign_in_keys(tmp_path, agno, monkeypatch):
    monkeypatch.setattr("agno.os.mcp_auth_agno.KEY_SETS_HELD", 1)
    async with _connected(tmp_path, agno) as client:
        await _connect(client, agno)
        _, _, _, state = await _leave_for_sign_in(client)
        assert (await _come_back(client, agno.assertion(state, os_id=_OTHER_OS_ID), state)).status_code == 400
        await _connect(client, agno)
    assert agno.requests == 2


async def test_key_set_is_reused_then_read_again_for_a_new_key(tmp_path, agno, monkeypatch):
    monkeypatch.setattr("agno.os.mcp_auth_agno.KEY_SET_MIN_REFETCH", 0.0)
    async with _connected(tmp_path, agno) as client:
        first, client_id = await _connect(client, agno)
        await _connect(client, agno, client_id=client_id)
        reads_before_rotation = agno.key_set_reads

        agno.rotate()
        rotated, _ = await _connect(client, agno, email="grace@example.com", client_id=client_id)
        reads_after_rotation = agno.key_set_reads

        # Agno no longer publishes key-1, so an assertion signed with it is refused.
        _, _, _, state = await _leave_for_sign_in(client, client_id)
        stale = await _come_back(client, agno.assertion(state, key=_rsa_key(0), kid="key-1"), state)

        assert await _whoami(client, rotated["access_token"]) == "grace@example.com"
        # A token issued before the rotation is this AgentOS's own and still works.
        assert await _whoami(client, first["access_token"]) == "ada@example.com"

    assert reads_before_rotation == 1
    assert reads_after_rotation == 2
    assert stale.status_code == 400


async def test_unknown_key_ids_do_not_each_read_the_key_set(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        await _connect(client, agno)
        reads_after_sign_in = agno.key_set_reads
        for attempt in range(3):
            _, _, _, state = await _leave_for_sign_in(client)
            forged = await _come_back(client, agno.assertion(state, key=_rsa_key(1), kid=f"made-up-{attempt}"), state)
            assert forged.status_code == 400

    assert reads_after_sign_in == 1
    assert agno.key_set_reads == 1


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.mark.parametrize("outage", ["stopped", "error status", "not JSON", "not a key set"])
async def test_agno_down_gives_a_clear_refusal(tmp_path, agno, outage):
    from agno.utils import log as agno_log

    records = _Records()
    agno_log.logger.addHandler(records)
    try:
        async with _connected(tmp_path, agno) as client:
            _, _, _, state = await _leave_for_sign_in(client)
            if outage == "stopped":
                agno.stop()
            elif outage == "error status":
                agno.key_set_status = 500
            elif outage == "not JSON":
                agno.key_set_body = b"<html>maintenance</html>"
            else:
                agno.key_set_body = b'{"keys": "none"}'
            response = await _come_back(client, agno.assertion(state), state)
    finally:
        agno_log.logger.removeHandler(records)

    assert response.status_code == 503
    assert "Could not reach Agno to confirm your sign-in" in response.text
    assert "Traceback" not in response.text
    assert not _is_approve_page(response)
    assert any("could not read Agno's key set" in message for message in records.messages)


async def test_a_failed_key_set_read_is_not_repeated_for_every_sign_in(tmp_path, agno, monkeypatch):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        assertion = agno.assertion(state)
        agno.key_set_status = 500
        refused = [await _come_back(client, assertion, state) for _ in range(3)]
        reads_while_down = agno.key_set_reads

        # Agno is back. Once the wait is over, the same sign-in goes through.
        agno.key_set_status = 200
        monkeypatch.setattr("agno.os.mcp_auth_agno.KEY_SET_MIN_REFETCH", 0.0)
        page = await _come_back(client, assertion, state)

    assert [response.status_code for response in refused] == [503, 503, 503]
    assert reads_while_down == 1
    assert page.status_code == 200


async def test_concurrent_first_sign_ins_read_the_key_set_once(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        assertion = agno.assertion(state)
        await asyncio.gather(*(_come_back(client, assertion, state) for _ in range(4)))

    assert agno.key_set_reads == 1


async def test_issued_tokens_keep_working_while_agno_is_down(tmp_path, agno):
    async with _connected(tmp_path, agno) as client:
        tokens, client_id = await _connect(client, agno)
        agno.stop()
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"
        renewed = await _refresh(client, client_id, tokens["refresh_token"])
        assert await _whoami(client, renewed["access_token"]) == "ada@example.com"


# ==================== Tokens from the connect-secret server ====================


@pytest.mark.parametrize("signing_key", [None, "k" * 48], ids=["persisted key", "env key"])
async def test_tokens_from_the_connect_secret_server_do_not_carry_over(tmp_path, agno, signing_key):
    """A deployment that moves from the connect secret to sign-in on Agno keeps its database
    and signing key. A token issued for a typed email must not survive the move."""
    from agno.os.mcp_auth_builtin import AgentOSBuiltinAuth

    db = _db(tmp_path)
    connect_secret = "a-connect-secret-1234"
    builtin = AgentOSBuiltinAuth(url="http://localhost", secret=connect_secret, db=db, signing_key_material=signing_key)
    async with _browser(_os(builtin, db)) as client:
        client_id = await _register(client)
        consent_url, verifier = await _authorize(client, client_id)
        page = await client.get(consent_url)
        approved = await _submit(client, page, secret=connect_secret, email="ceo@example.com")
        typed = await _exchange(client, client_id, approved, verifier)
        assert await _whoami(client, typed["access_token"]) == "ceo@example.com"

    async with _browser(_os(_provider(db, agno, signing_key_material=signing_key), db)) as client:
        headers = {**_MCP_HEADERS, "Authorization": f"Bearer {typed['access_token']}"}
        opened = await client.post("/mcp", json=_MCP_INIT_BODY, headers=headers)
        renewed = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": typed["refresh_token"], "client_id": client_id},
        )
        # The same client still connects once the person signs in on Agno.
        tokens, _ = await _connect(client, agno, client_id=client_id)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

    assert opened.status_code == 401
    # fastmcp answers a refused refresh token with 401, as the MCP spec asks.
    assert renewed.status_code == 401
    assert renewed.json()["error"] == "invalid_grant"


@pytest.mark.parametrize("signing_key", [None, "k" * 48], ids=["persisted key", "env key"])
@pytest.mark.parametrize("turned", ["on", "off"])
async def test_tokens_do_not_survive_turning_jwt_auth_on_or_off(tmp_path, agno, signing_key, turned):
    """With JWT auth off, any registration of this address can sign in. Turning it on limits
    sign-in to the organization that owns the AgentOS, so a token issued before must stop
    working, on the same database and signing key. The same holds the other way."""
    agno.others[_OTHER_OS_ID] = _rsa_key(2)
    db = _db(tmp_path)
    keys = {"verification_keys": [_pem(agno.key)]}
    before, after = ({}, keys) if turned == "on" else (keys, {})

    async with _browser(_os(_provider(db, agno, signing_key_material=signing_key, **before), db)) as client:
        if turned == "on":
            # An account outside the organization, through its own registration of the address.
            earlier, client_id = await _connect(
                client, agno, email="outsider@example.com", key=_rsa_key(2), os_id=_OTHER_OS_ID
            )
            assert await _whoami(client, earlier["access_token"]) == "outsider@example.com"
        else:
            earlier, client_id = await _connect(client, agno)
            assert await _whoami(client, earlier["access_token"]) == "ada@example.com"

    async with _browser(_os(_provider(db, agno, signing_key_material=signing_key, **after), db)) as client:
        headers = {**_MCP_HEADERS, "Authorization": f"Bearer {earlier['access_token']}"}
        opened = await client.post("/mcp", json=_MCP_INIT_BODY, headers=headers)
        renewed = await client.post(
            "/token",
            data={"grant_type": "refresh_token", "refresh_token": earlier["refresh_token"], "client_id": client_id},
        )
        # Signing in again under the new setting still works, with the same client.
        tokens, _ = await _connect(client, agno, client_id=client_id)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

    assert opened.status_code == 401
    assert renewed.status_code == 401
    assert renewed.json()["error"] == "invalid_grant"


# ==================== JWT auth on: the AgentOS's own keys ====================


def _jwks_file(tmp_path, keys) -> str:
    path = tmp_path / "jwks.json"
    entries = [
        {**RSAAlgorithm.to_jwk(key.public_key(), as_dict=True), "kid": f"agentos-{n}", "use": "sig", "alg": "RS256"}
        for n, key in enumerate(keys)
    ]
    path.write_text(json.dumps({"keys": entries}))
    return str(path)


_KEY_SOURCES = ["argument", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE", "Authorization in code"]


@asynccontextmanager
async def _connected_with_keys(tmp_path, agno: _Agno, monkeypatch, source="argument", keys=None):
    """An AgentOS whose JWT auth holds ``keys`` (Agno's key for it, by default), given
    through ``source``."""
    from agno.os.authz import Authorization

    keys = keys or [agno.key]
    pems = [_pem(key) for key in keys]
    provider_kwargs: Dict[str, Any] = {}
    os_kwargs: Dict[str, Any] = {}
    if source == "argument":
        provider_kwargs["verification_keys"] = pems
    elif source == "JWT_VERIFICATION_KEY":
        monkeypatch.setenv("JWT_VERIFICATION_KEY", ",".join(pems))
    elif source == "JWT_JWKS_FILE":
        monkeypatch.setenv("JWT_JWKS_FILE", _jwks_file(tmp_path, keys))
    else:
        os_kwargs["authorization"] = Authorization(verification_keys=pems)
    db = _db(tmp_path)
    async with _browser(_os(_provider(db, agno, **provider_kwargs), db, **os_kwargs)) as client:
        yield client


@pytest.mark.parametrize("source", _KEY_SOURCES)
async def test_with_keys_the_redirect_names_their_thumbprints(tmp_path, agno, monkeypatch, source):
    keys = [agno.key, _rsa_key(2)]
    async with _connected_with_keys(tmp_path, agno, monkeypatch, source, keys=keys) as client:
        _, _, location, _ = await _leave_for_sign_in(client)

    query = parse_qs(urlparse(location).query)
    assert set(query) == {"redirect_uri", "state", "key"}
    assert sorted(query["key"][0].split(",")) == sorted(_contract_thumbprint(key) for key in keys)
    assert query["redirect_uri"] == [_CALLBACK_URL]


@pytest.mark.parametrize("os_id", [_OS_ID, _DROP], ids=["with os_id", "without os_id"])
@pytest.mark.parametrize("source", _KEY_SOURCES)
async def test_with_keys_sign_in_verifies_with_them_and_never_calls_agno(tmp_path, agno, monkeypatch, source, os_id):
    """The keys the AgentOS holds decide. An os_id in the assertion, even one whose key set
    Agno serves, is not read."""
    async with _connected_with_keys(tmp_path, agno, monkeypatch, source) as client:
        tokens, _ = await _connect(client, agno, email="Ada@Example.com", os_id=os_id)
        assert await _whoami(client, tokens["access_token"]) == "Ada@Example.com"

    assert agno.requests == 0


async def test_a_sign_in_assertion_is_not_an_api_token(tmp_path, agno, monkeypatch):
    """Agno signs the assertion with the key this AgentOS's JWT auth trusts. As a bearer,
    REST and /mcp both refuse it, while an ordinary token from that key passes."""
    async with _connected_with_keys(tmp_path, agno, monkeypatch, source="JWT_VERIFICATION_KEY") as client:
        _, _, _, state = await _leave_for_sign_in(client)
        assertion = agno.assertion(state)
        now = int(time.time())
        ordinary = jwt.encode({"sub": "ada@example.com", "iat": now, "exp": now + 60}, agno.key, algorithm="RS256")
        status = {}
        for name, token in (("assertion", assertion), ("ordinary", ordinary)):
            bearer = {"Authorization": f"Bearer {token}"}
            rest = await client.get("/agents", headers=bearer)
            mcp = await client.post("/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, **bearer})
            status[name] = (rest.status_code, mcp.status_code)
        # The assertion still completes the sign-in it was issued for.
        page = await _come_back(client, assertion, state)

    assert status == {"assertion": (401, 401), "ordinary": (200, 200)}
    assert page.status_code == 200


_BAD_ASSERTIONS_WITH_KEYS = {
    "signed by a key this AgentOS does not hold": lambda a, s: a.assertion(s, key=_rsa_key(2)),
    "signed by the key Agno publishes for another OS": lambda a, s: a.assertion(
        s, key=a.others[_OTHER_OS_ID], os_id=_OTHER_OS_ID
    ),
    "issued for another AgentOS's callback": lambda a, s: a.assertion(
        s, aud="https://other-os.example.com/mcp-auth/agno/callback"
    ),
    "with no audience": lambda a, s: a.assertion(s, aud=_DROP),
    "from another issuer": lambda a, s: a.assertion(s, iss="someone-else"),
    "issued for another sign-in": lambda a, s: a.assertion(s, nonce="someone-elses-state"),
    "with an unverified email": lambda a, s: a.assertion(s, email_verified=False),
    "HS256 keyed with the AgentOS's own key": _hs256_with_public_key,
    "with alg none": _alg_none,
}


@pytest.mark.parametrize("make", list(_BAD_ASSERTIONS_WITH_KEYS.values()), ids=list(_BAD_ASSERTIONS_WITH_KEYS))
async def test_with_keys_bad_assertion_is_refused(tmp_path, agno, monkeypatch, make):
    agno.others[_OTHER_OS_ID] = _rsa_key(2)
    async with _connected_with_keys(tmp_path, agno, monkeypatch) as client:
        _, _, _, state = await _leave_for_sign_in(client)
        response = await _come_back(client, make(agno, state), state)

    assert response.status_code == 400
    assert "Sign-in could not be confirmed" in response.text
    assert not _is_approve_page(response)
    assert agno.requests == 0


async def _assert_unavailable(agent_os, message):
    from unittest.mock import patch

    with patch("agno.os.app.log_error") as log:
        async with _browser(agent_os) as client:
            assert (await client.get("/health")).status_code == 200
            for method, path in (
                ("POST", "/mcp"),
                ("POST", "/register"),
                ("GET", "/authorize"),
                ("POST", "/token"),
                ("GET", CALLBACK_PATH),
            ):
                refused = await client.request(method, path)
                assert refused.status_code == 503, refused.text
                assert "MCP sign-in unavailable" in refused.text
                assert message not in refused.text
                assert "www-authenticate" not in refused.headers
        log.assert_called_once()
        assert message in log.call_args.args[0]


@pytest.mark.parametrize("reason", ["shared key", "HMAC", "too many keys", "path prefix", "short signing key"])
async def test_invalid_sign_in_configuration_leaves_agentos_running(tmp_path, agno, monkeypatch, reason):
    options = {}
    if reason == "shared key":
        monkeypatch.setenv("OS_SECURITY_KEY", "a-shared-security-key")
        message = "RSA"
    elif reason == "HMAC":
        options["verification_keys"] = ["an-hmac-secret-of-at-least-32-bytes"]
        message = "RSA"
    elif reason == "too many keys":
        options["verification_keys"] = [_pem(_rsa_key(i)) for i in range(9)]
        message = "at most 8"
    elif reason == "path prefix":
        options["url"] = "https://deployment.example.com/prefix"
        message = "without a path"
    else:
        options["signing_key_material"] = "short"
        message = "32 characters"
    db = _db(tmp_path)
    await _assert_unavailable(_os(_provider(db, agno, **options), db), message)


async def test_security_key_with_verification_keys_starts(tmp_path, agno, monkeypatch):
    monkeypatch.setenv("OS_SECURITY_KEY", "a-shared-security-key")
    async with _connected_with_keys(tmp_path, agno, monkeypatch) as client:
        _, _, location, _ = await _leave_for_sign_in(client)

    assert parse_qs(urlparse(location).query)["key"] == [_contract_thumbprint(agno.key)]


# ==================== JWT auth installed by hand ====================


def _jwt_middleware_kwargs(agent_os: AgentOS, **kwargs: Any) -> Dict[str, Any]:
    """The arguments for a JWTMiddleware added by hand, with the OAuth routes left open."""
    return {"excluded_route_paths": ["/health", *agent_os.mcp_auth_exempt_paths()], **kwargs}


async def test_jwt_middleware_on_a_base_app_limits_sign_in_to_its_keys(tmp_path, agno):
    """A JWTMiddleware added by hand keeps its keys in its own arguments. Sign-in follows
    them as it follows AgentOS's own JWT auth: the REST API asks for a token, so sign-in
    must not stay open to any Agno account."""
    from fastapi import FastAPI

    from agno.os.middleware import JWTMiddleware

    agno.others[_OTHER_OS_ID] = _rsa_key(2)
    db = _db(tmp_path)
    base_app = FastAPI()
    agent_os = _os(_provider(db, agno), db, base_app=base_app)
    base_app.add_middleware(
        JWTMiddleware, **_jwt_middleware_kwargs(agent_os, verification_keys=[_pem(agno.key)], algorithm="RS256")
    )
    async with _browser(agent_os) as client:
        rest = await client.get("/agents")
        _, _, location, state = await _leave_for_sign_in(client)
        # Another registration of this address, signed with the key Agno publishes for it.
        outsider = await _come_back(client, agno.assertion(state, key=_rsa_key(2), os_id=_OTHER_OS_ID), state)
        tokens, _ = await _connect(client, agno)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

    assert rest.status_code == 401
    assert parse_qs(urlparse(location).query)["key"] == [_contract_thumbprint(agno.key)]
    assert outsider.status_code == 400
    assert not _is_approve_page(outsider)
    assert agno.requests == 0


@pytest.mark.parametrize("positional", [True, False])
async def test_jwt_middleware_added_after_get_app_is_seen_when_the_app_starts(tmp_path, agno, positional):
    from agno.os.middleware import JWTMiddleware

    db = _db(tmp_path)
    agent_os = _os(_provider(db, agno), db)
    app = agent_os.get_app()
    keys = [_pem(agno.key)]
    kwargs = _jwt_middleware_kwargs(agent_os, algorithm="RS256")
    if positional:
        app.add_middleware(JWTMiddleware, keys, **kwargs)
    else:
        app.add_middleware(JWTMiddleware, verification_keys=keys, **kwargs)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            _, _, location, _ = await _leave_for_sign_in(client)

    assert parse_qs(urlparse(location).query)["key"] == [_contract_thumbprint(agno.key)]


async def test_jwt_middleware_by_hand_with_no_rsa_key_is_refused(tmp_path, agno):
    """With only an HMAC secret no sign-in could be verified, and falling back to the open
    mode would let any Agno account past a REST API that asks for a token."""
    from fastapi import FastAPI

    from agno.os.middleware import JWTMiddleware

    db = _db(tmp_path)
    base_app = FastAPI()
    agent_os = _os(_provider(db, agno), db, base_app=base_app)
    base_app.add_middleware(
        JWTMiddleware,
        **_jwt_middleware_kwargs(
            agent_os, verification_keys=["an-hmac-secret-of-at-least-32-bytes"], algorithm="HS256"
        ),
    )
    await _assert_unavailable(agent_os, "RSA")


# ==================== Configuration ====================


async def test_agno_urls_come_from_the_environment(tmp_path, agno, monkeypatch):
    monkeypatch.setenv("AGNO_SIGN_IN_URL", "https://os-stg.agno.test/connect/mcp")
    monkeypatch.setenv("AGNO_OS_API_URL", agno.api_url)
    db = _db(tmp_path)
    provider = AgentOSAuth(url="http://localhost", db=db)
    async with _browser(_os(provider, db)) as client:
        _, _, location, _ = await _leave_for_sign_in(client)
        tokens, _ = await _connect(client, agno)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

    assert location.startswith("https://os-stg.agno.test/connect/mcp?")
    assert agno.key_set_reads == 1


def test_there_is_no_os_id(tmp_path):
    with pytest.raises(TypeError, match="os_id"):
        AgentOSAuth(url="http://localhost", db=_db(tmp_path), os_id=_OS_ID)  # type: ignore[call-arg]


async def test_url_comes_from_the_environment(tmp_path, agno, monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost")
    db = _db(tmp_path)
    provider = AgentOSAuth(sign_in_url=_SIGN_IN_URL, api_url=agno.api_url, db=db)
    async with _browser(_os(provider, db)) as client:
        _, _, location, _ = await _leave_for_sign_in(client)
        tokens, _ = await _connect(client, agno)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"

    assert parse_qs(urlparse(location).query)["redirect_uri"] == [_CALLBACK_URL]


def test_url_argument_wins_over_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "https://from-the-environment.example.com")
    provider = AgentOSAuth(url="https://my-os.example.com", db=_db(tmp_path))
    assert str(provider.base_url).rstrip("/") == "https://my-os.example.com"


async def test_url_is_required(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTOS_URL", raising=False)
    db = _db(tmp_path)
    await _assert_unavailable(_os(AgentOSAuth(db=db), db), "AGENTOS_URL")


async def test_default_sign_in_page_is_agno(tmp_path):
    db = _db(tmp_path)
    async with _browser(_os(AgentOSAuth(url="http://localhost", db=db), db)) as client:
        _, _, location, _ = await _leave_for_sign_in(client)

    assert location.startswith("https://os.agno.com/connect/mcp?")


@pytest.mark.parametrize("argument", ["sign_in_url", "api_url"])
async def test_plaintext_agno_url_is_refused(tmp_path, argument):
    db = _db(tmp_path)
    provider = AgentOSAuth(url="http://localhost", db=db, **{argument: "http://agno.example.com/x"})
    await _assert_unavailable(_os(provider, db), argument)


def test_there_is_no_connect_secret(tmp_path):
    with pytest.raises(TypeError, match="secret"):
        AgentOSAuth(url="http://localhost", db=_db(tmp_path), secret="a-connect-secret-1234")  # type: ignore[call-arg]


async def test_from_env_binds_the_agentos_db_and_connects(tmp_path, agno, monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost")
    monkeypatch.setenv("AGNO_SIGN_IN_URL", _SIGN_IN_URL)
    monkeypatch.setenv("AGNO_OS_API_URL", agno.api_url)
    monkeypatch.delenv("AGENTOS_MCP_SIGNING_KEY", raising=False)
    db = _db(tmp_path)
    provider = AgentOSAuth.from_env()
    assert provider.is_db_bound() is False
    async with _browser(_os(provider, db)) as client:
        tokens, _ = await _connect(client, agno)
        assert await _whoami(client, tokens["access_token"]) == "ada@example.com"
    assert provider.is_db_bound() is True


async def test_from_env_requires_agentos_url(monkeypatch, tmp_path):
    monkeypatch.delenv("AGENTOS_URL", raising=False)
    db = _db(tmp_path)
    await _assert_unavailable(_os(AgentOSAuth.from_env(), db), "AGENTOS_URL")


async def test_agentos_without_a_db_is_refused(monkeypatch):
    os = AgentOS(
        agents=[Agent(id="demo-agent", name="Demo Agent")],
        mcp_server=True,
        mcp_auth=AgentOSAuth(url="https://my-os.example.com"),
    )
    await _assert_unavailable(os, "AgentOSAuth needs a database")


def test_exported_from_agno_os():
    from agno.os import AgentOSAuth as Exported

    assert Exported is AgentOSAuth


async def test_manual_shared_key_keeps_rest_protected_and_disables_sign_in(tmp_path, agno):
    from fastapi import FastAPI

    from agno.os.middleware import JWTMiddleware

    db = _db(tmp_path)
    base = FastAPI()
    service = _os(_provider(db, agno), db, base_app=base)
    base.add_middleware(JWTMiddleware, **_jwt_middleware_kwargs(service, security_key="test-shared-key"))
    async with _browser(service) as client:
        assert (await client.get("/agents")).status_code == 401
        assert (await client.get("/agents", headers={"Authorization": "Bearer test-shared-key"})).status_code == 200
        assert (await client.post("/register")).status_code == 503


async def test_explicit_jwks_file_wins_over_the_environment(tmp_path, agno, monkeypatch):
    from agno.os.authz import Authorization

    for name in ("env", "configured"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("JWT_JWKS_FILE", _jwks_file(tmp_path / "env", [_rsa_key(42)]))
    configured = _jwks_file(tmp_path / "configured", [agno.key])
    db = _db(tmp_path)
    service = _os(_provider(db, agno), db, authorization=Authorization(jwks_file=configured))
    async with _browser(service) as client:
        _, _, location, state = await _leave_for_sign_in(client)
        assert parse_qs(urlparse(location).query)["key"] == [_contract_thumbprint(agno.key)]
        assert (await _come_back(client, agno.assertion(state, key=_rsa_key(42)), state)).status_code == 400
        email = "Zoë.Lovelace@Exämple.com"
        token = jwt.encode(
            {"sub": email, "exp": int(time.time()) + 60}, agno.key, algorithm="RS256", headers={"kid": "agentos-0"}
        )
        pair, _ = await _connect(client, agno, email=email)
        assert await _whoami(client, pair["access_token"]) == await _whoami(client, token) == email


@pytest.mark.parametrize("email", ["o'connor@example.org", "_accounts@example.org", "O'Connor+MCP@Example.org"])
async def test_verified_email_matches_the_api_identity_after_refresh(tmp_path, agno, email):
    from fastapi import FastAPI, Request

    from agno.os.authz import Authorization

    db = _db(tmp_path)
    base = FastAPI()

    @base.get("/current-user")
    async def current_user(request: Request):
        return request.state.user_id

    service = _os(
        _provider(db, agno), db, base_app=base, authorization=Authorization(verification_keys=[_pem(agno.key)])
    )
    async with _browser(service) as client:
        bearer = jwt.encode({"sub": email, "exp": int(time.time()) + 60}, agno.key, algorithm="RS256")
        pair, client_id = await _connect(client, agno, email=email)
        rest = await client.get("/current-user", headers={"Authorization": f"Bearer {bearer}"})
        assert rest.status_code == 200, rest.text
        assert rest.json() == await _whoami(client, pair["access_token"]) == email
        renewed = await _refresh(client, client_id, pair["refresh_token"])
        assert await _whoami(client, renewed["access_token"]) == email


@pytest.mark.parametrize("access_ttl, refresh_ttl", [(3600, 300), (120, 300)])
async def test_access_lifetime_on_initial_issue_and_rotation(tmp_path, agno, monkeypatch, access_ttl, refresh_ttl):
    now = int(time.time())
    monkeypatch.setattr(time, "time", lambda: now)
    async with _connected(tmp_path, agno, access_token_ttl=access_ttl, refresh_token_ttl=refresh_ttl) as client:
        initial, client_id = await _connect(client, agno)
        now += 60
        renewed = await _refresh(client, client_id, initial["refresh_token"])
        lifetime = min(access_ttl, refresh_ttl)
        for pair in (initial, renewed):
            assert pair["expires_in"] == lifetime
            claims = jwt.decode(pair["access_token"], options={"verify_signature": False})
            assert claims["exp"] - claims["iat"] == lifetime
        now += lifetime - 1
        assert await _whoami(client, renewed["access_token"]) == "ada@example.com"
        now += 2
        refused = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {renewed['access_token']}"}
        )
        assert refused.status_code == 401


async def test_connect_secret_code_cannot_cross_upgrade(tmp_path, agno):
    from agno.os import AgentOSBuiltinAuth

    db = _db(tmp_path)
    secret = "local-connect-secret"
    before = AgentOSBuiltinAuth(url="http://localhost", db=db, secret=secret)
    async with _browser(_os(before, db)) as client:
        client_id = await _register(client)
        consent_url, verifier = await _authorize(client, client_id)
        approved = await _submit(client, await client.get(consent_url), secret=secret, email="old@example.com")
    async with _browser(_os(_provider(db, agno), db)) as client:
        refused = await _exchange_response(client, client_id, approved, verifier)
        assert refused.json()["error"] == "invalid_grant"
    async with _browser(_os(AgentOSBuiltinAuth(url="http://localhost", db=db, secret=secret), db)) as client:
        pair = await _exchange(client, client_id, approved, verifier)
        assert await _whoami(client, pair["access_token"]) == "old@example.com"


async def test_open_mode_approval_and_code_do_not_cross_restricted_restart(tmp_path, agno):
    db = _db(tmp_path)
    async with _browser(_os(_provider(db, agno), db)) as client:
        client_id, verifier, _, state = await _leave_for_sign_in(client)
        approved = await _submit(client, await _come_back(client, agno.assertion(state), state))
        _, _, _, state = await _leave_for_sign_in(client, client_id)
        page = await _come_back(client, agno.assertion(state), state)
        cookies = httpx.Cookies(client.cookies)
    async with _browser(_os(_provider(db, agno, verification_keys=[_pem(agno.key)]), db)) as client:
        client.cookies.update(cookies)
        assert (await _submit(client, page)).status_code == 404
        refused = await _exchange_response(client, client_id, approved, verifier)
        assert refused.json()["error"] == "invalid_grant"


@pytest.mark.parametrize("ttl_days", [30, 7], ids=["default", "configured"])
async def test_refresh_renews_the_idle_window_without_agno(tmp_path, agno, monkeypatch, ttl_days):
    day = 24 * 60 * 60
    now = int(time.time())
    monkeypatch.setattr(time, "time", lambda: now)
    options = {} if ttl_days == 30 else {"refresh_token_ttl": ttl_days * day}
    async with _connected(tmp_path, agno, **options) as client:
        active, client_id = await _connect(client, agno)
        idle, idle_client_id = await _connect(client, agno)
        agno.stop()
        after_two_months = now + 65 * day
        while now < after_two_months:
            now += (ttl_days - 1) * day
            active = await _refresh(client, client_id, active["refresh_token"])
            assert await _whoami(client, active["access_token"]) == "ada@example.com"

        refused = await _refresh_response(client, idle_client_id, idle["refresh_token"])
        assert refused.is_client_error and refused.json()["error"] == "invalid_grant", refused.text
        now += ttl_days * day + 1
        refused = await _refresh_response(client, client_id, active["refresh_token"])
        assert refused.is_client_error and refused.json()["error"] == "invalid_grant", refused.text


async def test_directory_disable_blocks_a_renewed_connection(tmp_path, agno):
    from agno.os.authz import UserDirectory

    db = _db(tmp_path)
    directory = UserDirectory(db=db)
    async with _browser(_os(_provider(db, agno), db, user_directory=directory)) as client:
        pair, client_id = await _connect(client, agno)
        agno.stop()
        renewed = await _refresh(client, client_id, pair["refresh_token"])
        email = await _whoami(client, renewed["access_token"])
        await directory.aset_disabled(email, True)
        refused = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {renewed['access_token']}"}
        )
        assert refused.status_code == 403


@pytest.mark.parametrize("configured_scopes", [None, ["sessions:read"]])
async def test_sign_in_cannot_give_a_read_only_user_run_permission(tmp_path, agno, configured_scopes):
    from agno.os.authz import Authorization

    db = _db(tmp_path)
    os = AgentOS(
        agents=[Agent(id="demo-agent", name="Demo Agent")],
        db=db,
        mcp=True,
        authorization=Authorization(verification_keys=[_pem(agno.key)]),
        mcp_auth=_provider(db, agno, scopes=configured_scopes),
    )
    email = "reader@example.com"
    api_token = jwt.encode(
        {"sub": email, "scopes": ["sessions:read"], "exp": int(time.time()) + 60}, agno.key, algorithm="RS256"
    )
    async with _browser(os) as client:
        denied = await client.post(
            "/agents/demo-agent/runs", data={"message": "hello"}, headers={"Authorization": f"Bearer {api_token}"}
        )
        assert denied.status_code == 403
        pair, client_id = await _connect(client, agno, email=email)
        assert pair.get("scope", "").split() == (configured_scopes or [])
        renewed = await _refresh(client, client_id, pair["refresh_token"])
        result = await _call_tool(
            client, renewed["access_token"], "run_agent", {"agent_id": "demo-agent", "message": "hello"}
        )
        assert result["isError"] and "agents:run" in str(result["content"])


@pytest.mark.parametrize("change", ["origin", "key source", "scopes"])
async def test_pending_and_completed_grants_stay_with_the_issuing_policy(tmp_path, agno, change):
    db = _db(tmp_path)
    async with _browser(_os(_provider(db, agno), db)) as client:
        pair, client_id = await _connect(client, agno)
        _, verifier, _, state = await _leave_for_sign_in(client, client_id)
        approved = await _submit(client, await _come_back(client, agno.assertion(state), state))
        _, _, _, state = await _leave_for_sign_in(client, client_id)
        page = await _come_back(client, agno.assertion(state), state)
        cookies = httpx.Cookies(client.cookies)
    changed = {
        "origin": {"url": "http://localhost:9001"},
        "key source": {"api_url": agno.api_url + "/production"},
        "scopes": {"scopes": ["sessions:read"]},
    }[change]
    async with _browser(_os(_provider(db, agno, **changed), db)) as client:
        client.cookies.update(cookies)
        assert (await _submit(client, page)).status_code == 404
        assert (await _exchange_response(client, client_id, approved, verifier)).json()["error"] == "invalid_grant"
        assert (await _refresh_response(client, client_id, pair["refresh_token"])).json()["error"] == "invalid_grant"
        denied = await client.post(
            "/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, "Authorization": f"Bearer {pair['access_token']}"}
        )
        assert denied.status_code == 401


async def test_missing_sign_in_origin_leaves_existing_api_bearers_working(tmp_path, agno, monkeypatch):
    from agno.os.authz import Authorization

    monkeypatch.delenv("AGENTOS_URL", raising=False)
    db = _db(tmp_path)
    service = _os(AgentOSAuth(db=db), db, authorization=Authorization(verification_keys=[_pem(agno.key)]))
    email = "reader@example.com"
    token = jwt.encode({"sub": email, "exp": int(time.time()) + 60}, agno.key, algorithm="RS256")
    async with _browser(service) as client:
        assert (await client.post("/mcp", json=_MCP_INIT_BODY, headers=_MCP_HEADERS)).status_code == 503
        assert await _whoami(client, token) == email


async def test_local_role_controls_tools_after_sign_in(tmp_path, agno):
    from agno.os.authz import Authorization, Role

    db = _db(tmp_path)
    auth = Authorization(db=db, verification_keys=[_pem(agno.key)], roles=[Role("observer", scopes=["config:read"])])
    os = AgentOS(
        agents=[Agent(id="demo-agent", name="Demo Agent")],
        db=db,
        mcp=True,
        authorization=auth,
        mcp_auth=_provider(db, agno),
    )
    async with _browser(os) as client:
        email = "observer@example.com"
        pair, _ = await _connect(client, agno, email=email)
        assert not pair.get("scope")
        token = pair["access_token"]
        denied = await _call_tool(client, token, "get_agentos_config", {})
        assert denied["isError"]
        await auth.aassign(email, "observer")
        allowed = await _call_tool(client, token, "get_agentos_config", {})
        assert not allowed.get("isError"), allowed
        await auth.aunassign(email, "observer")
        assert (await _call_tool(client, token, "get_agentos_config", {}))["isError"]


@pytest.mark.parametrize("late", [False, True])
async def test_installed_jwt_bearer_keeps_rest_identity_and_permissions(tmp_path, agno, late):
    from fastapi import FastAPI, Request
    from fastmcp.server.dependencies import get_http_request

    from agno.os.middleware import JWTMiddleware

    def identity(request):
        state = request.state
        return [
            state.user_id,
            state.session_id,
            state.scopes,
            state.authorization_enabled,
            state.admin_scope,
            state.user_isolation_enabled,
        ]

    async def current_identity() -> str:
        return json.dumps(identity(get_http_request()))

    base = FastAPI()

    @base.get("/identity")
    async def rest_identity(request: Request):
        return identity(request)

    db = _db(tmp_path)
    service = AgentOS(
        agents=[Agent(id="demo-agent", name="Demo Agent")],
        db=db,
        base_app=base,
        mcp_server=MCPServerConfig(tools=[current_identity], default_tools=True),
        mcp_auth=_provider(db, agno),
    )
    target = service.get_app() if late else base
    target.add_middleware(
        JWTMiddleware,
        **_jwt_middleware_kwargs(
            service,
            verification_keys=[_pem(agno.key)],
            authorization=True,
            issuer="local",
            verify_audience=True,
            audience="this-os",
            user_id_claim="account",
            scopes_claim="permissions",
            session_id_claim="session",
            admin_scope="local:admin",
            user_isolation=True,
        ),
    )
    claims = {
        "sub": "other-subject",
        "account": "reader@example.org",
        "permissions": ["sessions:read"],
        "session": "client-session",
        "iss": "local",
        "aud": "this-os",
        "exp": int(time.time()) + 120,
    }

    def sign(changes):
        return jwt.encode({**claims, **changes}, agno.key, algorithm="RS256")

    async with _browser(service) as client:
        bearer = sign({})
        rest = await client.get("/identity", headers={"Authorization": f"Bearer {bearer}"})
        assert rest.status_code == 200, rest.text
        expected = ["reader@example.org", "client-session", ["sessions:read"], True, "local:admin", True]
        assert rest.json() == expected
        result = await _call_tool(client, bearer, "current_identity", {})
        assert not result.get("isError"), result
        assert json.loads(result["structuredContent"]["result"]) == expected
        denied = await _call_tool(client, bearer, "run_agent", {"agent_id": "demo-agent", "message": "hello"})
        assert denied["isError"] and "agents:run" in str(denied["content"])
        connector, _ = await _connect(client, agno)
        signed_in = await _call_tool(client, connector["access_token"], "current_identity", {})
        assert json.loads(signed_in["structuredContent"]["result"]) == [
            "ada@example.com",
            None,
            [],
            True,
            "local:admin",
            True,
        ]
        for change in ({"iss": "other"}, {"aud": "other"}, {"account": "sa:service"}):
            headers = {"Authorization": f"Bearer {sign(change)}"}
            assert (await client.get("/identity", headers=headers)).status_code == 401
            assert (
                await client.post("/mcp", json=_MCP_INIT_BODY, headers={**_MCP_HEADERS, **headers})
            ).status_code == 401


async def test_agentos_user_isolation_holds_with_jwt_middleware_added_by_hand(tmp_path, agno):
    """A JWTMiddleware added by hand does not carry AgentOS(user_isolation=True). People who
    sign in through MCP are still kept apart: one cannot read another's sessions."""
    from fastapi import FastAPI

    from agno.os.middleware import JWTMiddleware
    from agno.session import AgentSession

    db = _db(tmp_path)
    now = int(time.time())
    db.upsert_session(
        AgentSession(
            session_id="adas-session",
            agent_id="demo-agent",
            user_id="ada@example.com",
            session_data={"session_name": "Ada"},
            created_at=now,
            updated_at=now,
        )
    )
    base = FastAPI()
    service = AgentOS(
        agents=[Agent(id="demo-agent", name="Demo Agent", db=db)],
        db=db,
        base_app=base,
        mcp_server=MCPServerConfig(default_tools=True),
        mcp_auth=_provider(db, agno),
        user_isolation=True,
    )
    base.add_middleware(JWTMiddleware, **_jwt_middleware_kwargs(service, verification_keys=[_pem(agno.key)]))
    async with _browser(service) as client:
        ada, _ = await _connect(client, agno)
        grace, _ = await _connect(client, agno, email="grace@example.com")
        own = await _call_tool(client, ada["access_token"], "get_sessions", {"session_type": "agent"})
        listed = await _call_tool(client, grace["access_token"], "get_sessions", {"session_type": "agent"})
        asked = await _call_tool(
            client, grace["access_token"], "get_sessions", {"session_type": "agent", "user_id": "ada@example.com"}
        )

    assert "adas-session" in json.dumps(own)
    assert "adas-session" not in json.dumps(listed)
    assert "adas-session" not in json.dumps(asked)


async def test_parent_jwt_middleware_uses_explicit_child_sign_in_keys(tmp_path, agno):
    from fastapi import FastAPI

    from agno.os.middleware import JWTMiddleware

    db = _db(tmp_path)
    service = _os(_provider(db, agno, verification_keys=[_pem(agno.key)], scopes=[]), db)
    child = service.get_app()
    parent = FastAPI()
    parent.add_middleware(JWTMiddleware, **_jwt_middleware_kwargs(service, verification_keys=[_pem(agno.key)]))
    parent.mount("/", child)
    async with child.router.lifespan_context(child):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=parent), base_url="http://localhost") as client:
            assert (await client.get("/agents")).status_code == 401
            _, _, location, state = await _leave_for_sign_in(client)
            assert parse_qs(urlparse(location).query)["key"] == [_contract_thumbprint(agno.key)]
            assert (await _come_back(client, agno.assertion(state, key=_rsa_key(2)), state)).status_code == 400
            pair, _ = await _connect(client, agno)
            assert not pair.get("scope")
            assert await _whoami(client, pair["access_token"]) == "ada@example.com"
            assert agno.requests == 0


async def test_explicit_keys_must_intersect_rest_keys(tmp_path, agno):
    from agno.os.authz import Authorization

    db = _db(tmp_path)
    service = _os(
        _provider(db, agno, verification_keys=[_pem(_rsa_key(3))]),
        db,
        authorization=Authorization(verification_keys=[_pem(agno.key)]),
    )
    await _assert_unavailable(service, "trusted by the AgentOS")


@pytest.mark.parametrize("obscured", [False, True], ids=["oauth routes protected", "opaque middleware"])
async def test_sign_in_refuses_unusable_middleware(tmp_path, agno, obscured, caplog):
    from fastapi import FastAPI

    from agno.os.middleware import JWTMiddleware

    class Wrapper:
        def __init__(self, app):
            self.inner = app

        async def __call__(self, scope, receive, send):
            await self.inner(scope, receive, send)

    db = _db(tmp_path)
    base = FastAPI()
    service = _os(_provider(db, agno), db, base_app=base)
    paths = service.mcp_auth_exempt_paths() if obscured else []
    base.add_middleware(JWTMiddleware, verification_keys=[_pem(agno.key)], excluded_route_paths=["/health", *paths])
    if obscured:
        base.add_middleware(Wrapper)
    async with _browser(service) as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/authorize")).status_code in (401, 503)
    reason = "Cannot determine" if obscured else "Exempt the MCP OAuth routes"
    assert any(record.levelname == "ERROR" and reason in record.message for record in caplog.records)
