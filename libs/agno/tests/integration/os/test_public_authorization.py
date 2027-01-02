"""One runtime serving anonymous clients and the JWT-authenticated Control Plane."""

import json
import time
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.os import AgentOS, CORSConfig, MCPConfig
from agno.os.config import AuthorizationConfig
from agno.os.middleware.jwt import AuthMiddleware
from agno.os.public import PublicSurface
from agno.os.public._limits import Admission

KEY = "public-control-plane-test-signing-key"
ORIGIN = "https://os.agno.com"


class AnswerModel(Model):
    def __init__(self):
        super().__init__(id="test-answer", name="test-answer", provider="test")

    def invoke(self, *args, **kwargs):
        return ModelResponse(role="assistant", content="Hello", response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


class AdmissionRecorder:
    ready = True

    def __init__(self):
        self.calls = []
        self.client_ids = []
        self.allowed = True

    async def aconsume(self, bucket, *, client_id):
        self.calls.append(bucket)
        self.client_ids.append(client_id)
        return Admission(self.allowed, retry_after=60)

    async def _aprepare(self):
        pass


def token(scopes=None, *, key=KEY, audience="mixed-os", expires=300):
    return jwt.encode(
        {
            "sub": "operator",
            "scopes": scopes if scopes is not None else ["agent_os:admin"],
            "aud": audience,
            "exp": int(time.time()) + expires,
        },
        key,
        algorithm="HS256",
    )


def auth(value=None):
    return {"Authorization": "Bearer " + (value if value is not None else token())}


def echo(message: str) -> str:
    return message


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    for name in ("JWT_VERIFICATION_KEY", "JWT_JWKS_FILE", "OS_SECURITY_KEY"):
        monkeypatch.delenv(name, raising=False)
    # Code-defined component discovery needs no PostgreSQL connection. Session
    # requests below use a real SQLite store; quota calls are recorded separately.
    monkeypatch.setattr("agno.agent.agent.get_agents", lambda **kwargs: [])
    db = SqliteDb(id="sessions", db_file=str(tmp_path / "sessions.db"))
    agent = Agent(id="docs", name="Docs", db=db, model=AnswerModel(), telemetry=False)
    hidden = Agent(id="private", db=db, model=AnswerModel(), telemetry=False)
    surface = PublicSurface(agents=[agent], mcp=True)
    limiter = AdmissionRecorder()
    surface._limiter = limiter
    os = AgentOS(
        id="mixed-os",
        agents=[agent, hidden],
        db=PostgresDb(db_url="postgresql+psycopg://unused:unused@127.0.0.1:1/unused"),
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[KEY], algorithm="HS256", verify_audience=True, user_isolation=True
        ),
        public=surface,
        mcp=MCPConfig(tools=[echo], default_tools=False, lifecycle_tools=False, stateless=True),
        internal_service_token="scheduler-secret",
        telemetry=False,
        auto_provision_dbs=False,
        cors_allowed_origins=[ORIGIN],
    )
    return SimpleNamespace(os=os, surface=surface, limiter=limiter, db=db)


def test_public_chat_and_authenticated_control_plane_share_one_app(runtime):
    client = TestClient(runtime.os.get_app())
    public = client.get("/agents")
    assert public.json() == [{"id": "docs", "name": "Docs", "description": ""}]
    assert "Authorization" in public.headers["vary"]
    assert client.get("/info").json()["auth_mode"] == "jwt"
    assert client.get("/config").status_code == 401
    assert client.get("/agents/private").status_code == 401

    run = client.post("/agents/docs/runs", data={"message": "hi", "stream": "false"})
    assert run.status_code == 200, run.text
    assert run.json()["content"] == "Hello"
    assert runtime.limiter.calls == ["run"]

    config = client.get("/config", headers=auth())
    assert config.status_code == 200, config.text
    assert config.json()["os_id"] == "mixed-os"
    assert config.headers["cache-control"] == "private, no-store"
    agents = client.get("/agents", headers=auth())
    assert {item["id"] for item in agents.json()} == {"docs", "private"}
    assert "model" in agents.json()[0]
    assert client.get("/agents/private", headers=auth()).status_code == 200
    assert client.get("/openapi.json").status_code == 401
    assert client.get("/openapi.json", headers=auth()).status_code == 200
    assert client.head("/health", headers=auth()).status_code == 200
    sessions = client.get("/sessions", params={"db_id": "sessions"}, headers=auth())
    assert sessions.status_code == 200, sessions.text
    assert run.json()["session_id"] in sessions.text
    assert runtime.limiter.calls == ["run"]


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_public_history_origin_comes_from_admission(runtime, kind):
    from agno.db.sql.history import HistoryQuery
    from agno.team import Team

    if kind == "team":
        team = Team(id="docs", db=runtime.db, model=AnswerModel(), members=[], telemetry=False)
        runtime.os.teams = [team]
        runtime.surface.teams = [team]
    route = f"/{kind}s/docs/runs"
    client = TestClient(runtime.os.get_app())
    fields = {"message": "hello", "stream": "false"}
    public = client.post(route, data=fields)
    private = client.post(route, data={**fields, "metadata": json.dumps({"origin": "public"})}, headers=auth())
    assert public.status_code == private.status_code == 200
    assert "origin" not in private.json()
    assert "origin" not in runtime.db.get_run(private.json()["run_id"], deserialize=False)["run_data"]
    part = runtime.db._query_run_history({kind: ["docs"]}, HistoryQuery(1, int(time.time()) + 5, public_only=True))
    assert [row["run_id"] for row in part["runs"]] == [public.json()["run_id"]]


def test_scoped_jwt_uses_existing_permissions_and_native_run_schema(runtime):
    client = TestClient(runtime.os.get_app())
    headers = auth(token(["agents:docs:read", "agents:docs:run"]))
    assert client.get("/config", headers=headers).status_code == 403
    assert client.get("/sessions", headers=headers).status_code == 403
    assert client.get("/agents/private", headers=headers).status_code == 403
    assert [item["id"] for item in client.get("/agents", headers=headers).json()] == ["docs"]
    fields = {"message": "hi", "stream": "false", "user_id": "cannot-impersonate"}
    assert client.post("/agents/docs/runs", data=fields).status_code == 400
    result = client.post("/agents/docs/runs", data=fields, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["user_id"] == "operator"
    assert runtime.limiter.calls == ["run"]
    assert client.post("/agents/private/runs", data=fields, headers=headers).status_code == 403


@pytest.mark.parametrize(
    "credential",
    ["", "garbage", token(key="wrong-signing-key-at-least-32-bytes"), token(audience="another-os"), token(expires=-60)],
)
@pytest.mark.parametrize("path", ["/config", "/agents", "/info", "/agents/docs/runs", "/mcp"])
def test_bad_credentials_never_fall_back_to_public(runtime, credential, path):
    client = TestClient(runtime.os.get_app())
    response = client.request(
        "POST" if path.endswith("runs") or path == "/mcp" else "GET", path, headers=auth(credential)
    )
    assert response.status_code == 401
    assert runtime.limiter.calls == []


def test_duplicate_bearers_and_insufficient_scopes_fail_before_admission(runtime):
    client = TestClient(runtime.os.get_app())
    headers = [("Authorization", "Bearer " + token()), ("Authorization", "Bearer invalid")]
    assert client.get("/config", headers=headers).status_code == 401
    response = client.post("/agents/docs/runs", data={"message": "hi"}, headers=auth(token(["config:read"])))
    assert response.status_code == 403
    assert not runtime.limiter.calls


def test_public_limits_remain_independent_of_authenticated_rest(runtime):
    runtime.limiter.allowed = False
    client = TestClient(runtime.os.get_app())
    response = client.post("/agents/docs/runs", data={"message": "hi"})
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
    assert client.get("/config", headers=auth()).status_code == 200
    # Even a verified admin JWT cannot bypass public MCP admission.
    for headers in ({}, auth()):
        assert (
            client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=headers).status_code
            == 429
        )
    assert runtime.limiter.calls == ["run", "mcp", "mcp"]


def test_scheduler_keeps_its_narrow_access(runtime):
    client = TestClient(runtime.os.get_app())
    headers = auth("scheduler-secret")
    assert client.get("/config", headers=headers).status_code == 403
    result = client.post(
        "/agents/private/runs", headers=headers, data={"message": "hi", "stream": "false", "user_id": "owner"}
    )
    assert result.status_code == 200, result.text
    assert not runtime.limiter.calls


@pytest.mark.parametrize("selected", [False, True])
def test_scoped_workflow_service_account_keeps_public_input_and_quota_rules(runtime, selected):
    from uuid import uuid4

    from pydantic import BaseModel

    from agno.db.schemas.service_accounts import ServiceAccount
    from agno.os.service_accounts import ServiceAccountVerifier, generate_token
    from agno.workflow import Step, StepInput, StepOutput, Workflow

    class SyncInput(BaseModel):
        reason: str

    def sync(step_input: StepInput) -> StepOutput:
        return StepOutput(content="synchronized")

    workflow = Workflow(id="sync", input_schema=SyncInput, db=runtime.db, steps=[Step(name="sync", executor=sync)])
    runtime.os.workflows = [workflow]
    runtime.surface.workflows = [workflow] if selected else []
    runtime.os._service_account_verifier = ServiceAccountVerifier(runtime.db)
    plaintext, digest, prefix = generate_token()
    runtime.db.create_service_account(
        ServiceAccount(
            id=str(uuid4()),
            name="sync-hook",
            token_hash=digest,
            token_prefix=prefix,
            scopes=["workflows:sync:run", "workflows:sync:read"],
            created_at=int(time.time()),
        ).to_dict()
    )
    client = TestClient(runtime.os.get_app())
    route = "/workflows/sync/runs"
    fields = {"message": '{"reason":"test"}', "stream": "false"}
    assert client.post(route, data=fields).status_code == 401
    assert client.post(route, data={**fields, "user_id": "owner"}, headers=auth(plaintext)).status_code == 400
    response = client.post(route, data=fields, headers=auth(plaintext))
    assert response.status_code == 200, response.text
    run = response.json()
    response = client.get(
        route + "/" + run["run_id"], params={"session_id": run["session_id"]}, headers=auth(plaintext)
    )
    assert response.status_code == 200, response.text
    assert client.get("/config", headers=auth(plaintext)).status_code == 403
    assert runtime.limiter.calls == ["run", "run"]


@pytest.mark.parametrize("scopes", [["agent_os:admin"], ["config:read"]])
def test_workflow_socket_requires_authentication_even_before_first_http_request(runtime, scopes):
    client = TestClient(runtime.os.get_app())
    with client.websocket_connect("/workflows/ws") as socket:
        assert socket.receive_json()["event"] == "connected"
        socket.send_json({"action": "ping"})
        assert socket.receive_json()["event"] == "auth_required"
        socket.send_json({"action": "authenticate", "token": "invalid"})
        assert socket.receive_json()["event"] == "auth_error"
        socket.send_json({"action": "authenticate", "token": token(scopes)})
        assert socket.receive_json()["event"] == "authenticated"
        assert socket.receive_json()["event"] == "authenticated"
        socket.send_json({"action": "ping"})
        assert socket.receive_json()["event"] == "pong"
        if scopes == ["config:read"]:
            socket.send_json({"action": "start-workflow", "workflow_id": "private-workflow"})
            assert socket.receive_json() == {"event": "error", "error": "Insufficient permissions to run this workflow"}


def test_mounted_runtime_keeps_route_permissions_and_public_selection(runtime):
    parent = FastAPI()
    parent.mount("/runtime", runtime.os.get_app())
    client = TestClient(parent)
    assert client.get("/runtime/agents").status_code == 200
    assert client.get("/runtime/config", headers=auth()).status_code == 200
    assert client.get("/runtime/config", headers=auth(token(["agents:read"]))).status_code == 403
    assert client.post("/runtime/agents/private/runs", data={"message": "hi"}).status_code == 401
    with client.websocket_connect("/runtime/workflows/ws") as socket:
        assert socket.receive_json()["event"] == "connected"
        socket.send_json({"action": "ping"})
        assert socket.receive_json()["event"] == "auth_required"


@pytest.mark.parametrize("mounted", [False, True])
@pytest.mark.parametrize("credential_kind", ["jwt", "pat"])
@pytest.mark.parametrize("path", ["/config", "/sessions", "/metrics", "/schedules"])
def test_native_management_scopes_are_enforced_with_and_without_mounts(runtime, mounted, credential_kind, path):
    from uuid import uuid4

    from agno.db.schemas.service_accounts import ServiceAccount
    from agno.os.service_accounts import ServiceAccountVerifier, generate_token

    runtime.os.public = None
    runtime.os.db = runtime.db
    runtime.os._service_account_verifier = ServiceAccountVerifier(runtime.db)

    def credential(scopes):
        if credential_kind == "jwt":
            return token(scopes)
        plaintext, digest, prefix = generate_token()
        runtime.db.create_service_account(
            ServiceAccount(
                id=str(uuid4()),
                name="test-" + uuid4().hex,
                token_hash=digest,
                token_prefix=prefix,
                scopes=scopes,
                created_at=int(time.time()),
            ).to_dict()
        )
        return plaintext

    app = runtime.os.get_app()
    if mounted:
        parent = FastAPI()
        parent.mount("/runtime", app)
        app = parent
    client = TestClient(app)
    url = ("/runtime" if mounted else "") + path
    params = {"db_id": "sessions"} if path in ("/sessions", "/metrics") else {}
    assert client.get(url, params=params).status_code == 401
    denied = client.get(url, params=params, headers=auth(credential([])))
    assert denied.status_code == 403, denied.text
    allowed = client.get(url, params=params, headers=auth(credential(["agent_os:admin"])))
    assert allowed.status_code == 200, allowed.text


@pytest.mark.parametrize("mounted", [False, True])
def test_public_info_counts_only_selected_components_and_preserves_discovery_schema(runtime, mounted):
    from agno.team import Team
    from agno.workflow import Workflow

    public_team = Team(id="public-team", members=[runtime.os.agents[0]], model=AnswerModel(), telemetry=False)
    private_team = Team(id="private-team", members=[runtime.os.agents[1]], model=AnswerModel(), telemetry=False)
    public_workflow = Workflow(id="public-workflow", steps=[], telemetry=False)
    private_workflow = Workflow(id="private-workflow", steps=[], telemetry=False)
    runtime.os.teams = [public_team, private_team]
    runtime.os.workflows = [public_workflow, private_workflow]
    runtime.surface.teams = [public_team]
    runtime.surface.workflows = [public_workflow]
    app = runtime.os.get_app()
    path = "/info"
    if mounted:
        parent = FastAPI()
        parent.mount("/runtime", app)
        app = parent
        path = "/runtime/info"
    client = TestClient(app)
    anonymous = client.get(path)
    authenticated = client.get(path, headers=auth())
    assert anonymous.status_code == authenticated.status_code == 200
    public_info = anonymous.json()
    native_info = authenticated.json()
    assert public_info.keys() == native_info.keys()
    assert public_info["readiness_path"] == native_info["readiness_path"] == "/readyz"
    for kind in ("agent", "team", "workflow"):
        assert public_info[kind + "_count"] == 1
        assert native_info[kind + "_count"] == 2
    for field in ("os_id", "name", "os_version", "agno_version", "auth_mode"):
        assert public_info[field] == native_info[field]
    assert public_info["auth_mode"] == "jwt"
    assert public_info["mcp"]["enabled"] is True
    assert native_info["mcp"]["tool_run_endpoint"] is True
    assert public_info["mcp"] == dict(native_info["mcp"], tool_run_endpoint=False)
    assert "Authorization" in anonymous.headers["vary"]
    assert authenticated.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize("unavailable", [False, True])
def test_public_socket_admission_rejects_before_accept(runtime, unavailable):
    runtime.surface.client_id = lambda request: request.headers["x-real-ip"]
    runtime.limiter.allowed = False
    if unavailable:

        async def fail(*args, **kwargs):
            raise RuntimeError("quota store unavailable")

        runtime.limiter.aconsume = fail
    with pytest.raises(WebSocketDisconnect) as closed:
        with TestClient(runtime.os.get_app()).websocket_connect("/workflows/ws", headers={"x-real-ip": "8.8.8.8"}):
            pytest.fail("Rejected upgrade must not be accepted")
    assert closed.value.code == 1008
    if not unavailable:
        assert runtime.limiter.calls == ["socket"]
        assert runtime.limiter.client_ids == ["8.8.8.8"]


def test_public_socket_pending_capacity_releases_on_authentication_and_disconnect(runtime, monkeypatch):
    monkeypatch.setattr("agno.os.public._middleware.MAX_PENDING_WEBSOCKETS", 2)
    client = TestClient(runtime.os.get_app())
    with ExitStack() as stack:
        first = stack.enter_context(client.websocket_connect("/workflows/ws"))
        second = stack.enter_context(client.websocket_connect("/workflows/ws"))
        assert first.receive_json()["event"] == second.receive_json()["event"] == "connected"
        with pytest.raises(WebSocketDisconnect) as closed:
            with client.websocket_connect("/workflows/ws"):
                pytest.fail("Pending capacity must be enforced")
        assert closed.value.code == 1008
        assert runtime.limiter.calls == ["socket", "socket"]
        first.send_json({"action": "authenticate", "token": token()})
        assert first.receive_json()["event"] == "authenticated"
        assert first.receive_json()["event"] == "authenticated"
        first.send_json({"action": "ping"})
        assert first.receive_json()["event"] == "pong"
        with client.websocket_connect("/workflows/ws") as third:
            assert third.receive_json()["event"] == "connected"
        with client.websocket_connect("/workflows/ws") as fourth:
            assert fourth.receive_json()["event"] == "connected"
        assert runtime.limiter.calls == ["socket"] * 4


@pytest.mark.parametrize("keep_alive", [False, True])
def test_public_socket_authentication_deadline_cannot_be_extended(runtime, monkeypatch, keep_alive):
    monkeypatch.setattr("agno.os.router.PUBLIC_WS_AUTH_TIMEOUT", 0.2)
    client = TestClient(runtime.os.get_app())
    with client.websocket_connect("/workflows/ws") as socket:
        assert socket.receive_json()["event"] == "connected"
        started = time.monotonic()
        with pytest.raises(WebSocketDisconnect) as closed:
            if keep_alive:
                while time.monotonic() - started < 2:
                    socket.send_json({"action": "ping"})
                    assert socket.receive_json()["event"] == "auth_required"
                    time.sleep(0.03)
                pytest.fail("Messages must not extend the authentication deadline")
            else:
                socket.receive_json()
        assert closed.value.code == 1008


def test_public_socket_closes_after_five_failed_authentication_attempts(runtime):
    with TestClient(runtime.os.get_app()).websocket_connect("/workflows/ws") as socket:
        assert socket.receive_json()["event"] == "connected"
        for _ in range(5):
            socket.send_json({"action": "authenticate", "token": "invalid"})
            assert socket.receive_json()["event"] == "auth_error"
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 1008


def test_public_socket_authentication_deadline_ends_after_verification(runtime, monkeypatch):
    monkeypatch.setattr("agno.os.router.PUBLIC_WS_AUTH_TIMEOUT", 0.2)
    with TestClient(runtime.os.get_app()).websocket_connect("/workflows/ws") as socket:
        assert socket.receive_json()["event"] == "connected"
        socket.send_json({"action": "authenticate", "token": token()})
        assert socket.receive_json()["event"] == "authenticated"
        assert socket.receive_json()["event"] == "authenticated"
        time.sleep(0.3)
        socket.send_json({"action": "ping"})
        assert socket.receive_json()["event"] == "pong"


def test_cors_covers_preflights_and_authorization_errors(runtime):
    client = TestClient(runtime.os.get_app())
    response = client.options(
        "/config",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    response = client.get("/config", headers={"Origin": ORIGIN, **auth("invalid")})
    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_unverified_development_middleware_cannot_open_the_public_api(runtime):
    app = runtime.os.get_app()
    app.add_middleware(AuthMiddleware, validate=False, authorization=True)
    response = TestClient(app).get("/config", headers=auth(token(key="untrusted-signature-key-at-least-32-bytes")))
    assert response.status_code == 404


@pytest.mark.parametrize("path, runner", [("/mcp", True), ("/custom", True), ("/custom", False)])
def test_mixed_api_distinguishes_blocked_transport_from_operator_runner(runtime, path, runner):
    runtime.surface.mcp = False
    runtime.os.mcp_config.path = path
    runtime.os.mcp_config.tool_run_endpoint = runner
    client = TestClient(runtime.os.get_app(), base_url="http://localhost")
    anonymous = client.get("/info").json()["mcp"]
    operator = client.get("/info", headers=auth()).json()["mcp"]
    assert client.post(path, headers=auth(), json={}).status_code == 404
    run = client.post(path + "/server/tools/echo/run", headers=auth(), json={"arguments": {"message": "hello"}})
    assert run.status_code == (200 if runner else 404), run.text
    assert anonymous == {"enabled": False, "path": None, "oauth": None, "tool_run_endpoint": False}
    assert operator == dict(anonymous, tool_run_endpoint=runner, path=path if runner else None)


@pytest.mark.parametrize("enabled", [True, False])
def test_public_readiness_advertises_only_the_public_mcp_transport(runtime, enabled):
    runtime.os.authorization = False
    runtime.os.authorization_config = None
    runtime.surface.mcp = enabled
    runtime.limiter.engine = MagicMock()
    client = TestClient(runtime.os.get_app())
    assert client.get("/info").status_code == 404
    assert client.get("/readyz").json() == {
        "status": "ok",
        "database": "ok",
        "request_limits": "ok",
        "agentos_mcp": {
            "enabled": enabled,
            "path": "/mcp" if enabled else None,
            "oauth": None,
            "tool_run_endpoint": False,
        },
    }


def test_public_only_mode_retains_its_closed_api_and_sockets(runtime):
    runtime.os.authorization = False
    runtime.os.authorization_config = None
    client = TestClient(runtime.os.get_app())
    assert client.get("/config", headers=auth()).status_code == 404
    assert client.get("/info").status_code == 404
    assert client.get("/agents").status_code == 200
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/workflows/ws"):
            pass
    assert error.value.code == 1008


def test_custom_workflow_socket_cannot_inherit_the_native_authentication_exemption(runtime):
    from fastapi import WebSocket

    base = FastAPI()

    @base.websocket("/workflows/ws")
    async def custom_socket(socket: WebSocket):
        await socket.accept()
        await socket.send_json({"private": "custom-handler"})

    runtime.os.base_app = base
    client = TestClient(runtime.os.get_app())
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/workflows/ws"):
            pass
    assert error.value.code == 1008


def test_mcp_serves_only_explicit_tools_for_anonymous_and_admin_callers(runtime):
    with TestClient(runtime.os.get_app(), base_url="http://localhost") as client:
        for credentials in ({}, auth()):
            response = client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream", **credentials},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            )
            assert response.status_code == 200, response.text
            import json

            data = (
                response.json()
                if response.headers["content-type"].startswith("application/json")
                else json.loads(next(line[6:] for line in response.text.splitlines() if line.startswith("data: ")))
            )
            assert [tool["name"] for tool in data["result"]["tools"]] == ["echo"]
    assert runtime.limiter.calls == ["mcp", "mcp"]


def test_configured_mcp_oauth_still_requires_its_own_authentication(runtime):
    from fastmcp.server.auth.providers.in_memory import InMemoryOAuthProvider

    runtime.os.mcp_auth = InMemoryOAuthProvider(base_url="http://localhost")
    with TestClient(runtime.os.get_app(), base_url="http://localhost") as client:
        assert client.get("/.well-known/oauth-authorization-server").status_code == 200
        response = client.post(
            "/mcp",
            headers={"Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert response.status_code == 401, response.text
        assert "resource_metadata" in response.headers["www-authenticate"]
        assert client.get("/config", headers=auth()).status_code == 200


@pytest.mark.parametrize("hosts,hostname", [(None, "localhost"), (["docs.example.com"], "docs.example.com")])
def test_public_mcp_card_matches_anonymous_access_and_default_host_guard(runtime, hosts, hostname):
    # The default host guard is localhost-only even though REST requires JWTs.
    # An explicit deployment allowlist remains authoritative.
    from agno.os.mcp import _mcp_server_is_open

    assert _mcp_server_is_open(runtime.os) is True
    runtime.os.mcp_config.allowed_hosts = hosts
    with TestClient(runtime.os.get_app(), base_url=f"http://{hostname}") as client:
        card = client.get("/mcp/server-card")
        assert card.status_code == 200, card.text
        assert "headers" not in card.json()["remotes"][0]
        headers = {"Accept": "application/json, text/event-stream"}
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "public-card-test", "version": "1"},
            },
        }
        response = client.post("/mcp", json=payload, headers=headers)
        assert response.status_code == 200 and "serverInfo" in response.text, response.text
        assert client.get("/config").status_code == 401
        assert client.get("/config", headers=auth()).status_code == 200
        rejected = client.post("/mcp", json=payload, headers={**headers, "Host": "unlisted.example.com"})
        # PublicSurface sanitizes the transport's invalid_host error.
        assert rejected.status_code == 400, rejected.text


@pytest.mark.parametrize("authorization,public_mcp", [(False, True), (True, False)])
def test_public_surface_does_not_hide_required_mcp_auth(runtime, monkeypatch, authorization, public_mcp):
    from agno.os.mcp import _mcp_server_is_open

    runtime.os.authorization = authorization
    runtime.surface.mcp = public_mcp
    # An environment JWT source keeps authentication configured even when
    # per-route authorization is off.
    monkeypatch.setenv("JWT_VERIFICATION_KEY", KEY)
    assert _mcp_server_is_open(runtime.os) is False


def test_public_surface_does_not_override_mcp_auth_provider(runtime):
    from agno.os.mcp import _mcp_server_is_open

    runtime.os.mcp_auth = object()
    assert _mcp_server_is_open(runtime.os) is False


PREVIEW = "https://docs-feature.example.com"
PREVIEW_PATTERN = r"https://docs-[a-z0-9-]+\.example\.com"


def browser_runtime(runtime):
    runtime.os.cors_allowed_origins = [ORIGIN]
    runtime.os.cors = CORSConfig(origins=[ORIGIN], origin_regex=PREVIEW_PATTERN)
    runtime.surface.enforce_browser_origins = True
    return TestClient(runtime.os.get_app())


@pytest.mark.parametrize("origin", [ORIGIN, PREVIEW])
def test_browser_policy_preflight_and_execution(runtime, origin):
    client = browser_runtime(runtime)
    headers = {"Origin": origin}
    preflight = client.options("/agents/docs/runs", headers={**headers, "Access-Control-Request-Method": "POST"})
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin
    response = client.post("/agents/docs/runs", headers=headers, data={"message": "hi", "stream": "false"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize("origin", ["https://evil.example.com", PREVIEW + ".evil.test", "null"])
def test_unlisted_browser_origin_cannot_start_a_run(runtime, origin):
    client = browser_runtime(runtime)
    response = client.post("/agents/docs/runs", headers={"Origin": origin}, data={"message": "hi"})
    assert response.status_code == 403
    assert "access-control-allow-origin" not in response.headers
    assert runtime.limiter.calls == []
    preflight = client.options("/agents/docs/runs", headers={"Origin": origin, "Access-Control-Request-Method": "POST"})
    assert preflight.status_code == 400


@pytest.mark.parametrize("status", [401, 403, 413, 429])
def test_preview_cors_headers_survive_auth_and_admission_errors(runtime, status):
    client = browser_runtime(runtime)
    headers = {"Origin": PREVIEW}
    if status == 401:
        response = client.get("/config", headers=headers)
    elif status == 403:
        response = client.get("/config", headers={**headers, **auth(token(scopes=[]))})
    else:
        if status == 413:
            runtime.surface.max_body_bytes = 10
        else:
            runtime.limiter.allowed = False
        response = client.post("/agents/docs/runs", headers=headers, data={"message": "a long enough request"})
    assert response.status_code == status, response.text
    assert response.headers["access-control-allow-origin"] == PREVIEW


def test_browser_policy_rejects_ambiguous_origins_and_allows_non_browser_clients(runtime):
    client = browser_runtime(runtime)
    response = client.post(
        "/agents/docs/runs", headers=[("Origin", ORIGIN), ("Origin", PREVIEW)], data={"message": "hi"}
    )
    assert response.status_code == 403
    assert client.post("/agents/docs/runs", data={"message": "hi", "stream": "false"}).status_code == 200


def test_browser_policy_websocket_origin(runtime):
    client = browser_runtime(runtime)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/workflows/ws", headers={"Origin": "https://evil.example.com"}):
            pass
    with client.websocket_connect("/workflows/ws", headers={"Origin": PREVIEW}) as socket:
        assert socket.receive_json()["event"] == "connected"
        socket.send_json({"action": "authenticate", "token": token()})
        assert socket.receive_json()["event"] == "authenticated"


def test_explicit_empty_cors_origins_do_not_reflect_auth_errors(runtime):
    runtime.os.cors_allowed_origins = []
    client = TestClient(runtime.os.get_app())
    response = client.get("/config", headers={"Origin": ORIGIN})
    assert response.status_code == 401
    assert "access-control-allow-origin" not in response.headers


def _mint_token(db, scopes, name=None):
    from uuid import uuid4

    from agno.db.schemas.service_accounts import ServiceAccount
    from agno.os.service_accounts import generate_token

    plaintext, digest, prefix = generate_token()
    db.create_service_account(
        ServiceAccount(
            id=str(uuid4()),
            name=name or "test-" + uuid4().hex,
            token_hash=digest,
            token_prefix=prefix,
            scopes=scopes,
        ).to_dict()
    )
    return plaintext


@pytest.mark.parametrize("kind", ["agents", "teams"])
def test_service_account_private_components_keep_bounded_admission(runtime, kind):
    from agno.os.service_accounts import DEFAULT_SERVICE_ACCOUNT_SCOPES, ServiceAccountVerifier
    from agno.team import Team

    runtime.os.teams = [
        Team(id="private", members=[runtime.os.agents[0]], db=runtime.db, model=AnswerModel(), telemetry=False)
    ]
    runtime.os._service_account_verifier = ServiceAccountVerifier(runtime.db)
    token = _mint_token(runtime.db, [f"{kind}:private:run", f"{kind}:private:read", "config:read"], name="hook")
    client = TestClient(runtime.os.get_app())
    headers = auth(token)
    route = f"/{kind}/private/runs"
    fields = {"message": "hello", "stream": "false"}
    assert client.post(route, data=fields).status_code == 401
    assert client.post(route, headers=auth("agno_pat_invalid"), data=fields).status_code == 401
    assert client.post(route, headers=auth(token + "bad"), data=fields).status_code == 401
    for scopes in (DEFAULT_SERVICE_ACCOUNT_SCOPES, [f"{kind}:*:run"], [f"{kind}:run", f"{kind}:private:read"]):
        assert client.post(route, headers=auth(_mint_token(runtime.db, scopes)), data=fields).status_code == 403
    assert client.post(route, headers=headers, data={**fields, "user_id": "owner"}).status_code == 400
    assert client.post(route, headers=headers, data={**fields, "background": "true"}).status_code == 400
    assert client.post(route + "?user_id=owner", headers=headers, data=fields).status_code == 400
    response = client.post(route, headers=headers, data=fields)
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["user_id"] == "sa:hook"
    poll = route + "/" + run["run_id"]
    params = {"session_id": run["session_id"]}
    assert client.get(poll, headers=headers, params=params).status_code == 200
    for scopes in ([f"{kind}:private:run", f"{kind}:read"], [f"{kind}:run", f"{kind}:private:read"]):
        assert client.get(poll, headers=auth(_mint_token(runtime.db, scopes)), params=params).status_code == 403
    assert client.get("/config", headers=headers).status_code == 404
    assert client.get(f"/{kind}/private", headers=headers).status_code == 404
    admin = auth(_mint_token(runtime.db, ["agent_os:admin"]))
    for caller in (headers, admin):
        assert client.post(poll + "/cancel", headers=caller, params=params).status_code == 404
        assert client.post(poll + "/cancel", headers=caller, data=params).status_code == 404
    assert client.post("/agents/docs/runs", headers=headers, data=fields).status_code == 403
    assert runtime.limiter.calls == ["run"] * 3
    runtime.limiter.allowed = False
    assert client.post(route, headers=headers, data=fields).status_code == 429


@pytest.mark.parametrize("kind", ["agents", "teams"])
@pytest.mark.parametrize("selected", [False, True])
def test_service_account_poll_sanitizes_failed_runs(runtime, kind, selected):
    from agno.os.service_accounts import ServiceAccountVerifier
    from agno.team import Team

    class FailingModel(AnswerModel):
        def invoke(self, *args, **kwargs):
            raise RuntimeError("private-diagnostic-marker")

    agent = Agent(id="failed", db=runtime.db, model=FailingModel(), telemetry=False)
    team = Team(id="failed", members=[agent], db=runtime.db, model=FailingModel(), telemetry=False)
    runtime.os.agents.append(agent)
    runtime.os.teams = [team]
    if selected:
        runtime.surface.agents.append(agent)
        runtime.surface.teams = [team]
    runtime.os._service_account_verifier = ServiceAccountVerifier(runtime.db)
    headers = auth(_mint_token(runtime.db, [f"{kind}:failed:run", f"{kind}:failed:read"]))
    client = TestClient(runtime.os.get_app())
    route = f"/{kind}/failed/runs"
    response = client.post(route, headers=headers, data={"message": "hello", "stream": "true"})
    assert "run_failed" in response.text and "private-diagnostic-marker" not in response.text
    started = next(json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:"))
    poll = client.get(route + "/" + started["run_id"], headers=headers, params={"session_id": started["session_id"]})
    assert poll.status_code == 503
    assert poll.json()["error"]["code"] == "run_failed"
    assert "private-diagnostic-marker" not in poll.text


def test_selected_workflow_poll_with_manual_jwt_middleware(runtime):
    from agno.workflow import Step, StepInput, StepOutput, Workflow

    def sync(step_input: StepInput) -> StepOutput:
        return StepOutput(content="done")

    workflow = Workflow(id="sync", db=runtime.db, steps=[Step(name="sync", executor=sync)])
    surface = PublicSurface(workflows=[workflow])
    surface._limiter = runtime.limiter
    app = AgentOS(
        id="mixed-os", db=runtime.os.db, workflows=[workflow], public=surface, telemetry=False, auto_provision_dbs=False
    ).get_app()
    app.add_middleware(
        AuthMiddleware, verification_keys=[KEY], algorithm="HS256", authorization=True, verify_audience=True
    )
    client = TestClient(app)
    route = "/workflows/sync/runs"
    read, run = "workflows:sync:read", "workflows:sync:run"
    response = client.post(route, headers=auth(token([run])), data={"message": "{}", "stream": "false"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert runtime.db.get_run(result["run_id"]).origin == "public"
    poll = route + "/" + result["run_id"]
    params = {"session_id": result["session_id"]}
    assert client.get(poll, headers=auth(token([read])), params=params).status_code == 200
    assert client.get(poll, headers=auth(token([run])), params=params).status_code == 403


@pytest.mark.parametrize(
    "selected,scopes,allowed",
    [
        (False, None, False),
        (False, ["workflows:*:run"], False),
        (False, ["workflows:sync:run"], True),
        (False, ["agent_os:admin"], True),
        (True, None, True),
        (True, ["workflows:*:run"], True),
        (True, ["workflows:sync:read"], False),
    ],
)
def test_public_workflow_socket_respects_service_account_scopes(runtime, selected, scopes, allowed):
    from agno.os.service_accounts import DEFAULT_SERVICE_ACCOUNT_SCOPES, ServiceAccountVerifier
    from agno.workflow import Step, StepInput, StepOutput, Workflow

    calls = []

    def sync(step_input: StepInput) -> StepOutput:
        calls.append(step_input.input)
        return StepOutput(content="done")

    workflow = Workflow(id="sync", db=runtime.db, steps=[Step(name="sync", executor=sync)])
    runtime.os.workflows = [workflow]
    runtime.surface.workflows = [workflow] if selected else []
    runtime.os._service_account_verifier = ServiceAccountVerifier(runtime.db)
    pat = _mint_token(runtime.db, DEFAULT_SERVICE_ACCOUNT_SCOPES if scopes is None else scopes)
    client = TestClient(runtime.os.get_app())
    with client.websocket_connect("/workflows/ws") as socket:
        assert socket.receive_json()["event"] == "connected"
        socket.send_json({"action": "authenticate", "token": pat})
        assert socket.receive_json()["event"] == "authenticated"
        assert socket.receive_json()["event"] == "authenticated"
        socket.send_json({"action": "start-workflow", "workflow_id": "sync", "message": "deploy"})
        if allowed:
            for _ in range(20):
                frame = socket.receive_text()
                assert frame.startswith("event: ") and "WorkflowError" not in frame, frame
                if frame.startswith("event: WorkflowCompleted"):
                    break
            else:
                pytest.fail("No completion event for the authorized workflow")
            assert calls == ["deploy"]
        else:
            assert socket.receive_json() == {"event": "error", "error": "Insufficient permissions to run this workflow"}
            for action in ("continue-workflow", "reconnect"):
                socket.send_json({"action": action, "workflow_id": "sync"})
                assert "Insufficient permissions" in socket.receive_json()["error"]
            assert not calls


def test_private_service_account_http_decisions(runtime):
    from unittest.mock import AsyncMock

    from agno.os.authz.audit import token_reference
    from agno.os.service_accounts import ServiceAccountVerifier

    runtime.os._service_account_verifier = ServiceAccountVerifier(runtime.db)
    app = runtime.os.get_app()
    sink = AsyncMock()
    app.state.authz_audit = sink
    client = TestClient(app)
    route = "/agents/private/runs"
    fields = {"message": "hello", "stream": "false"}
    broad = _mint_token(runtime.db, ["agents:run"], name="broad")
    named = _mint_token(runtime.db, ["agents:private:run", "agents:private:read"], name="hook")
    assert client.post(route, data=fields, headers=auth(broad)).status_code == 403
    response = client.post(route, data=fields, headers=auth(named))
    assert response.status_code == 200
    run = response.json()
    poll = route + "/" + run["run_id"]
    assert client.get(poll, params={"session_id": run["session_id"]}, headers=auth(named)).status_code == 200

    events = [call.args[0] for call in sink.arecord.await_args_list]
    assert [(event.action, event.actor, event.target) for event in events] == [
        ("access.denied", "sa:broad", "POST " + route),
        ("access.allowed", "sa:hook", "POST " + route),
        ("access.allowed", "sa:hook", "GET " + poll),
    ]
    assert events[0].metadata["reason"] == "private_component_denied"
    assert events[0].metadata["required"] == ["agents:private:run"]
    assert events[2].metadata["required"] == ["agents:private:read", "agents:private:run"]
    assert events[2].metadata["token"] == token_reference(named, None)
    assert named not in repr(events) and broad not in repr(events)


def test_native_refresh_stays_private_on_public_surface(runtime):
    from unittest.mock import AsyncMock

    from agno.knowledge import DocsKnowledge
    from agno.knowledge.page import SyncReport
    from agno.os.service_accounts import ServiceAccountVerifier
    from agno.tools.knowledge.management import _knowledge_id

    docs = DocsKnowledge(name="Guide", db=runtime.os.db, url="https://docs.example.org")
    docs.arefresh = AsyncMock(return_value=SyncReport(status="unchanged"))
    runtime.os.knowledge = [docs]
    runtime.os._service_account_verifier = ServiceAccountVerifier(runtime.db)
    app = runtime.os.get_app()
    runtime.os.db = runtime.db
    api = TestClient(app)
    url = "/knowledge/refresh"
    assert api.post(url).status_code in (401, 404)
    assert api.post(url, headers=auth(token(["agents:docs:run"]))).status_code == 403
    headers = auth(_mint_token(runtime.db, [f"knowledge:{_knowledge_id(docs)}:refresh"]))
    preview = url + "/preview"
    assert api.post(preview).status_code in (401, 404)
    assert api.get("/knowledge/status").status_code in (401, 404)
    assert api.post(preview, headers=auth(token(["agents:docs:run"]))).status_code == 403
    docs._apublished_page_count = AsyncMock(return_value=0)
    read = auth(_mint_token(runtime.db, [f"knowledge:{_knowledge_id(docs)}:read"]))
    assert api.get("/knowledge/status", headers=read).json()[0]["page_count"] == 0
    assert api.post(preview, headers=read).status_code == 403
    assert api.get("/knowledge/status", headers=headers).json() == []
    assert api.post(preview, json={"reindex": True}, headers=headers).status_code == 403
    docs.arefresh.assert_not_called()
    assert api.post(url, json={"force": True}, headers=headers).status_code == 403
    assert api.get("/config", headers=headers).status_code in (403, 404)
    result = api.post(url, headers=headers)
    assert result.status_code == 202, result.text
    poll = url + "/" + result.json()["run_id"]
    assert api.get(poll).status_code in (401, 404)
    assert api.get(poll, headers=headers).status_code == 200
    assert api.post(poll + "/cancel").status_code in (401, 404)
    assert api.post(poll + "/cancel", headers=headers).status_code == 200
