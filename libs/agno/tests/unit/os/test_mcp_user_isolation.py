"""User isolation on the MCP endpoint when ``AgentOS(mcp_auth=...)`` owns its authentication.

Every caller here goes through the real app: the provider verifies the token, the identity
bridge copies it onto the request, and the built-in tools decide whose data to return. The
callers are a client connected through OAuth, a person with an ordinary JWT, and an admin.
Each test runs against a sync and an async database.
"""

import pytest

pytest.importorskip("fastmcp")

import base64  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import secrets  # noqa: E402
import time  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402
from typing import Any, Dict, Optional, Tuple  # noqa: E402
from urllib.parse import parse_qs, urlparse  # noqa: E402

import httpx  # noqa: E402
from fastmcp.server.auth.auth import ClientRegistrationOptions  # noqa: E402
from fastmcp.server.auth.providers.in_memory import InMemoryOAuthProvider  # noqa: E402

from agno.agent import Agent  # noqa: E402
from agno.db.base import AsyncBaseDb  # noqa: E402
from agno.os import AgentOS, MCPServerConfig  # noqa: E402
from agno.os.authz import Authorization  # noqa: E402
from agno.os.config import AuthorizationConfig  # noqa: E402
from agno.os.mcp import _identity_bridge_kwargs  # noqa: E402
from agno.run import RunStatus  # noqa: E402
from agno.run.agent import RunOutput  # noqa: E402
from agno.run.cancel import acleanup_run, ais_cancelled  # noqa: E402
from agno.session.agent import AgentSession  # noqa: E402

_JWT_SECRET = "test-jwt-secret-of-at-least-32-bytes"
_AGENT_ID = "demo-agent"
_REDIRECT_URI = "http://localhost:9999/callback"
_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2025-03-26",
}
# What a connected client is granted: run and read, no admin.
_CLIENT_SCOPES = "agents:run sessions:read config:read"

ALICE = "alice"
ALICE_SESSION = "alice-session"
ALICE_RUN = "alice-run"
ALICE_SECRET = "alice-only-content"


@pytest.fixture(params=["sync", "async"])
def db(request, tmp_path):
    from agno.db.sqlite import AsyncSqliteDb, SqliteDb

    db_file = str(tmp_path / "mcp_user_isolation.db")
    return SqliteDb(db_file=db_file) if request.param == "sync" else AsyncSqliteDb(db_file=db_file)


def whoami(user_id: Optional[str] = None) -> str:
    """The user id this AgentOS has for the caller."""
    return user_id or ""


def _os(db, **kwargs) -> AgentOS:
    """An AgentOS with OAuth on /mcp and user isolation set with the top-level flag."""
    kwargs.setdefault("user_isolation", True)
    kwargs.setdefault("authorization", Authorization(verification_keys=[_JWT_SECRET], algorithm="HS256"))
    return AgentOS(
        agents=[Agent(id=_AGENT_ID, name="Demo Agent", db=db)],
        db=db,
        # Stateless, so each tool call is one request with no handshake before it.
        mcp_server=MCPServerConfig(tools=[whoami], default_tools=True, stateless=True),
        mcp_auth=InMemoryOAuthProvider(
            base_url="http://localhost", client_registration_options=ClientRegistrationOptions(enabled=True)
        ),
        telemetry=False,
        **kwargs,
    )


@asynccontextmanager
async def _http_client(os: AgentOS):
    app = os.get_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            yield client


async def _connect(client: httpx.AsyncClient, scope: str = _CLIENT_SCOPES) -> Tuple[str, str]:
    """Connect a new client through OAuth. Returns its access token and its user id."""
    registration = await client.post(
        "/register",
        json={
            "redirect_uris": [_REDIRECT_URI],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": scope,
        },
    )
    assert registration.status_code == 201, registration.text
    client_id = registration.json()["client_id"]
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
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
    code = parse_qs(urlparse(authorization.headers["location"]).query)["code"][0]
    response = await client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": _REDIRECT_URI,
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    # The server names the caller; sessions stored under that id are the caller's own.
    result = await _call(client, token, "whoami", {})
    assert not result.get("isError"), result
    me = result["content"][0]["text"]
    assert me
    return token, me


def _jwt(sub: str, scopes: list) -> str:
    import jwt as pyjwt

    return pyjwt.encode({"sub": sub, "scopes": scopes, "exp": int(time.time()) + 3600}, _JWT_SECRET, algorithm="HS256")


async def _call(client: httpx.AsyncClient, token: str, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Call one MCP tool as the bearer of ``token`` and return the tool result."""
    response = await client.post(
        "/mcp",
        headers={**_HEADERS, "Authorization": f"Bearer {token}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
    )
    assert response.status_code == 200, response.text
    if response.headers["content-type"].startswith("text/event-stream"):
        body = json.loads(next(line[6:] for line in response.text.splitlines() if line.startswith("data: ")))
    else:
        body = response.json()
    assert "result" in body, body
    return body["result"]


async def _tool(client: httpx.AsyncClient, token: str, name: str, arguments: Dict[str, Any]) -> Tuple[bool, str]:
    """Call one MCP tool. Returns (is_error, the result as text)."""
    result = await _call(client, token, name, arguments)
    return bool(result.get("isError")), json.dumps(result.get("structuredContent") or result.get("content"))


async def _owners(client: httpx.AsyncClient, token: str, user_id: Optional[str] = None) -> set:
    """The user ids on the sessions get_sessions returns to this caller."""
    arguments: Dict[str, Any] = {"session_type": "agent", "limit": 100}
    if user_id is not None:
        arguments["user_id"] = user_id
    result = await _call(client, token, "get_sessions", arguments)
    assert not result.get("isError"), result
    return {session["user_id"] for session in result["structuredContent"]["data"]}


async def _store_session(db, user_id: str, session_id: str, run_id: str, content: str, paused: bool = False) -> None:
    session = AgentSession(session_id=session_id, agent_id=_AGENT_ID, user_id=user_id, created_at=int(time.time()))
    run = RunOutput(
        run_id=run_id,
        agent_id=_AGENT_ID,
        session_id=session_id,
        user_id=user_id,
        content=content,
        status=RunStatus.paused if paused else RunStatus.completed,
    )
    if isinstance(db, AsyncBaseDb):
        await db.upsert_session(session)
        await db.upsert_run(run, session_id=session_id, user_id=user_id)
    else:
        db.upsert_session(session)
        db.upsert_run(run, session_id=session_id, user_id=user_id)


async def _store_alice(db) -> None:
    await _store_session(db, ALICE, ALICE_SESSION, ALICE_RUN, ALICE_SECRET, paused=True)


# ==================== The setting reaches the bridge ====================


def test_bridge_takes_user_isolation_from_either_spelling(tmp_path):
    from agno.db.sqlite import SqliteDb

    def bridge_flag(name: str, **kwargs) -> bool:
        return _identity_bridge_kwargs(_os(SqliteDb(db_file=str(tmp_path / f"{name}.db")), **kwargs))["user_isolation"]

    assert bridge_flag("flag", user_isolation=True) is True
    # The older spelling, on the config object.
    legacy = AuthorizationConfig(verification_keys=[_JWT_SECRET], algorithm="HS256", user_isolation=True)
    assert bridge_flag("config", user_isolation=False, authorization=True, authorization_config=legacy) is True
    assert bridge_flag("off", user_isolation=False) is False


# ==================== A connected client, no admin scope ====================


async def test_connected_client_lists_only_its_own_sessions(db):
    await _store_alice(db)
    async with _http_client(_os(db)) as client:
        token, me = await _connect(client)
        await _store_session(db, me, "my-session", "my-run", "my content")

        assert await _owners(client, token) == {me}
        # Naming another user does not widen the list.
        assert await _owners(client, token, user_id=ALICE) == {me}


async def test_connected_client_cannot_read_another_users_runs(db):
    await _store_alice(db)
    async with _http_client(_os(db)) as client:
        token, _ = await _connect(client)

        for arguments in (
            {"session_id": ALICE_SESSION},
            {"session_id": ALICE_SESSION, "user_id": ALICE},
            {"session_id": ALICE_SESSION, "run_id": ALICE_RUN},
        ):
            is_error, text = await _tool(client, token, "get_session_runs", arguments)
            assert is_error, text
            assert "not found" in text
            assert ALICE_SECRET not in text


async def test_connected_client_cannot_cancel_another_users_run(db):
    await _store_alice(db)
    try:
        async with _http_client(_os(db)) as client:
            token, _ = await _connect(client)

            is_error, text = await _tool(
                client, token, "cancel_run", {"run_id": ALICE_RUN, "session_id": ALICE_SESSION, "agent_id": _AGENT_ID}
            )
            assert is_error, text
            assert "Run not found" in text
            # Without the session there is nothing to prove ownership with.
            is_error, text = await _tool(client, token, "cancel_run", {"run_id": ALICE_RUN, "agent_id": _AGENT_ID})
            assert is_error, text
            assert "session_id is required" in text
        assert await ais_cancelled(ALICE_RUN) is False
    finally:
        await acleanup_run(ALICE_RUN)


async def test_connected_client_cannot_continue_another_users_run(db):
    await _store_alice(db)
    async with _http_client(_os(db)) as client:
        token, _ = await _connect(client)

        is_error, text = await _tool(
            client, token, "continue_run", {"run_id": ALICE_RUN, "session_id": ALICE_SESSION, "agent_id": _AGENT_ID}
        )
        # Refused by the ownership check, before the run is loaded.
        assert is_error, text
        assert "Run not found" in text


async def test_connected_client_cannot_run_into_another_users_session(db):
    await _store_alice(db)
    async with _http_client(_os(db)) as client:
        token, _ = await _connect(client)

        is_error, text = await _tool(
            client, token, "run_agent", {"agent_id": _AGENT_ID, "message": "hello", "session_id": ALICE_SESSION}
        )
        assert is_error, text
        assert "Session not found" in text


async def test_connected_client_keeps_its_own_sessions_and_runs(db, monkeypatch):
    from agno.os import mcp as mcp_module

    continued: Dict[str, Any] = {}

    async def continue_paused_run(component, *, run_id, session_id, user_id=None, requirements=None, **claim):
        continued.update(run_id=run_id, session_id=session_id, user_id=user_id)
        return RunOutput(run_id=run_id, session_id=session_id, agent_id=_AGENT_ID, content="continued")

    monkeypatch.setattr(mcp_module.run_service, "continue_paused_run", continue_paused_run)
    await _store_alice(db)
    try:
        async with _http_client(_os(db)) as client:
            token, me = await _connect(client)
            await _store_session(db, me, "my-session", "my-run", "my content", paused=True)

            is_error, text = await _tool(client, token, "get_session_runs", {"session_id": "my-session"})
            assert not is_error, text
            assert "my content" in text

            is_error, text = await _tool(
                client, token, "continue_run", {"run_id": "my-run", "session_id": "my-session", "agent_id": _AGENT_ID}
            )
            assert not is_error, text
            assert continued == {"run_id": "my-run", "session_id": "my-session", "user_id": me}

            is_error, text = await _tool(
                client, token, "cancel_run", {"run_id": "my-run", "session_id": "my-session", "agent_id": _AGENT_ID}
            )
            assert not is_error, text
        assert await ais_cancelled("my-run") is True
    finally:
        await acleanup_run("my-run")


# ==================== A person's own JWT on the same endpoint ====================


async def test_jwt_user_sees_only_their_own_sessions(db):
    await _store_alice(db)
    await _store_session(db, "bob", "bob-session", "bob-run", "bob content")
    async with _http_client(_os(db)) as client:
        token = _jwt("bob", ["agents:run", "sessions:read"])

        assert await _owners(client, token) == {"bob"}
        assert await _owners(client, token, user_id=ALICE) == {"bob"}
        is_error, text = await _tool(client, token, "get_session_runs", {"session_id": ALICE_SESSION})
        assert is_error, text
        assert ALICE_SECRET not in text


# ==================== Admins, and isolation off ====================


async def test_admin_still_sees_everyone(db):
    await _store_alice(db)
    await _store_session(db, "bob", "bob-session", "bob-run", "bob content")
    async with _http_client(_os(db)) as client:
        connected_admin, _ = await _connect(client, scope="agent_os:admin")
        for token in (_jwt("root", ["agent_os:admin"]), connected_admin):
            assert await _owners(client, token) == {ALICE, "bob"}
            assert await _owners(client, token, user_id=ALICE) == {ALICE}
            is_error, text = await _tool(client, token, "get_session_runs", {"session_id": ALICE_SESSION})
            assert not is_error, text
            assert ALICE_SECRET in text


async def test_isolation_off_leaves_sessions_shared(db):
    await _store_alice(db)
    async with _http_client(_os(db, user_isolation=False)) as client:
        token, _ = await _connect(client)

        assert await _owners(client, token) == {ALICE}
