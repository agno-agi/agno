"""Unit tests for JWT middleware helper functions."""

import pytest

from agno.os.middleware import JWTMiddleware, TokenSource

# Test JWT secret for middleware initialization
JWT_SECRET = "test-secret-key-for-helper-tests"


@pytest.fixture
def middleware():
    """Create middleware instance for testing."""
    return JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
    )


@pytest.fixture
def middleware_with_auth():
    """Create middleware instance with authorization enabled."""
    return JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        authorization=True,
    )


def test_returns_expected_default_routes():
    """Test that default excluded routes include standard paths."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
    )

    excluded = middleware._get_default_excluded_routes()

    assert "/" in excluded
    assert "/health" in excluded
    assert "/info" in excluded
    assert "/docs" in excluded
    assert "/redoc" in excluded
    assert "/openapi.json" in excluded
    assert "/docs/oauth2-redirect" in excluded


def test_returns_list():
    """Test that method returns a list."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
    )

    excluded = middleware._get_default_excluded_routes()

    assert isinstance(excluded, list)


def test_extracts_agent_id(middleware):
    """Test extracting agent ID from path."""
    path = "/agents/my-agent/runs"
    result = middleware._extract_resource_id_from_path(path, "agents")
    assert result == "my-agent"


def test_extracts_team_id(middleware):
    """Test extracting team ID from path."""
    path = "/teams/my-team/runs"
    result = middleware._extract_resource_id_from_path(path, "teams")
    assert result == "my-team"


def test_extracts_workflow_id(middleware):
    """Test extracting workflow ID from path."""
    path = "/workflows/my-workflow/runs"
    result = middleware._extract_resource_id_from_path(path, "workflows")
    assert result == "my-workflow"


def test_extracts_id_with_dashes(middleware):
    """Test extracting ID with dashes."""
    path = "/agents/my-complex-agent-id/runs"
    result = middleware._extract_resource_id_from_path(path, "agents")
    assert result == "my-complex-agent-id"


def test_extracts_id_with_underscores(middleware):
    """Test extracting ID with underscores."""
    path = "/agents/my_agent_id/runs"
    result = middleware._extract_resource_id_from_path(path, "agents")
    assert result == "my_agent_id"


def test_extracts_id_with_numbers(middleware):
    """Test extracting ID with numbers."""
    path = "/agents/agent123/runs"
    result = middleware._extract_resource_id_from_path(path, "agents")
    assert result == "agent123"


def test_returns_none_for_list_endpoint(middleware):
    """Test that listing endpoint returns None."""
    path = "/agents"
    result = middleware._extract_resource_id_from_path(path, "agents")
    assert result is None


def test_returns_none_for_wrong_resource_type(middleware):
    """Test that wrong resource type returns None."""
    path = "/agents/my-agent/runs"
    result = middleware._extract_resource_id_from_path(path, "teams")
    assert result is None


def test_extracts_id_from_simple_path(middleware):
    """Test extracting ID from simple resource path."""
    path = "/agents/test-agent"
    result = middleware._extract_resource_id_from_path(path, "agents")
    assert result == "test-agent"


def test_handles_uuid_style_id(middleware):
    """Test extracting UUID-style ID."""
    path = "/agents/550e8400-e29b-41d4-a716-446655440000/runs"
    result = middleware._extract_resource_id_from_path(path, "agents")
    assert result == "550e8400-e29b-41d4-a716-446655440000"


def test_excludes_default_routes():
    """Test that default routes are excluded."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
    )

    assert middleware._is_route_excluded("/") is True
    assert middleware._is_route_excluded("/health") is True
    assert middleware._is_route_excluded("/info") is True
    assert middleware._is_route_excluded("/docs") is True
    assert middleware._is_route_excluded("/redoc") is True
    assert middleware._is_route_excluded("/openapi.json") is True


def test_does_not_exclude_protected_routes():
    """Test that protected routes are not excluded."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
    )

    assert middleware._is_route_excluded("/agents") is False
    assert middleware._is_route_excluded("/teams") is False
    assert middleware._is_route_excluded("/workflows") is False
    assert middleware._is_route_excluded("/sessions") is False


def test_custom_excluded_routes():
    """Test with custom excluded routes."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        excluded_route_paths=["/custom", "/public/*"],
    )

    assert middleware._is_route_excluded("/custom") is True
    assert middleware._is_route_excluded("/public/data") is True
    assert middleware._is_route_excluded("/protected") is False


def test_wildcard_pattern_matching():
    """Test wildcard pattern matching."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        excluded_route_paths=["/api/public/*"],
    )

    assert middleware._is_route_excluded("/api/public/status") is True
    assert middleware._is_route_excluded("/api/public/health") is True
    assert middleware._is_route_excluded("/api/private/data") is False


def test_handles_trailing_slash():
    """Test that trailing slashes are handled."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        excluded_route_paths=["/health"],
    )

    assert middleware._is_route_excluded("/health/") is True
    assert middleware._is_route_excluded("/health") is True


def test_empty_excluded_routes():
    """Test with empty excluded routes list."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        excluded_route_paths=[],
    )

    assert middleware._is_route_excluded("/health") is False
    assert middleware._is_route_excluded("/anything") is False


def test_returns_scopes_for_agents_list(middleware_with_auth):
    """Test scopes for listing agents."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/agents")
    assert "agents:read" in scopes


def test_returns_scopes_for_agent_run(middleware_with_auth):
    """Test scopes for running an agent."""
    scopes = middleware_with_auth._get_required_scopes("POST", "/agents/my-agent/runs")
    assert "agents:run" in scopes


def test_returns_scopes_for_teams_list(middleware_with_auth):
    """Test scopes for listing teams."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/teams")
    assert "teams:read" in scopes


def test_returns_scopes_for_team_run(middleware_with_auth):
    """Test scopes for running a team."""
    scopes = middleware_with_auth._get_required_scopes("POST", "/teams/my-team/runs")
    assert "teams:run" in scopes


def test_returns_scopes_for_workflows_list(middleware_with_auth):
    """Test scopes for listing workflows."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/workflows")
    assert "workflows:read" in scopes


def test_returns_scopes_for_workflow_run(middleware_with_auth):
    """Test scopes for running a workflow."""
    scopes = middleware_with_auth._get_required_scopes("POST", "/workflows/my-workflow/runs")
    assert "workflows:run" in scopes


def test_returns_scopes_for_sessions(middleware_with_auth):
    """Test scopes for sessions endpoint."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/sessions")
    assert "sessions:read" in scopes


def test_returns_scopes_for_config(middleware_with_auth):
    """Test scopes for config endpoint."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/config")
    assert "config:read" in scopes


def test_returns_scopes_for_traces(middleware_with_auth):
    """Test scopes for traces endpoint."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/traces")
    assert "traces:read" in scopes


def test_returns_scopes_for_trace_detail(middleware_with_auth):
    """Test scopes for trace detail endpoint."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/traces/trace-123")
    assert "traces:read" in scopes


def test_returns_scopes_for_trace_session_stats(middleware_with_auth):
    """Test scopes for trace session stats endpoint."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/trace_session_stats")
    assert "traces:read" in scopes


def test_returns_empty_for_unknown_route(middleware_with_auth):
    """Test that unknown routes return empty scopes."""
    scopes = middleware_with_auth._get_required_scopes("GET", "/unknown/route")
    assert scopes == []


def test_custom_scope_mappings():
    """Test with custom scope mappings."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        authorization=True,
        scope_mappings={
            "GET /custom/endpoint": ["custom:read"],
            "POST /custom/action": ["custom:write"],
        },
    )

    scopes = middleware._get_required_scopes("GET", "/custom/endpoint")
    assert "custom:read" in scopes

    scopes = middleware._get_required_scopes("POST", "/custom/action")
    assert "custom:write" in scopes


def test_empty_scopes_for_explicitly_allowed_route():
    """Test that explicitly allowed routes return empty scopes."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        authorization=True,
        scope_mappings={
            "GET /public/data": [],  # Explicitly allow without scopes
        },
    )

    scopes = middleware._get_required_scopes("GET", "/public/data")
    assert scopes == []


def test_header_source_message():
    """Test error message for header token source."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        token_source=TokenSource.HEADER,
    )

    message = middleware._get_missing_token_error_message()
    assert "Authorization header missing" in message


def test_cookie_source_message():
    """Test error message for cookie token source."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        token_source=TokenSource.COOKIE,
        cookie_name="my_token",
    )

    message = middleware._get_missing_token_error_message()
    assert "my_token" in message
    assert "cookie" in message.lower()


def test_both_source_message():
    """Test error message for both token sources."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        token_source=TokenSource.BOTH,
        cookie_name="jwt_cookie",
    )

    message = middleware._get_missing_token_error_message()
    assert "jwt_cookie" in message
    assert "header" in message.lower()
    assert "cookie" in message.lower()


def test_custom_cookie_name_in_message():
    """Test that custom cookie name appears in error message."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        token_source=TokenSource.COOKIE,
        cookie_name="custom_auth_token",
    )

    message = middleware._get_missing_token_error_message()
    assert "custom_auth_token" in message


def test_reflects_nothing_when_no_origins_configured(middleware):
    """With no allow-list, an error response reflects no Origin: echoing any origin with
    Allow-Credentials would let any site read an authenticated failure's body."""
    assert middleware._is_origin_allowed("http://localhost:3000", None) is False
    assert middleware._is_origin_allowed("https://example.com", None) is False


def test_reflects_nothing_when_empty_origins_list(middleware):
    assert middleware._is_origin_allowed("http://localhost:3000", []) is False
    assert middleware._is_origin_allowed("https://example.com", []) is False


def test_allows_configured_origin(middleware):
    """Test that configured origins are allowed."""
    allowed_origins = ["http://localhost:3000", "https://example.com"]

    assert middleware._is_origin_allowed("http://localhost:3000", allowed_origins) is True
    assert middleware._is_origin_allowed("https://example.com", allowed_origins) is True


def test_denies_unconfigured_origin(middleware):
    """Test that unconfigured origins are denied."""
    allowed_origins = ["http://localhost:3000"]

    assert middleware._is_origin_allowed("https://example.com", allowed_origins) is False
    assert middleware._is_origin_allowed("http://malicious.com", allowed_origins) is False


def test_case_sensitive_origin_matching(middleware):
    """Test that origin matching is case sensitive."""
    allowed_origins = ["http://localhost:3000"]

    assert middleware._is_origin_allowed("http://localhost:3000", allowed_origins) is True
    assert middleware._is_origin_allowed("HTTP://LOCALHOST:3000", allowed_origins) is False


def test_raises_error_without_any_credential_source():
    """No credential source at all (no JWT key, no security key, no verifier) is a
    silent authorize-everyone footgun; the middleware must refuse to construct."""
    with pytest.raises(ValueError) as exc_info:
        JWTMiddleware(
            app=None,
            verification_keys=None,
            algorithm="HS256",
        )

    assert "at least one credential source" in str(exc_info.value).lower()


def test_security_key_only_is_a_valid_credential_source():
    """The middleware doubles as the security-key auth layer: a security_key alone,
    with no JWT source, is a valid construction (JWT stays inert)."""
    middleware = JWTMiddleware(app=None, security_key="s3cret")
    assert middleware.validator is None
    assert middleware.security_key == "s3cret"


def test_authorization_enabled_implicitly_with_scope_mappings():
    """Test that authorization is enabled when scope_mappings provided."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        scope_mappings={"GET /test": ["test:read"]},
    )

    assert middleware.authorization is True


def test_authorization_stays_false_when_explicit():
    """Test that authorization=False is respected even with scope_mappings."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        authorization=False,
        scope_mappings={"GET /test": ["test:read"]},
    )

    assert middleware.authorization is False


def test_default_scope_mappings_merged_with_custom():
    """Test that custom scope mappings are merged with defaults."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        authorization=True,
        scope_mappings={"GET /custom": ["custom:read"]},
    )

    # Should have both default and custom mappings
    assert "GET /agents" in middleware.scope_mappings
    assert "GET /custom" in middleware.scope_mappings
    assert middleware.scope_mappings["GET /custom"] == ["custom:read"]


def test_custom_scope_mappings_override_defaults():
    """Test that custom scope mappings can override defaults."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        authorization=True,
        scope_mappings={"GET /agents": ["custom:agents:read"]},
    )

    assert middleware.scope_mappings["GET /agents"] == ["custom:agents:read"]


def test_custom_admin_scope():
    """Test that custom admin scope is used."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        admin_scope="custom:admin",
    )

    assert middleware.admin_scope == "custom:admin"


def test_default_admin_scope():
    """Test that default admin scope is used when not specified."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
    )

    assert middleware.admin_scope == "agent_os:admin"


def test_custom_claims_configuration():
    """Test custom claims configuration."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        user_id_claim="custom_user",
        session_id_claim="custom_session",
        scopes_claim="custom_scopes",
        audience_claim="custom_aud",
    )

    assert middleware.user_id_claim == "custom_user"
    assert middleware.session_id_claim == "custom_session"
    assert middleware.scopes_claim == "custom_scopes"
    assert middleware.audience_claim == "custom_aud"


def test_dependencies_and_session_state_claims():
    """Test dependencies and session state claims configuration."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        dependencies_claims=["org_id", "tenant_id"],
        session_state_claims=["theme", "language"],
    )

    assert middleware.dependencies_claims == ["org_id", "tenant_id"]
    assert middleware.session_state_claims == ["theme", "language"]


def test_token_source_configuration():
    """Test token source configuration."""
    middleware = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        token_source=TokenSource.COOKIE,
        cookie_name="my_jwt",
    )

    assert middleware.token_source == TokenSource.COOKIE
    assert middleware.cookie_name == "my_jwt"


# --- user_isolation opt-in flag ---


def test_user_isolation_defaults_false():
    """The opt-in flag must default to False so manual setups stay
    backwards-compatible with the pre-isolation behavior."""
    mw = JWTMiddleware(app=None, verification_keys=[JWT_SECRET], algorithm="HS256")
    assert mw.user_isolation is False


def test_user_isolation_respects_constructor_arg():
    mw = JWTMiddleware(
        app=None,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        user_isolation=True,
    )
    assert mw.user_isolation is True


class _FakeState:
    """Stand-in for Starlette's request.state — supports attribute set/get."""

    def __init__(self):
        self.__dict__["_attrs"] = {}

    def __setattr__(self, key, value):
        self._attrs[key] = value

    def __getattr__(self, key):
        try:
            return self._attrs[key]
        except KeyError as e:
            raise AttributeError(key) from e


@pytest.mark.asyncio
async def test_dispatch_sets_user_isolation_enabled_on_request_state():
    """Once the middleware processes a JWT, request.state should carry the
    flag so downstream helpers (get_scoped_user_id, resolve_db_and_scope)
    can short-circuit when isolation is off."""
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    import jwt

    secret = "user-isolation-flag-test-secret"
    mw = JWTMiddleware(
        app=None,
        verification_keys=[secret],
        algorithm="HS256",
        user_isolation=True,
        excluded_route_paths=[],
    )

    request = MagicMock()
    request.url = SimpleNamespace(path="/some/path")
    request.scope = {"type": "http", "path": "/some/path", "root_path": ""}
    request.method = "GET"
    request.headers = {
        "Authorization": f"Bearer {jwt.encode({'sub': 'u', 'scopes': [], 'exp': datetime.now(UTC) + timedelta(minutes=5)}, secret, algorithm='HS256')}",
        "origin": None,
    }
    request.cookies = {}
    request.app = MagicMock()
    request.app.state = SimpleNamespace()
    request.state = _FakeState()

    call_next = AsyncMock(return_value=MagicMock(status_code=200))
    await mw.dispatch(request, call_next)

    assert request.state.user_isolation_enabled is True


@pytest.mark.asyncio
async def test_dispatch_keeps_user_isolation_false_when_disabled():
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    import jwt

    secret = "off-by-default-secret"
    mw = JWTMiddleware(
        app=None,
        verification_keys=[secret],
        algorithm="HS256",
        excluded_route_paths=[],
    )

    request = MagicMock()
    request.url = SimpleNamespace(path="/some/path")
    request.scope = {"type": "http", "path": "/some/path", "root_path": ""}
    request.method = "GET"
    request.headers = {
        "Authorization": f"Bearer {jwt.encode({'sub': 'u', 'scopes': [], 'exp': datetime.now(UTC) + timedelta(minutes=5)}, secret, algorithm='HS256')}",
        "origin": None,
    }
    request.cookies = {}
    request.app = MagicMock()
    request.app.state = SimpleNamespace()
    request.state = _FakeState()

    call_next = AsyncMock(return_value=MagicMock(status_code=200))
    await mw.dispatch(request, call_next)

    assert request.state.user_isolation_enabled is False


# -- F1: authorization=True must have a JWT source (fail closed) ------------------------


def test_authorization_true_without_jwt_source_raises_even_with_security_key():
    """authorization=True with no JWT key would silently serve an OPEN instance (JWT and
    anonymous requests fall through); a security_key does not make it enforceable."""
    with pytest.raises(ValueError, match="authorization=True requires a JWT verification source"):
        JWTMiddleware(app=None, authorization=True, security_key="a-security-key")


def test_authorization_true_without_jwt_source_raises_even_with_service_account_verifier():
    """A service-account verifier (a db) must not mask a missing JWT key: PAT scopes are
    enforced independently, but JWT/anonymous requests would still be open."""
    from unittest.mock import MagicMock

    with pytest.raises(ValueError, match="authorization=True requires a JWT verification source"):
        JWTMiddleware(app=None, authorization=True, service_account_verifier=MagicMock())


def test_authorization_true_with_jwt_source_is_accepted():
    mw = JWTMiddleware(app=None, authorization=True, verification_keys=[JWT_SECRET], algorithm="HS256")
    assert mw.authorization is True


# -- C1: a JWT may not claim a reserved (sa: / __scheduler__) principal -----------------


def test_is_reserved_principal_matches_reserved_namespaces():
    from agno.os.middleware.jwt import is_reserved_principal

    assert is_reserved_principal("sa:claude-code")
    assert is_reserved_principal("sa:")
    assert is_reserved_principal("__scheduler__")
    assert not is_reserved_principal("alice")
    assert not is_reserved_principal("user@example.com")
    assert not is_reserved_principal("scheduler")
    assert not is_reserved_principal(None)
    assert not is_reserved_principal(123)


def test_resolve_expected_audience():
    """The single source of the audience-fallback rule shared by REST, /mcp, and WS.

    verify_audience off => no check; on => configured audience, else the AgentOS id. The
    third case is the invariant that once drifted (enforced on REST but not /mcp).
    """
    from agno.os.middleware.jwt import resolve_expected_audience

    # verify_audience off: never checked, regardless of audience/os_id.
    assert resolve_expected_audience(verify_audience=False, audience="a", os_id="os-1") is None
    # on + explicit audience: the audience wins.
    assert resolve_expected_audience(verify_audience=True, audience="a", os_id="os-1") == "a"
    # on + no audience: fall back to the AgentOS id (the drift-bug guard).
    assert resolve_expected_audience(verify_audience=True, audience=None, os_id="os-1") == "os-1"
    # on + neither: nothing to check against.
    assert resolve_expected_audience(verify_audience=True, audience=None, os_id=None) is None


def _bearer_request(sub, secret, path="/agents"):
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    import jwt as jwtlib

    token = jwtlib.encode(
        {"sub": sub, "scopes": [], "exp": datetime.now(UTC) + timedelta(minutes=5)},
        secret,
        algorithm="HS256",
    )
    request = MagicMock()
    request.url = SimpleNamespace(path=path)
    request.scope = {"type": "http", "path": path, "root_path": ""}
    request.method = "GET"
    request.headers = {"Authorization": f"Bearer {token}", "origin": None}
    request.cookies = {}
    request.app = MagicMock()
    request.app.state = SimpleNamespace()
    request.state = _FakeState()
    return request


@pytest.mark.asyncio
@pytest.mark.parametrize("reserved_sub", ["sa:claude-code", "__scheduler__"])
async def test_dispatch_rejects_jwt_claiming_reserved_principal(reserved_sub):
    """A valid-signature JWT whose subject impersonates a service account or the scheduler
    is rejected 401 before it is trusted — never passed through with the spoofed user_id."""
    from unittest.mock import AsyncMock, MagicMock

    secret = "reserved-principal-secret"
    mw = JWTMiddleware(app=None, verification_keys=[secret], algorithm="HS256", excluded_route_paths=[])
    request = _bearer_request(reserved_sub, secret)

    call_next = AsyncMock(return_value=MagicMock(status_code=200))
    response = await mw.dispatch(request, call_next)

    assert response.status_code == 401
    call_next.assert_not_awaited()
    assert getattr(request.state, "authenticated", False) is False


@pytest.mark.asyncio
async def test_dispatch_allows_normal_subject():
    from unittest.mock import AsyncMock, MagicMock

    secret = "normal-subject-secret"
    mw = JWTMiddleware(app=None, verification_keys=[secret], algorithm="HS256", excluded_route_paths=[])
    request = _bearer_request("alice", secret)

    call_next = AsyncMock(return_value=MagicMock(status_code=200))
    await mw.dispatch(request, call_next)

    call_next.assert_awaited_once()
    assert request.state.user_id == "alice"


# -- C4: the mount short-circuit trusts only this middleware's private marker -----------


def _no_token_request(path="/agents"):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    request = MagicMock()
    request.url = SimpleNamespace(path=path)
    request.scope = {"type": "http", "path": path, "root_path": ""}
    request.method = "GET"
    request.headers = {"origin": None}  # no Authorization
    request.cookies = {}
    request.app = MagicMock()
    request.app.state = SimpleNamespace()
    request.state = _FakeState()
    return request


@pytest.mark.asyncio
async def test_dispatch_does_not_trust_public_authenticated_flag():
    """A different middleware setting the public request.state.authenticated must NOT let
    a request skip AuthMiddleware: with a JWT source configured and no token, it 401s."""
    from unittest.mock import AsyncMock, MagicMock

    mw = JWTMiddleware(app=None, verification_keys=[JWT_SECRET], algorithm="HS256", excluded_route_paths=[])
    request = _no_token_request()
    request.state.authenticated = True  # spoofed by an unrelated middleware

    call_next = AsyncMock(return_value=MagicMock(status_code=200))
    response = await mw.dispatch(request, call_next)

    assert response.status_code == 401
    call_next.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_short_circuits_on_private_marker():
    """The private marker set by an outer AuthMiddleware instance short-circuits re-verification."""
    from unittest.mock import AsyncMock, MagicMock

    from agno.os.middleware.jwt import _AUTH_COMPLETE_ATTR

    mw = JWTMiddleware(app=None, verification_keys=[JWT_SECRET], algorithm="HS256", excluded_route_paths=[])
    request = _no_token_request()
    setattr(request.state, _AUTH_COMPLETE_ATTR, True)

    call_next = AsyncMock(return_value=MagicMock(status_code=200))
    await mw.dispatch(request, call_next)

    call_next.assert_awaited_once()


@pytest.mark.asyncio
async def test_dispatch_sets_private_marker_on_success():
    from unittest.mock import AsyncMock, MagicMock

    from agno.os.middleware.jwt import _AUTH_COMPLETE_ATTR

    secret = "marker-on-success-secret"
    mw = JWTMiddleware(app=None, verification_keys=[secret], algorithm="HS256", excluded_route_paths=[])
    request = _bearer_request("alice", secret)

    call_next = AsyncMock(return_value=MagicMock(status_code=200))
    await mw.dispatch(request, call_next)

    assert getattr(request.state, _AUTH_COMPLETE_ATTR, False) is True


class TestIssuerPinning:
    """``Authorization(issuer=...)`` must actually reject foreign issuers.

    A valid signature says the token was minted by SOMEONE holding a trusted key, not
    by the issuer you meant to trust: a deployment verifying several keys (multi-IdP,
    or a JWKS with more than one signer) accepts tokens from any of them. Pinning the
    ``iss`` claim is what makes that a rejection -- and it was previously accepted
    silently as an unknown kwarg and never enforced.
    """

    GOOD = "https://acme.example-idp.com/"
    EVIL = "https://evil.example/"

    def _validator(self, issuer=None):
        from agno.os.middleware.jwt import JWTValidator

        return JWTValidator(verification_keys=[JWT_SECRET], algorithm="HS256", issuer=issuer)

    def _token(self, **claims):
        from datetime import UTC, datetime, timedelta

        import jwt as pyjwt

        payload = {"sub": "u", "exp": datetime.now(UTC) + timedelta(hours=1), **claims}
        return pyjwt.encode(payload, JWT_SECRET, algorithm="HS256")

    def test_matching_issuer_is_accepted(self):
        payload = self._validator(issuer=self.GOOD).validate_token(self._token(iss=self.GOOD))
        assert payload["sub"] == "u"

    def test_foreign_issuer_is_rejected(self):
        import jwt as pyjwt

        with pytest.raises(pyjwt.InvalidIssuerError):
            self._validator(issuer=self.GOOD).validate_token(self._token(iss=self.EVIL))

    def test_missing_issuer_claim_is_rejected_when_pinned(self):
        import jwt as pyjwt

        with pytest.raises(pyjwt.InvalidTokenError):
            self._validator(issuer=self.GOOD).validate_token(self._token())

    def test_issuer_is_not_checked_when_unpinned(self):
        """Default stays permissive so existing deployments are unaffected."""
        payload = self._validator().validate_token(self._token(iss=self.EVIL))
        assert payload["sub"] == "u"

    def test_issuer_reaches_middleware_kwargs(self):
        """Regression: the pinned issuer must actually reach the middleware. It lives on the
        Authorization object (the released AuthorizationConfig has no such field, and pydantic
        would silently drop an unknown kwarg), so the builder takes it explicitly."""
        from agno.os.authz import Authorization
        from agno.os.config import AuthorizationConfig
        from agno.os.middleware.jwt import build_jwt_middleware_kwargs

        authz = Authorization(verification_keys=[JWT_SECRET], algorithm="HS256", issuer=self.GOOD)
        assert authz.issuer == self.GOOD
        config = AuthorizationConfig(verification_keys=[JWT_SECRET], algorithm="HS256")
        assert build_jwt_middleware_kwargs(config, authorization=True, issuer=authz.issuer)["issuer"] == self.GOOD
        assert "issuer" not in build_jwt_middleware_kwargs(config, authorization=True)  # unpinned by default


class TestCreateDevToken:
    """``create_dev_token`` mints a signed JWT the real validator accepts, carrying the claims
    ``auto_provision`` needs -- the honest local path (same pipeline as production, dev key)."""

    def test_the_real_validator_accepts_it_with_its_claims(self):
        from agno.os.auth import create_dev_token
        from agno.os.middleware.jwt import JWTValidator

        tok = create_dev_token("alice", secret=JWT_SECRET, email="a@co", name="Alice", scopes=["agents:read"])
        payload = JWTValidator(verification_keys=[JWT_SECRET], algorithm="HS256").validate_token(tok)
        assert payload["sub"] == "alice"
        assert payload["email"] == "a@co" and payload["name"] == "Alice"
        assert "agents:read" in payload["scopes"]

    def test_audience_and_standard_claims_are_stamped(self):
        import jwt as pyjwt

        from agno.os.auth import create_dev_token

        tok = create_dev_token("alice", secret=JWT_SECRET, audience="os-1")
        payload = pyjwt.decode(tok, JWT_SECRET, algorithms=["HS256"], audience="os-1")
        assert payload["aud"] == "os-1" and payload["sub"] == "alice"
        assert "exp" in payload and "iat" in payload and "jti" in payload

    def test_a_wrong_key_does_not_verify(self):
        import jwt as pyjwt

        from agno.os.auth import create_dev_token

        tok = create_dev_token("alice", secret=JWT_SECRET)
        with pytest.raises(pyjwt.InvalidSignatureError):
            pyjwt.decode(tok, "a-completely-different-secret-key-padding-xxxx", algorithms=["HS256"])

    def test_expired_token_is_rejected(self):
        import jwt as pyjwt

        from agno.os.auth import create_dev_token

        tok = create_dev_token("alice", secret=JWT_SECRET, expires_in=-10)
        with pytest.raises(pyjwt.ExpiredSignatureError):
            pyjwt.decode(tok, JWT_SECRET, algorithms=["HS256"])

    def test_exported_from_agno_os(self):
        from agno.os import create_dev_token as exported

        assert callable(exported)
