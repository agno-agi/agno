"""The scope check reads a request path the way the router does.

Starlette before 1.11.1 ends each route pattern with `$`, which also matches just before one
trailing newline. There, a request path that ends in an encoded newline reaches the route of
the path without it, so it needs that route's scopes. The auth middleware also answers 404 for any
path that holds a control character.
"""

import re
import sys
import time
import unicodedata

import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.routing import compile_path

from agno.company.files import CompanyFiles
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.os.authz import Authorization
from agno.os.middleware import jwt as jwt_middleware
from agno.os.scopes import check_route_scopes, get_default_scope_mappings, get_required_scopes_for_route
from agno.os.utils import flatten_routes

SECRET = "scope-check-control-characters-test-key"
OS_ID = "scope-check-test"
INTERNAL_TOKEN = "scope-check-internal-service-token"
TABLE = get_default_scope_mappings(company=True)
NOT_FOUND = {"detail": "Not Found"}
ROUTER_MATCHES_TRAILING_NEWLINE = compile_path("/x")[0].match("/x\n") is not None


def headers(scopes, user="casey"):
    claims = {"sub": user, "aud": OS_ID, "exp": int(time.time()) + 300, "scopes": scopes}
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


def admin():
    # Made for each request: a token made at import can expire before its test runs.
    return headers(["agent_os:admin"], user="root")


@pytest.fixture
def db(tmp_path):
    database = SqliteDb(db_file=str(tmp_path / "os.db"))
    yield database
    database.close()


@pytest.fixture
def client(db):
    """An AgentOS with Company on and scopes enforced."""
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        company=CompanyConfig(),
        telemetry=False,
        internal_service_token=INTERNAL_TOKEN,
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256"),
    )
    with TestClient(agent_os.get_app()) as test_client:
        yield test_client


def credential(client, kind):
    """Headers for a caller that may not read Tasks or write Goals."""
    if kind == "jwt":
        return headers([])
    if kind == "internal":
        return {"Authorization": f"Bearer {INTERNAL_TOKEN}"}
    body = {"name": "reader", "scopes": [{"scope": "metrics:read", "effect": "allow"}]}
    minted = client.post("/service-accounts", json=body, headers=admin())
    assert minted.status_code == 201, minted.text
    return {"Authorization": f"Bearer {minted.json()['token']}"}


def goal_names(client):
    listing = client.get("/company/goals", headers=admin())
    assert listing.status_code == 200, listing.text
    return sorted(row["name"] for row in listing.json()["data"])


@pytest.mark.parametrize("row", list(TABLE))
def test_a_row_gives_the_same_scopes_with_a_trailing_newline(row):
    method, pattern = row.split(" ", 1)
    path = pattern.replace("*", "x1")

    assert get_required_scopes_for_route(TABLE, method, path) == TABLE[row]
    assert get_required_scopes_for_route(TABLE, method, path + "\n") == TABLE[row]


@pytest.mark.parametrize(
    "path,scopes",
    [
        ("/company/tasks/t1/files", ["tasks:read", "wiki:read"]),
        ("/company/goals/g1/wiki", ["wiki:read"]),
        ("/company/routines/r1/runs", ["routines:read", "schedules:read"]),
    ],
)
def test_a_trailing_newline_does_not_reach_a_later_row(path, scopes):
    # Each path also matches a later row that ends in * and asks for other scopes.
    assert get_required_scopes_for_route(TABLE, "GET", path + "\n") == scopes


@pytest.mark.parametrize(
    "row,path",
    [
        ("POST /agui", "/agui\n"),
        ("GET /public/{id}/stats", "/public/7/stats\n"),
        # The ? of this row matches the newline itself.
        ("GET /letters/?", "/letters/\n"),
        ("GET /letters/?", "/letters/a\n"),
    ],
)
def test_a_custom_row_matches_a_trailing_newline(row, path):
    method = row.split(" ", 1)[0]
    assert get_required_scopes_for_route({row: ["custom:read"]}, method, path) == ["custom:read"]


def test_an_exact_row_wins_with_a_trailing_newline():
    # An exact row wins over an earlier pattern row, as it does for the path without the newline.
    table = {"GET /agents/*": ["agents:read"], "GET /agents/secret": ["agent_os:admin"]}
    assert get_required_scopes_for_route(table, "GET", "/agents/secret") == ["agent_os:admin"]
    assert get_required_scopes_for_route(table, "GET", "/agents/secret\n") == ["agent_os:admin"]


def test_a_row_for_a_renamed_route_matches_a_trailing_newline():
    # A row written for the old path of a renamed route guards the route under its current path.
    table = {"GET /company/products": ["custom:read"], "GET /company/*": ["company:read"]}
    for path in ("/company/goals", "/company/goals\n", "/company/products\n"):
        assert get_required_scopes_for_route(table, "GET", path) == ["custom:read"], path
    assert get_required_scopes_for_route(table, "GET", "/company/goals\n\n") == ["company:read"]


def test_a_path_with_no_row_still_has_none():
    assert get_required_scopes_for_route(TABLE, "GET", "/no-such-route") == []
    assert get_required_scopes_for_route(TABLE, "GET", "/no-such-route\n") == []


def test_the_route_decision_is_the_same_with_a_trailing_newline():
    # check_route_scopes decides for a service account token.
    refused = check_route_scopes(["metrics:read"], TABLE, "GET", "/company/tasks\n")
    assert refused.allowed is False
    assert refused.required_scopes == ["tasks:read"]
    assert check_route_scopes(["tasks:read"], TABLE, "GET", "/company/tasks\n").allowed is True
    # A listing of agents is filtered to the agents the caller may read, with or without the newline.
    for scopes in ([], ["agents:a1:read"], ["agents:read"]):
        assert check_route_scopes(scopes, TABLE, "GET", "/agents\n") == check_route_scopes(
            scopes, TABLE, "GET", "/agents"
        )


def test_every_route_of_the_app_gets_the_same_scopes_with_a_trailing_newline(client):
    table = client.app.state.scope_mappings
    scoped = set()
    for route in flatten_routes(client.app.routes):
        path = re.sub(r"\{[^}]+\}", "x1", getattr(route, "path", ""))
        for method in getattr(route, "methods", None) or []:
            plain = get_required_scopes_for_route(table, method, path)
            assert get_required_scopes_for_route(table, method, path + "\n") == plain, (method, path)
            if plain:
                scoped.add((method, path))

    # The walk covers the route families, not only Company.
    for expected in [
        ("GET", "/sessions"),
        ("POST", "/memories"),
        ("GET", "/knowledge/content"),
        ("POST", "/eval-runs"),
        ("GET", "/metrics"),
        ("GET", "/traces"),
        ("POST", "/service-accounts"),
        ("GET", "/schedules"),
        ("GET", "/approvals"),
        ("GET", "/components"),
        ("GET", "/registry"),
        ("POST", "/databases/all/migrate"),
        ("POST", "/agents/x1/runs"),
        ("POST", "/teams/x1/runs"),
        ("POST", "/workflows/x1/runs"),
        ("POST", "/company/goals"),
        ("GET", "/filesystem/files"),
    ]:
        assert expected in scoped, expected


@pytest.mark.parametrize("kind", ["jwt", "service_account", "internal"])
@pytest.mark.parametrize("refused_by", ["middleware", "scope lookup"])
def test_a_trailing_newline_is_refused_like_the_plain_path(client, monkeypatch, kind, refused_by):
    caller = credential(client, kind)
    if refused_by == "scope lookup":
        # With the 404 for control characters off, the scope lookup alone refuses the request.
        monkeypatch.setattr(jwt_middleware, "_CONTROL_CHARACTER", re.compile(r"(?!)"))
    status = 404 if refused_by == "middleware" else 403
    before = goal_names(client)

    assert client.get("/company/tasks", headers=caller).status_code == 403
    listing = client.get("/company/tasks%0A", headers=caller)
    assert listing.status_code == status, listing.text
    assert "data" not in listing.json()

    assert client.post("/company/goals", json={"name": "Plain"}, headers=caller).status_code == 403
    created = client.post("/company/goals%0A", json={"name": "Newline"}, headers=caller)
    assert created.status_code == status, created.text
    assert goal_names(client) == before


def test_the_scope_lookup_alone_asks_for_the_scopes_of_the_route(client, monkeypatch):
    monkeypatch.setattr(jwt_middleware, "_CONTROL_CHARACTER", re.compile(r"(?!)"))
    goal = client.post("/company/goals", json={"name": "SDK"}, headers=admin()).json()
    wiki = f"/company/goals/{goal['id']}/wiki%0A"

    # goals:read reads the Goal, and its wiki listing asks for wiki:read.
    refused = client.get(wiki, headers=headers(["goals:read"]))
    assert refused.status_code == 403
    assert refused.json() == {"detail": "Insufficient permissions. Required scope(s): wiki:read"}
    routed = 200 if ROUTER_MATCHES_TRAILING_NEWLINE else 404
    assert client.get(wiki, headers=headers(["wiki:read"])).status_code == routed


@pytest.mark.parametrize("encoded", ["%0A", "%0D", "%00", "%09", "%1F", "%7F", "%C2%85", "%C2%9F"])
def test_a_path_with_a_control_character_is_not_found(client, encoded):
    goal = client.post("/company/goals", json={"name": "SDK"}, headers=admin()).json()
    urls = [
        f"/company/goals{encoded}",
        f"/company/goals/{goal['id']}{encoded}",
        f"/company/goals/{encoded}{goal['id']}",
        f"/company{encoded}/goals",
        f"/company/goals{encoded}/",
        f"/company/goals{encoded}?limit=1",
    ]
    for url in urls:
        # The administrator may read every route, so the path alone is what is refused.
        for caller in (admin(), headers([]), {"Authorization": f"Bearer {INTERNAL_TOKEN}"}, {}):
            response = client.get(url, headers=caller)
            assert response.status_code == 404, (url, caller)
            assert response.json() == NOT_FOUND, (url, caller)
    created = client.post(f"/company/goals{encoded}", json={"name": "Control"}, headers=admin())
    assert created.status_code == 404
    assert goal_names(client) == ["SDK"]


def test_the_refused_characters_are_the_control_characters():
    refused = {code for code in range(sys.maxunicode + 1) if jwt_middleware._CONTROL_CHARACTER.search(chr(code))}
    assert refused == {code for code in range(sys.maxunicode + 1) if unicodedata.category(chr(code)) == "Cc"}


def test_a_path_without_a_control_character_still_reaches_its_route(client, db):
    files = CompanyFiles(db)
    files.write("wiki/café notes.md", "An idea.\n", expected_version=0)

    # A space, a letter outside ASCII and a line separator that is not a control character.
    page = client.get("/company/wiki/caf%C3%A9%20notes.md", headers=headers(["wiki:read"]))
    assert page.status_code == 200, page.text
    assert page.json()["content"] == "An idea.\n"
    missing = client.get("/company/wiki/a%E2%80%A8b.md", headers=headers(["wiki:read"]))
    assert missing.status_code == 404
    assert missing.json() != NOT_FOUND

    created = client.post("/company/goals", json={"name": "SDK"}, headers=headers(["goals:write"]))
    assert created.status_code == 201, created.text
    assert goal_names(client) == ["SDK"]
    for url in ["/company/goals", "/company/goals/", "/company/goals?limit=1"]:
        listing = client.get(url, headers=headers(["goals:read"]))
        assert listing.status_code == 200, url
        assert [row["name"] for row in listing.json()["data"]] == ["SDK"]
    assert client.get("/company/goals", headers=headers([])).status_code == 403
    assert client.get("/company/goals").status_code == 401
    assert client.get("/health").status_code == 200
