"""Unit tests for TrailingSlashMiddleware."""

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from agno.os.middleware.trailing_slash import TrailingSlashMiddleware


def homepage(request):
    """Simple homepage handler."""
    return PlainTextResponse(f"Path: {request.url.path}")


def agents_handler(request):
    """Agents endpoint handler."""
    return PlainTextResponse(f"Agents - Path: {request.url.path}")


def agent_runs_handler(request):
    """Agent runs endpoint handler."""
    agent_id = request.path_params.get("agent_id", "unknown")
    return PlainTextResponse(f"Agent {agent_id} runs - Path: {request.url.path}")


@pytest.fixture
def app():
    """Create a test app with trailing slash middleware."""
    routes = [
        Route("/", homepage),
        Route("/agents", agents_handler),
        Route("/agents/{agent_id}/runs", agent_runs_handler),
        Route("/health", homepage),
    ]
    app = Starlette(routes=routes)
    app.add_middleware(TrailingSlashMiddleware)
    return app


@pytest.fixture
def client(app):
    """Create a test client."""
    return TestClient(app, raise_server_exceptions=False)


def test_root_path_not_modified(client):
    """Root path '/' should not be modified."""
    response = client.get("/")
    assert response.status_code == 200
    assert "Path: /" in response.text


def test_path_without_trailing_slash(client):
    """Paths without trailing slash should work normally."""
    response = client.get("/agents")
    assert response.status_code == 200
    assert "Path: /agents" in response.text


def test_path_with_trailing_slash_stripped(client):
    """Paths with trailing slash should be stripped and route correctly."""
    response = client.get("/agents/")
    assert response.status_code == 200
    # The middleware strips the trailing slash, so the path seen by handler is /agents
    assert "Path: /agents" in response.text


def test_health_endpoint_with_trailing_slash(client):
    """Health endpoint should work with trailing slash."""
    response = client.get("/health/")
    assert response.status_code == 200
    assert "Path: /health" in response.text


def test_path_params_with_trailing_slash(client):
    """Path parameters should work correctly with trailing slash."""
    response = client.get("/agents/test-agent-123/runs/")
    assert response.status_code == 200
    assert "Agent test-agent-123 runs" in response.text
    assert "Path: /agents/test-agent-123/runs" in response.text


def test_path_params_without_trailing_slash(client):
    """Path parameters should work correctly without trailing slash."""
    response = client.get("/agents/test-agent-123/runs")
    assert response.status_code == 200
    assert "Agent test-agent-123 runs" in response.text


def test_post_request_with_trailing_slash(client):
    """POST requests with trailing slash should work."""
    response = client.post("/agents/")
    # Will get 405 since we only defined GET, but the point is no redirect
    assert response.status_code == 405  # Method not allowed, not 307 redirect


def test_no_redirect_status_code(client):
    """Ensure no 307 redirect is returned for trailing slash."""
    response = client.get("/agents/")
    # Should be 200, not 307 redirect
    assert response.status_code == 200
    # Verify the response is the actual content, not a redirect response
    assert "Agents" in response.text


def test_multiple_trailing_slashes(client):
    """Multiple trailing slashes should all be stripped."""
    # Note: This depends on how rstrip works - it strips all trailing slashes
    response = client.get("/agents///")
    assert response.status_code == 200
    assert "Path: /agents" in response.text


def test_query_string_preserved(app):
    """Query strings should be preserved when trailing slash is stripped."""

    def query_handler(request):
        return PlainTextResponse(f"Query: {request.query_params.get('foo', 'none')}")

    app.routes.append(Route("/search", query_handler))
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/search/?foo=bar")
    assert response.status_code == 200
    assert "Query: bar" in response.text


# --- A slash sent as %2F belongs to the last segment's value and stays ---


def item_handler(request):
    """Echo the path parameter exactly as the route received it."""
    return PlainTextResponse(f"item_id={request.path_params['item_id']!r}")


@pytest.fixture
def item_client(app):
    """The test app plus a route whose parameter takes the rest of the path."""
    app.routes.append(Route("/items/{item_id:path}", item_handler))
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    "path, raw_path, expected",
    [
        ("/agents/", b"/agents/", 1),
        ("/agents///", b"/agents///", 3),
        ("/users/a/", b"/users/a%2F", 0),
        ("/users/a/", b"/users/a%2f", 0),
        ("/users/a//", b"/users/a%2F/", 1),
        ("/users/a//", b"/users/a/%2F", 0),
        ("/users/https://id.example/", b"/users/https%3A%2F%2Fid.example%2F", 0),
        ("/users/https://id.example//", b"/users/https%3A%2F%2Fid.example%2F/", 1),
        ("/agents/", b"/agents/?limit=5", 1),
        ("/users/a/", b"/users/a%2F?limit=5", 0),
        ("/agents/", None, 1),
        ("/agents///", None, 3),
        ("/agents", b"/agents", 0),
    ],
)
def test_only_slashes_sent_as_slashes_are_stripped(path, raw_path, expected):
    from agno.os.middleware.trailing_slash import _trailing_slashes_to_strip

    assert _trailing_slashes_to_strip(path, raw_path) == expected


def test_encoded_trailing_slash_reaches_the_route_as_part_of_the_value(item_client):
    """An id that ends in a slash is not the id without it."""
    assert item_client.get("/items/a%2F").text == "item_id='a/'"
    assert item_client.get("/items/https%3A%2F%2Fid.example%2F").text == "item_id='https://id.example/'"
    assert item_client.get("/items/%2F").text == "item_id='/'"


def test_trailing_slash_after_an_encoded_one_is_still_stripped(item_client):
    assert item_client.get("/items/a%2F/").text == "item_id='a/'"
    assert item_client.get("/items/a%2F//").text == "item_id='a/'"


def test_plain_ids_are_unchanged_on_a_path_route(item_client):
    assert item_client.get("/items/a").text == "item_id='a'"
    assert item_client.get("/items/a/").text == "item_id='a'"
    assert item_client.get("/items/a/b/").text == "item_id='a/b'"


def test_raw_path_keeps_what_the_client_sent():
    """Code after the middleware can still tell an encoded slash from a slash."""
    seen = {}

    def raw_handler(request):
        seen["path"] = request.scope["path"]
        seen["raw_path"] = request.scope["raw_path"]
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/items/{item_id:path}", raw_handler)])
    app.add_middleware(TrailingSlashMiddleware)
    client = TestClient(app, raise_server_exceptions=False)

    assert client.get("/items/a%2Fb/").status_code == 200
    assert seen == {"path": "/items/a/b", "raw_path": b"/items/a%2Fb"}
