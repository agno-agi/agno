"""The credential-less user directory (no-IdP tier).

Covers the store itself (in-memory + SQLite), the admin HTTP surface
(``/users`` with roles merged in), and the enforcement value-add: a
disabled user is denied at the gate even with a valid token, and just-in-time
provisioning creates a directory row from token claims.
"""

from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.os.authz.audit import AuditEvent, AuditSink, DbAuditSink  # noqa: E402
from agno.os.authz.user_directory import UserDirectory  # noqa: E402

SECRET = "managed-users-secret-at-least-256-bits-long-padding-xxxxxx"
OS_ID = "managed-users-os"


class _CapturingSink(AuditSink):
    def __init__(self):
        self.events: list[AuditEvent] = []

    def record(self, event: AuditEvent) -> None:
        self.events.append(event)


def _token(sub: str, **claims) -> str:
    payload = {
        "sub": sub,
        "aud": OS_ID,
        "scopes": claims.pop("scopes", []),
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    payload.update(claims)
    return jwt.encode(payload, SECRET, algorithm="HS256")


def _auth(sub: str, **claims) -> dict:
    return {"Authorization": f"Bearer {_token(sub, **claims)}"}


# ----------------------------------------------------------------- store unit
@pytest.mark.parametrize("db_url", [None, "sqlite"])
def test_store_crud_and_disable(tmp_path, db_url):
    url = None if db_url is None else f"sqlite:///{tmp_path / 'users.db'}"
    store = UserDirectory(db_url=url)

    # create
    u = store.upsert("u1", email="u1@co", name="One")
    assert u["id"] == "u1" and u["email"] == "u1@co" and u["disabled"] is False
    assert store.get("u1")["name"] == "One"

    # partial update keeps untouched fields
    store.upsert("u1", name="Uno")
    after = store.get("u1")
    assert after["name"] == "Uno" and after["email"] == "u1@co"

    # list newest-first
    store.upsert("u2", email="u2@co")
    ids = [u["id"] for u in store.list()]
    assert set(ids) == {"u1", "u2"}

    # disable / enable + is_disabled fast path
    assert store.is_disabled("u1") is False
    store.set_disabled("u1", True)
    assert store.is_disabled("u1") is True
    assert [u["id"] for u in store.list(include_disabled=False)] == ["u2"]
    store.set_disabled("u1", False)
    assert store.is_disabled("u1") is False

    # unknown subject is not disabled (app may mint tokens for unseen users)
    assert store.is_disabled("ghost") is False

    # remove
    assert store.remove("u2") is True
    assert store.get("u2") is None
    assert store.remove("u2") is False


def _backdate(store: UserDirectory, user_id: str, created_at: int) -> None:
    """Rewrite a user's ``created_at`` through the store's own write path. The upsert
    carries every NOT NULL column for its insert half, so the whole row goes back."""
    row = {**store.get(user_id), "created_at": created_at}
    if store._mem is not None:
        store._mem[user_id] = row
        return
    store._db.upsert_authz_user(user_id, {k: v for k, v in row.items() if k != "id"})


@pytest.mark.parametrize("db_url", [None, "sqlite"])
def test_store_created_by_day_and_ids(tmp_path, db_url):
    """The directory reads behind /users/metrics agree across the in-memory and
    SQL paths: per-day counts honour the bounds, ids are sorted and skip disabled
    users on request."""
    day = 24 * 60 * 60
    url = None if db_url is None else f"sqlite:///{tmp_path / 'users.db'}"
    store = UserDirectory(db_url=url)
    store.upsert("u1")
    store.upsert("u2")
    store.upsert("u3")
    store.set_disabled("u3", True)
    # backdate u2 by two days through the same write path the store uses
    older = store.get("u2")["created_at"] - 2 * day
    if store._mem is not None:
        store._mem["u2"]["created_at"] = older
    else:
        _backdate(store, "u2", older)

    series = store.created_by_day()
    assert [row["count"] for row in series] == [1, 2]
    assert series[0]["date"] % day == 0 and series[1]["date"] - series[0]["date"] == 2 * day
    assert store.created_by_day(starting_at=series[1]["date"]) == [series[1]]
    assert store.created_by_day(ending_before=series[1]["date"]) == [series[0]]

    assert store.ids() == ["u1", "u2", "u3"]
    assert store.ids(include_disabled=False) == ["u1", "u2"]
    assert store.count_by_status() == {"total": 3, "disabled": 1}


def test_store_emits_audit_with_actor_and_diff():
    sink = _CapturingSink()
    store = UserDirectory()
    store._attach_audit(sink)  # what AgentOS does at wiring; no OS in this test

    store.upsert("u1", email="u1@co", actor="admin")
    store.upsert("u1", name="One", actor="admin")  # update
    store.set_disabled("u1", True, actor="admin")
    store.set_disabled("u1", True, actor="admin")  # no-op, no event
    store.set_disabled("u1", False, actor="admin")
    store.remove("u1", actor="admin")

    actions = [(e.action, e.target, e.actor) for e in sink.events]
    assert actions == [
        ("user.created", "u1", "admin"),
        ("user.updated", "u1", "admin"),
        ("user.disabled", "u1", "admin"),
        ("user.enabled", "u1", "admin"),
        ("user.removed", "u1", "admin"),
    ]


def test_provision_from_claims_is_idempotent():
    store = UserDirectory()
    user, was_created = store.provision_from_claims("u1", {"email": "u1@co", "name": "One"})
    assert was_created is True
    assert user["email"] == "u1@co" and user["name"] == "One"
    # second call is a no-op: returns the existing row, created=False (doesn't overwrite)
    again, was_created_again = store.provision_from_claims("u1", {"email": "changed@co"})
    assert was_created_again is False
    assert again["email"] == "u1@co"


# ----------------------------------------------------- HTTP API + enforcement
pytest.importorskip("sqlalchemy")  # managed roles persist/enforce via the native engine + SQLAlchemy

from agno.agent import Agent  # noqa: E402
from agno.db.in_memory import InMemoryDb  # noqa: E402
from agno.os import AgentOS  # noqa: E402
from agno.os.authz import Authorization  # noqa: E402
from agno.os.config import AuthorizationConfig  # noqa: E402


def _db_url() -> str:
    """A throwaway file-backed SQLite URL. Managed roles require a DB (no in-memory
    mode); file-backed so the same DB is visible across the threads TestClient uses."""
    import os
    import tempfile

    fd, path = tempfile.mkstemp(suffix=".authz.db")
    os.close(fd)
    return f"sqlite:///{path}"


def _roles(**kw):
    """A managed-roles Authorization with this file's verification settings (the object is the
    authorization, so the role store and the verification travel together)."""
    from agno.os.authz import Authorization

    return Authorization(
        db_url=_db_url(), verification_keys=[SECRET], algorithm="HS256", verify_audience=True, audience=OS_ID, **kw
    )


def _os(role_store, user_store, *, auto_provision=False):
    agent = Agent(id="research-agent", name="Research Agent", db=InMemoryDb())
    return AgentOS(
        id=OS_ID,
        agents=[agent],
        # The directory is a top-level concern now (mounts /users); roles stay on Authorization (/authz).
        user_directory=user_store,
        authorization=role_store,
    )


def test_users_api_crud_and_role_merge():
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles._create_role("viewer", name="Read-only viewer")
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())  # AgentOS requires a persistable directory

    app = _os(roles, users).get_app()
    client = TestClient(app)

    # create a user
    r = client.post("/users", headers=_auth("alice"), json={"id": "bob", "email": "bob@co"})
    assert r.status_code == 200, r.text
    assert r.json()["id"] == "bob" and r.json()["role_slug"] is None and r.json()["status"] == "active"
    assert r.json()["role_name"] is None  # no role -> no name either

    # give bob a role; the user view merges it in (singular: one role per user), with the display
    # name alongside the slug so a frontend needs no second request to /authz/roles
    roles.set_role("bob", "viewer")
    got = client.get("/users/bob", headers=_auth("alice")).json()
    assert got["email"] == "bob@co" and got["role_slug"] == "viewer" and got["role_name"] == "Read-only viewer"

    # list is paginated ({data, meta}) and includes bob with his role and its name
    listed = client.get("/users", headers=_auth("alice")).json()["data"]
    assert any(u["id"] == "bob" and u["role_slug"] == "viewer" and u["role_name"] == "Read-only viewer" for u in listed)

    # fuzzy search filters by id/email/name, case-insensitive, before pagination
    found = client.get("/users?search=BOB", headers=_auth("alice")).json()
    assert [u["id"] for u in found["data"]] == ["bob"] and found["meta"]["total_count"] == 1
    assert [u["id"] for u in client.get("/users?search=bob@co", headers=_auth("alice")).json()["data"]] == ["bob"]
    nothing = client.get("/users?search=zzz-no-match", headers=_auth("alice")).json()
    assert nothing["data"] == [] and nothing["meta"]["total_count"] == 0

    # sorting: any USER_SORT_FIELDS member, asc/desc; unknown field is a 422
    client.post("/users", headers=_auth("alice"), json={"id": "ann", "email": "ann@co"})
    by_id = client.get("/users?sort_by=id&sort_order=asc", headers=_auth("alice")).json()["data"]
    assert [u["id"] for u in by_id] == sorted(u["id"] for u in by_id)
    assert client.get("/users?sort_by=evil", headers=_auth("alice")).status_code == 422

    # update + delete; PATCH {"disabled": ...} is the revocation kill-switch
    client.patch("/users/bob", headers=_auth("alice"), json={"name": "Bob"})
    assert client.get("/users/bob", headers=_auth("alice")).json()["name"] == "Bob"
    disabled = client.patch("/users/bob", headers=_auth("alice"), json={"disabled": True}).json()
    assert disabled["status"] == "disabled" and disabled["disabled"] is True
    assert users.is_disabled("bob") is True
    enabled = client.patch("/users/bob", headers=_auth("alice"), json={"disabled": False}).json()
    assert enabled["status"] == "active" and users.is_disabled("bob") is False
    assert client.delete("/users/bob", headers=_auth("alice")).json()["deleted"] is True
    assert client.get("/users/bob", headers=_auth("alice")).status_code == 404


@pytest.mark.parametrize("user_id", ["https://id.example/users/bob", "https://id.example/users/bob/roles/viewer"])
def test_users_and_roles_api_with_url_subject(user_id):
    """Encoded slashes must reach the handlers as part of the subject, including /roles suffixes."""
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())
    client = TestClient(_os(roles, users).get_app())
    admin = _auth("alice")
    user_path = f"/users/{quote(user_id, safe='')}"
    role_path = f"/authz/subjects/{quote(user_id, safe='')}/roles"

    assert client.post("/users", headers=admin, json={"id": user_id}).status_code == 200
    updated = client.patch(user_path, headers=admin, json={"name": "Bob"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["id"] == user_id
    assert users.get(user_id)["name"] == "Bob"

    assigned = client.post(role_path, headers=admin, json={"role": "viewer"})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json() == {"subject": user_id, "role": "viewer"}
    assert roles.roles_of(user_id) == ["viewer"]
    assert client.get(role_path, headers=admin).json() == assigned.json()
    assert client.get(user_path, headers=admin).json()["role_slug"] == "viewer"

    # Allowing slashes must preserve the admin gate on both management surfaces.
    assert client.patch(user_path, headers=_auth("bob"), json={"name": "No"}).status_code == 403
    assert client.post(role_path, headers=_auth("bob"), json={"role": "admin"}).status_code == 403
    assert client.delete(f"{role_path}/viewer", headers=_auth("bob")).status_code == 403
    assert client.delete(user_path, headers=_auth("bob")).status_code == 403

    revoked = client.delete(f"{role_path}/viewer", headers=admin)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json() == {"subject": user_id, "role": None}
    assert roles.roles_of(user_id) == []
    assert client.post(role_path, headers=admin, json={"role": "viewer"}).status_code == 200
    disabled = client.patch(user_path, headers=admin, json={"disabled": True})
    assert disabled.status_code == 200, disabled.text
    assert users.is_disabled(user_id)
    deleted = client.delete(user_path, headers=admin)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"id": user_id, "deleted": True}
    assert users.get(user_id) is None
    assert roles.roles_of(user_id) == []
    assert client.get(user_path, headers=admin).status_code == 404
    assert client.get("/users/metrics", headers=admin).status_code == 200


def test_legacy_oauth_url_user_is_manageable_but_cannot_gain_a_role():
    """Legacy OAuth directory rows remain editable; routing must not bypass reserved-principal checks."""
    user_id = "__oauth__:https://claude.ai/oauth/mcp-oauth-client-metadata"
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())
    users.upsert(user_id)
    client = TestClient(_os(roles, users).get_app())
    admin = _auth("alice")
    user_path = f"/users/{quote(user_id, safe='')}"
    role_path = f"/authz/subjects/{quote(user_id, safe='')}/roles"

    updated = client.patch(user_path, headers=admin, json={"name": "Claude"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["id"] == user_id
    assert client.get(user_path, headers=admin).json()["name"] == "Claude"
    assigned = client.post(role_path, headers=admin, json={"role": "viewer"})
    assert assigned.status_code == 400, assigned.text
    assert "reserved server principal" in assigned.json()["detail"]
    assert roles.roles_of(user_id) == []
    assert client.delete(user_path, headers=admin).json()["deleted"] is True
    assert client.patch(user_path, headers=admin, json={"name": "Claude"}).status_code == 422


def test_user_metrics_api_with_a_role_store():
    """/users/metrics rides on the users router: directory counts, the per-day series
    (bounded by the date range), and the role breakdown from the role store. Admin-only,
    like the rest of user management."""
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles._create_role("viewer", name="Read-only viewer")
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())
    for user in ("alice", "bob", "carol", "dave"):
        users.upsert(user)
    roles.set_role("bob", "viewer")
    roles.set_role("carol", "viewer")
    users.set_disabled("dave", True)
    day = 24 * 60 * 60
    _backdate(users, "bob", users.get("bob")["created_at"] - 2 * day)

    client = TestClient(_os(roles, users).get_app())

    # admin-only: a directory user who is not an admin is refused, like the rest of /users
    assert client.get("/users/metrics", headers=_auth("bob")).status_code == 403

    body = client.get("/users/metrics", headers=_auth("alice")).json()
    assert {k: body[k] for k in ("total", "active", "disabled", "without_role")} == {
        "total": 4,
        "active": 3,
        "disabled": 1,
        "without_role": 1,
    }
    assert [row["count"] for row in body["created_per_day"]] == [1, 3]
    # each role carries its display name; a role never given one (admin, scopes only) shows its slug
    assert body["by_role"] == [
        {"role_slug": "admin", "role_name": "admin", "count": 1},
        {"role_slug": "viewer", "role_name": "Read-only viewer", "count": 2},
    ]

    # the date range bounds the series only; the counts stay whole-directory
    today = datetime.now(UTC).date().isoformat()
    bounded = client.get(f"/users/metrics?starting_date={today}", headers=_auth("alice")).json()
    assert bounded["created_per_day"] == [{"date": today, "count": 3}]
    assert bounded["total"] == 4
    assert (
        client.get("/users/metrics?starting_date=2030-01-01&ending_date=2020-01-01", headers=_auth("alice")).status_code
        == 422
    )
    # the far end of the calendar is a valid bound, not a 500
    assert client.get("/users/metrics?ending_date=9999-12-31", headers=_auth("alice")).json()["total"] == 4

    # deleting a user moves every number at once, with no refresh step in between
    client.delete("/users/carol", headers=_auth("alice"))
    after = client.get("/users/metrics", headers=_auth("alice")).json()
    assert after["total"] == 3
    assert [(r["role_slug"], r["count"]) for r in after["by_role"]] == [("admin", 1), ("viewer", 1)]


def test_user_metrics_api_without_a_role_store(tmp_path):
    """A users-only setup (a directory, no roles) still mounts /users and gets /users/metrics
    with it. Admin is the token's agent_os:admin scope; the role fields are null rather than
    zero so a frontend can tell 'no role store' from 'no roles'."""
    from agno.db.sqlite import SqliteDb
    from agno.os.authz import Authorization

    users = UserDirectory(auto_provision=False)
    users.upsert("zed")
    agent = Agent(id="research-agent", name="Research Agent", db=InMemoryDb())
    app = AgentOS(
        id=OS_ID,
        db=SqliteDb(db_file=str(tmp_path / "os.db")),
        agents=[agent],
        # provisioning off: the caller below must not register itself and move the counts
        user_directory=users,
        authorization=Authorization(
            verification_keys=[SECRET],
            algorithm="HS256",
            verify_audience=True,
            audience=OS_ID,
        ),
    ).get_app()
    client = TestClient(app)

    # a metrics:read token is not an admin of the directory
    assert client.get("/users/metrics", headers=_auth("x", scopes=["metrics:read"])).status_code == 403
    body = client.get("/users/metrics", headers=_auth("x", scopes=["agent_os:admin"])).json()
    assert body["total"] == 1 and body["disabled"] == 0
    # The role store is on with authorization, so the roster reports roles: one user, holding none
    assert body["without_role"] == 1 and body["by_role"] == []
    assert [row["count"] for row in body["created_per_day"]] == [1]


def test_users_api_is_admin_only():
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("alice", "admin")
    roles.set_role("bob", "viewer")
    users = UserDirectory(db_url=_db_url())  # AgentOS requires a persistable directory

    app = _os(roles, users).get_app()
    client = TestClient(app)

    assert client.get("/users", headers=_auth("bob")).status_code == 403  # non-admin
    assert client.get("/users").status_code == 401  # anonymous


def test_disabled_user_is_denied_even_with_valid_token():
    roles = _roles()
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("bob", "viewer")
    users = UserDirectory(db_url=_db_url())  # AgentOS requires a persistable directory
    users.upsert("bob", email="bob@co")

    client = TestClient(_os(roles, users).get_app())

    # bob (viewer) can read while active
    assert client.get("/agents/research-agent", headers=_auth("bob")).status_code == 200

    # disable bob -> denied on the next request despite the still-valid token + role
    users.set_disabled("bob", True)
    blocked = client.get("/agents/research-agent", headers=_auth("bob"))
    assert blocked.status_code == 403
    assert "disabled" in blocked.json()["detail"].lower()

    # re-enable -> allowed again
    users.set_disabled("bob", False)
    assert client.get("/agents/research-agent", headers=_auth("bob")).status_code == 200


def test_disabled_user_is_denied_on_websocket():
    """The kill-switch must also fire on the WebSocket connect path, not just HTTP:
    a disabled user with a valid token is rejected at WS authenticate."""
    import json as _json

    roles = _roles()
    roles.set_role_scopes("viewer", ["agents:*:read", "workflows:*:run"])
    roles.set_role("bob", "viewer")
    users = UserDirectory(db_url=_db_url())  # AgentOS requires a persistable directory
    users.upsert("bob", email="bob@co")

    client = TestClient(_os(roles, users).get_app())

    def _auth_result():
        with client.websocket_connect("/workflows/ws") as ws:
            for _ in range(8):
                if _json.loads(ws.receive_text()).get("event") == "connected":
                    break
            ws.send_text(_json.dumps({"action": "authenticate", "token": _token("bob", scopes=["workflows:run"])}))
            for _ in range(8):
                frame = _json.loads(ws.receive_text())
                if frame.get("event") in ("authenticated", "auth_error"):
                    return frame
        raise AssertionError("no auth result frame within 8 messages")

    # active -> authenticates over WS
    assert _auth_result()["event"] == "authenticated"

    # disabled -> rejected at WS authenticate despite a valid token
    users.set_disabled("bob", True)
    err = _auth_result()
    assert err["event"] == "auth_error" and err.get("error_type") == "user_disabled", err


def test_auto_provision_from_claims_at_the_gate():
    roles = _roles()
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("carol", "viewer")
    users = UserDirectory(db_url=_db_url())  # AgentOS requires a persistable directory

    client = TestClient(_os(roles, users, auto_provision=True).get_app())

    assert users.get("carol") is None
    # carol's first request provisions her from the token claims
    r = client.get("/agents/research-agent", headers=_auth("carol", email="carol@co", name="Carol"))
    assert r.status_code == 200
    provisioned = users.get("carol")
    assert provisioned is not None and provisioned["email"] == "carol@co" and provisioned["name"] == "Carol"


def test_auto_provision_grants_default_role_at_the_gate():
    """A user auto-provisioned on first request is granted the role flagged is_default,
    so they land usable rather than inert. Single-role model (one role)."""
    roles = _roles()
    roles.set_role_scopes("member", ["agents:*:read"], is_default=True)
    users = UserDirectory(db_url=_db_url())

    client = TestClient(_os(roles, users, auto_provision=True).get_app())

    assert roles.roles_of("dave") == []
    # dave's first authenticated request provisions him AND grants the default role,
    # so the very same request is already authorized to read the agent (agents:*:read).
    r = client.get("/agents/research-agent", headers=_auth("dave", email="dave@co", name="Dave"))
    assert r.status_code == 200, r.text
    assert roles.roles_of("dave") == ["member"]
    # a second request does not re-grant / duplicate
    client.get("/agents/research-agent", headers=_auth("dave"))
    assert roles.roles_of("dave") == ["member"]


def test_user_directory_true_builds_the_store_from_the_os_db(tmp_path):
    """AgentOS(user_directory=True) is the zero-ceremony path: AgentOS builds the
    UserDirectory from its own db, so callers avoid the manual store wiring."""
    from agno.db.sqlite import SqliteDb

    db = SqliteDb(db_file=str(tmp_path / "os.db"))
    os_ = AgentOS(
        id=OS_ID,
        agents=[Agent(id="a", name="A", db=InMemoryDb())],
        db=db,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[SECRET], algorithm="HS256"),
        user_directory=True,
    )
    assert isinstance(os_.user_directory, UserDirectory)
    # end to end: the app builds and the directory persists a user
    os_.get_app()
    os_.user_directory.upsert("alice", email="alice@co")
    assert os_.user_directory.get("alice")["email"] == "alice@co"


def test_user_directory_config_store_true_builds_from_db_and_keeps_options(tmp_path):
    """UserDirectory(auto_provision=False) builds the store from the OS db while keeping the other
    options (auto_provision, default_role, ...) you set."""
    from agno.db.sqlite import SqliteDb

    db = SqliteDb(db_file=str(tmp_path / "os.db"))
    os_ = AgentOS(
        id=OS_ID,
        agents=[Agent(id="a", name="A", db=InMemoryDb())],
        db=db,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[SECRET], algorithm="HS256"),
        user_directory=UserDirectory(auto_provision=True),
    )
    assert isinstance(os_.user_directory, UserDirectory)
    assert os_.user_directory.auto_provision is True


def test_user_directory_true_without_a_db_is_refused():
    """The directory backs the kill-switch and must persist, so the shorthand needs a db."""
    with pytest.raises(ValueError, match="needs a SQL database"):
        AgentOS(
            id=OS_ID,
            agents=[Agent(id="a", name="A", db=InMemoryDb())],
            authorization=True,
            authorization_config=AuthorizationConfig(verification_keys=[SECRET], algorithm="HS256"),
            user_directory=True,
        )


def test_stores_share_one_agno_db(tmp_path):
    """Passing the same agno db to the role/user/audit stores reuses its engine,
    so everything lives in one database (no second db_url to keep in sync)."""
    import sqlalchemy as sa

    from agno.db.sqlite import SqliteDb

    shared = SqliteDb(db_file=str(tmp_path / "shared.db"))
    r = Authorization(db=shared)
    u = UserDirectory(db=shared)
    a = DbAuditSink(db=shared)  # noqa: F841 (constructed for table creation)

    r.set_role_scopes("viewer", ["agents:*:read"])
    r.set_role("bob", "viewer")
    u.upsert("bob", email="bob@co")
    a.record(AuditEvent(action="role.set_scopes", actor="admin", target="viewer", timestamp=1))

    # all authz tables live in the single shared engine (native policy + grouping,
    # users, and the audit trail). Tables are created on first use by the db layer,
    # which is why each store is exercised above before this assertion.
    tables = set(sa.inspect(shared.db_engine).get_table_names())
    assert {
        "agno_authz_policy",
        "agno_authz_grouping",
        "agno_authz_users",
        "agno_authz_audit",
    } <= tables
    assert r.roles_of("bob") == ["viewer"]
    assert u.get("bob")["email"] == "bob@co"


def test_a_db_that_cannot_store_authz_is_refused():
    """A backend that does not implement the authorization contract must be rejected,
    rather than duck-typed for a SQLAlchemy engine and failing somewhere later."""
    from agno.db.in_memory import InMemoryDb
    from agno.os.authz._db import require_authz_db, supports_authz

    assert supports_authz(InMemoryDb()) is False
    assert supports_authz(None) is False
    with pytest.raises(RuntimeError, match="does not support authorization storage"):
        require_authz_db(InMemoryDb())


def test_agentos_adopts_its_db_so_the_kill_switch_persists(tmp_path):
    """Regression: a user directory created without a db must not stay in-memory.

    UserDirectory silently fell back to a process-local dict, so disabling a user
    -- the revocation that is supposed to outlive a valid token -- vanished on restart
    and was never seen by another replica. Managed roles refuse to run
    unpersisted at all; this makes the directory consistent by having AgentOS lend it
    the OS database, carrying any rows written beforehand across.
    """
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.os import AgentOS
    from agno.os.authz import Authorization

    db_file = str(tmp_path / "os.db")
    os_db = SqliteDb(db_file=db_file)

    users = UserDirectory(auto_provision=False)  # no db: the shape that used to be silently in-memory
    users.upsert("bob")
    users.set_disabled("bob", True)
    assert users.is_bound is False

    roles = Authorization(db_url=f"sqlite:///{db_file}", verification_keys=["k" * 40], algorithm="HS256")
    roles.set_role_scopes("admin", ["agent_os:admin"])
    AgentOS(
        id="user-adopt-os",
        agents=[Agent(id="a1", name="A", db=os_db)],
        db=os_db,
        user_directory=users,
        authorization=roles,
    ).get_app()

    # adopted, and the revocation made before adoption came across
    assert users.is_bound is True
    assert users.is_disabled("bob") is True

    # a second worker on the same database agrees
    replica = UserDirectory(db=SqliteDb(db_file=db_file))
    assert replica.is_disabled("bob") is True
    assert [u["id"] for u in replica.list()] == ["bob"]


def test_in_memory_directory_still_works_standalone():
    """The in-memory mode stays supported for tests/dev when there is no AgentOS db."""
    users = UserDirectory(auto_provision=False)
    users.upsert("ana", email="ana@example.com")
    users.set_disabled("ana", True)
    assert users.is_bound is False
    assert users.is_disabled("ana") is True


def test_user_store_without_a_persistable_db_fails_fast():
    """A user directory that cannot persist is not a deployment mode.

    It backs the disabled-user kill switch, so an in-memory one means a revocation is
    lost on restart and never reaches another replica -- the control silently does
    nothing. Managed roles already refuse this; the two must agree, otherwise the
    weaker of the pair decides how safe the deployment is.
    """
    from agno.agent import Agent
    from agno.db.in_memory import InMemoryDb
    from agno.os import AgentOS
    from agno.os.authz import Authorization

    non_sql_db = InMemoryDb()  # stands in for any db with no SQLAlchemy engine (e.g. Mongo)
    roles = Authorization(db_url="sqlite:///:memory:", verification_keys=["k" * 40], algorithm="HS256")
    roles.set_role_scopes("admin", ["agent_os:admin"])

    with pytest.raises(ValueError, match="needs a SQL database"):
        AgentOS(
            id="unpersisted-users-os",
            agents=[Agent(id="a1", name="A", db=non_sql_db)],
            db=non_sql_db,
            user_directory=UserDirectory(),  # bare: nothing to persist into
            authorization=roles,
        ).get_app()


def test_deleting_a_user_revokes_their_roles_no_access_reversal():
    """Revocation-reversal regression (ADM-1). Deleting a user must NOT restore access:
    the directory row is the kill-switch tombstone (absence reads as 'not disabled'), so
    deleting a disabled user while their role assignment survives would re-grant their
    still-valid token. Delete now cascades the role revocation, leaving them access-less."""
    roles = _roles()
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())

    app = _os(roles, users).get_app()
    client = TestClient(app)

    client.post("/users", headers=_auth("alice"), json={"id": "bob", "email": "bob@co"})
    roles.set_role("bob", "viewer")
    # bob can read while enabled and assigned
    assert client.get("/agents/research-agent", headers=_auth("bob")).status_code == 200
    # revoke via disable
    client.patch("/users/bob", headers=_auth("alice"), json={"disabled": True})
    assert client.get("/agents/research-agent", headers=_auth("bob")).status_code == 403
    # delete the disabled user -> role revoked in the same op, tombstone gone
    assert client.delete("/users/bob", headers=_auth("alice")).status_code == 200
    assert roles.roles_of("bob") == [], "delete must revoke the user's role assignments"
    # bob's still-valid token must NOT regain access (would be 200 before the fix)
    assert client.get("/agents/research-agent", headers=_auth("bob")).status_code == 403


def test_profile_upsert_does_not_clobber_the_disabled_flag():
    """Lost-update regression (ADM-3). A profile edit (or JIT provision) must never write
    `disabled`: it is set only by the explicit, atomic set_disabled. Otherwise a profile
    edit carrying a stale snapshot would silently un-revoke a disabled user."""
    users = UserDirectory(db_url=_db_url())
    users.upsert("bob", email="bob@co")
    users.set_disabled("bob", True)
    assert users.is_disabled("bob") is True

    # a profile edit (email/name) must leave `disabled` untouched
    users.upsert("bob", name="Bob R.")
    assert users.is_disabled("bob") is True, "upsert reverted the revocation"
    assert users.get("bob")["name"] == "Bob R."

    # re-enable is still explicit and works
    users.set_disabled("bob", False)
    assert users.is_disabled("bob") is False


def test_user_directory_without_auth_is_allowed_as_a_roster():
    """Behaviour change: a user directory is a roster, not a security boundary. Configuring one
    without authentication/authorization no longer raises -- it builds (a no-IdP roster keyed off
    the run's self-asserted user_id) and only WARNS that the disabled kill-switch is advisory
    until auth is added. The store is still seeded onto app.state so the no-auth run hook works."""
    agent_os = AgentOS(
        id=OS_ID,
        agents=[Agent(id="research-agent", name="R", db=InMemoryDb())],
        # neither authentication nor authorization: a plain roster
        user_directory=UserDirectory(db_url=_db_url()),
    )
    app = agent_os.get_app()  # no raise
    assert getattr(app.state, "user_store", None) is not None


def test_assign_unknown_role_is_rejected():
    """Namespace/collision regression (ADM-4). Assigning a role that does not exist must
    be refused, so an arbitrary string (e.g. a transposed user id) cannot be written as a
    role assignment and turn a real user id into a 'role name'."""
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())

    app = _os(roles, users).get_app()
    client = TestClient(app)

    # unknown role -> 404, nothing written
    r = client.post("/authz/subjects/bob/roles", headers=_auth("alice"), json={"role": "does-not-exist"})
    assert r.status_code == 404, r.text
    assert roles.roles_of("bob") == []
    # an existing role still assigns
    roles.set_role_scopes("viewer", ["agents:*:read"])
    ok = client.post("/authz/subjects/bob/roles", headers=_auth("alice"), json={"role": "viewer"})
    assert ok.status_code == 200, ok.text
    assert roles.roles_of("bob") == ["viewer"]


def test_workflow_continue_over_ws_enforces_the_approval_gate(monkeypatch):
    """Issue-3 regression: the WebSocket continue-workflow path must enforce the same
    admin-approval gate as the REST /continue route. A run initiator holding workflows:run
    but not approvals:write must NOT be able to self-approve an admin-required pause by
    continuing over WS."""
    import json as _json

    from agno.db.sqlite import SqliteDb

    roles = _roles()
    roles.set_role_scopes("runner", ["workflows:*:run"])  # can run, NOT approvals:write
    roles.set_role("bob", "runner")
    users = UserDirectory(db_url=_db_url())
    users.upsert("bob", email="bob@co")

    os_db = SqliteDb(db_url=_db_url())
    agent = Agent(id="research-agent", name="R", db=InMemoryDb())
    agent_os = AgentOS(
        id=OS_ID,
        agents=[agent],
        db=os_db,
        authorization=Authorization(
            verification_keys=[SECRET],
            algorithm="HS256",
            verify_audience=True,
            audience=OS_ID,
            authorization_provider=roles.provider,
        ),
        user_directory=users,
    )
    app = agent_os.get_app()

    # force a pending admin-required approval for the run being continued
    async def _pending(*args, **kwargs):
        return ([{"id": "a1", "status": "pending"}], 1)

    monkeypatch.setattr(agent_os.db, "get_approvals", _pending, raising=False)

    client = TestClient(app)
    with client.websocket_connect("/workflows/ws") as ws:
        for _ in range(8):
            if _json.loads(ws.receive_text()).get("event") == "connected":
                break
        ws.send_text(_json.dumps({"action": "authenticate", "token": _token("bob", scopes=["workflows:run"])}))
        for _ in range(8):
            if _json.loads(ws.receive_text()).get("event") == "authenticated":
                break
        ws.send_text(
            _json.dumps(
                {
                    "action": "continue-workflow",
                    "workflow_id": "research-agent",
                    "run_id": "r1",
                    "step_requirements": {},
                }
            )
        )
        for _ in range(8):
            frame = _json.loads(ws.receive_text())
            if frame.get("event") == "error":
                assert "admin approval" in frame.get("error", ""), frame
                break
        else:
            raise AssertionError("no error frame within 8 messages")


def test_users_api_is_gated_whenever_an_auth_middleware_runs(tmp_path, monkeypatch):
    """/users is open only on a no-auth OS. With a JWT key from the environment and authorization
    off, an auth middleware still runs and every caller has a verified identity, so the gate must
    apply: anonymous 401, a plain token 403, an admin-scoped token 200. Keying the gate on
    authorization alone opened the roster to every signed token in that mode."""
    from agno.db.sqlite import SqliteDb
    from agno.os.config import AuthorizationConfig

    monkeypatch.setenv("JWT_VERIFICATION_KEY", SECRET)
    db = SqliteDb(db_file=str(tmp_path / "env.db"))
    agent_os = AgentOS(
        id=OS_ID,
        agents=[Agent(id="a", name="A", db=db)],
        db=db,
        authorization_config=AuthorizationConfig(algorithm="HS256"),  # verification only, RBAC off
        user_directory=True,
    )
    client = TestClient(agent_os.get_app())
    client.get("/agents", headers=_auth("alice"))  # alice is JIT-provisioned

    assert client.get("/users").status_code == 401  # anonymous: the OS is not open
    assert client.get("/users", headers=_auth("mallory")).status_code == 403  # signed, not admin
    assert client.patch("/users/alice", headers=_auth("mallory"), json={"disabled": True}).status_code == 403
    assert client.get("/agents", headers=_auth("alice")).status_code == 200  # alice untouched
    admin = {"Authorization": f"Bearer {_token('op', scopes=['agent_os:admin'])}"}
    assert client.get("/users", headers=admin).status_code == 200  # a real admin still can


def test_users_api_refuses_reserved_principals_and_role_slugs():
    """The directory holds people. A service-account or system principal is never looked up in it,
    so a row for one is dead weight and disabling it is a revocation that never happens; a role slug
    is not a person and breaks the roster and its metrics. Both are refused on create and on the
    create-on-PATCH path."""
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())
    client = TestClient(_os(roles, users).get_app())
    for bad in ("sa:svc", "__scheduler__", "__oauth__:client", "viewer"):
        assert client.post("/users", headers=_auth("alice"), json={"id": bad}).status_code == 422, bad
        assert client.patch(f"/users/{bad}", headers=_auth("alice"), json={"disabled": True}).status_code == 422, bad
        assert users.get(bad) is None
    assert client.post("/users", headers=_auth("alice"), json={"id": "bob", "email": "bob@co"}).status_code == 200


def test_users_api_admits_the_security_key_as_root(tmp_path, monkeypatch):
    """In security-key mode the key is the OS's unscoped root: it carries no subject and no scopes,
    and every other route admits it. The admin gate must admit it too, or a directory on a
    security-key deployment has no administrator at all. Anonymous and a wrong key stay out."""
    from agno.db.sqlite import SqliteDb
    from agno.os.settings import AgnoAPISettings

    monkeypatch.delenv("JWT_VERIFICATION_KEY", raising=False)
    monkeypatch.delenv("JWT_JWKS_FILE", raising=False)
    db = SqliteDb(db_file=str(tmp_path / "key.db"))
    agent_os = AgentOS(
        id=OS_ID,
        agents=[Agent(id="a", name="A", db=db)],
        db=db,
        settings=AgnoAPISettings(os_security_key="root-key"),
        user_directory=True,
    )
    client = TestClient(agent_os.get_app())
    root = {"Authorization": "Bearer root-key"}

    assert client.get("/users").status_code == 401
    assert client.get("/users", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/users", headers=root).status_code == 200
    assert client.post("/users", headers=root, json={"id": "bob"}).status_code == 200
    assert client.patch("/users/bob", headers=root, json={"disabled": True}).status_code == 200


def test_users_api_is_gated_under_a_manually_added_jwt_middleware(tmp_path, monkeypatch):
    """The third way JWT gets turned on: app.add_middleware(JWTMiddleware, ...) after get_app(),
    with authorization=False. /info reports auth_mode jwt for it, so /users must be gated too;
    keying the gate on the mount-time flag alone left it open to any signed token."""
    from agno.db.sqlite import SqliteDb
    from agno.os.middleware import JWTMiddleware

    monkeypatch.delenv("JWT_VERIFICATION_KEY", raising=False)
    monkeypatch.delenv("JWT_JWKS_FILE", raising=False)
    db = SqliteDb(db_file=str(tmp_path / "manual.db"))
    users = UserDirectory(db=db, auto_provision=False)
    users.upsert("victim", email="v@co")
    app = AgentOS(id=OS_ID, agents=[Agent(id="a", name="A", db=db)], db=db, user_directory=users).get_app()
    app.add_middleware(JWTMiddleware, verification_keys=[SECRET], algorithm="HS256", authorization=True)
    client = TestClient(app)

    assert client.get("/users").status_code == 401  # anonymous
    plain = _auth("someone", scopes=[])
    assert client.get("/users", headers=plain).status_code == 403
    assert client.patch("/users/victim", headers=plain, json={"disabled": True}).status_code == 403
    assert users.get("victim")["disabled"] is False  # nothing was disabled
    assert client.get("/users", headers=_auth("op", scopes=["agent_os:admin"])).status_code == 200


def test_users_api_stays_open_with_no_auth_at_all(tmp_path):
    """The request-time check must not close the no-auth OS: with no middleware at all the roster
    is open like every other route (the run's user_id is the only identity there is)."""
    from agno.db.sqlite import SqliteDb

    db = SqliteDb(db_file=str(tmp_path / "open.db"))
    app = AgentOS(id=OS_ID, agents=[Agent(id="a", name="A", db=db)], db=db, user_directory=True).get_app()
    assert TestClient(app).get("/users").status_code == 200


def test_users_api_still_manages_an_existing_user_whose_name_a_role_later_took():
    """The role-slug refusal guards a row about to be CREATED. A person who was in the directory
    before an admin defined a role with the same slug must stay manageable: disabling them is the
    revocation an admin reaches for, and refusing it would leave the token's grants effective."""
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())
    users.upsert("ops", email="ops@co")  # in the directory first
    roles.set_role_scopes("ops", ["agents:*:read"])  # a role takes the name afterwards
    client = TestClient(_os(roles, users).get_app())

    assert client.patch("/users/ops", headers=_auth("alice"), json={"disabled": True}).status_code == 200
    assert users.get("ops")["disabled"] is True
    assert client.get("/users/ops", headers=_auth("alice")).status_code == 200
    # creating a NEW row under a role's name stays refused, on POST and on create-by-PATCH
    assert client.post("/users", headers=_auth("alice"), json={"id": "admin"}).status_code == 422
    assert client.patch("/users/admin", headers=_auth("alice"), json={"disabled": True}).status_code == 422
    assert users.get("admin") is None


# ------------------------------------------------- ids that hold slashes, and odd ids
def _admin_client():
    """An OS with an admin (alice), a viewer role, and a persisted directory."""
    roles = _roles()
    roles.set_role_scopes("admin", ["agent_os:admin"])
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role("alice", "admin")
    users = UserDirectory(db_url=_db_url())
    return TestClient(_os(roles, users).get_app()), roles, users


def test_fixed_user_routes_stay_ahead_of_the_path_parameter():
    """The list, its query string and /users/metrics are not read as a user id."""
    client, _, users = _admin_client()
    admin = _auth("alice")
    for user in ("alice", "bob@example.com", "https://id.example/users/bob", "metrics/x"):
        users.upsert(user)

    listed = client.get("/users", headers=admin)
    assert listed.status_code == 200 and listed.json()["meta"]["total_count"] == 4
    paged = client.get("/users?limit=1&page=3&sort_by=id&sort_order=asc", headers=admin)
    assert paged.status_code == 200 and [u["id"] for u in paged.json()["data"]] == ["https://id.example/users/bob"]
    found = client.get("/users?search=id.example", headers=admin).json()
    assert [u["id"] for u in found["data"]] == ["https://id.example/users/bob"]
    # A trailing slash on the list is still the list.
    assert client.get("/users/", headers=admin).json()["meta"]["total_count"] == 4

    for path in ("/users/metrics", "/users/metrics/", "/users/metrics?starting_date=2026-01-01"):
        metrics = client.get(path, headers=admin)
        assert metrics.status_code == 200 and metrics.json()["total"] == 4, path
    # Below /users/metrics is a user id like any other.
    assert client.get("/users/metrics%2Fx", headers=admin).json()["id"] == "metrics/x"

    # Methods the routes do not serve are refused, not routed elsewhere.
    assert client.post("/users/bob%40example.com", headers=admin, json={"id": "x"}).status_code == 405
    assert client.patch("/users/", headers=admin, json={"name": "x"}).status_code == 405
    assert client.delete("/users/", headers=admin).status_code == 405
    assert users.count() == 4


def test_an_email_id_behaves_as_before():
    client, roles, users = _admin_client()
    admin = _auth("alice")
    users.upsert("bob@example.com", email="bob@example.com")

    for path in ("/users/bob%40example.com", "/users/bob@example.com", "/users/bob@example.com/"):
        assert client.get(path, headers=admin).json()["id"] == "bob@example.com", path
    assert client.patch("/users/bob%40example.com", headers=admin, json={"name": "Bob"}).json()["name"] == "Bob"
    role_path = "/authz/subjects/bob%40example.com/roles"
    assert client.post(role_path, headers=admin, json={"role": "viewer"}).json() == {
        "subject": "bob@example.com",
        "role": "viewer",
    }
    assert client.get(role_path, headers=admin).json()["role"] == "viewer"
    assert client.delete(f"{role_path}/viewer", headers=admin).json() == {"subject": "bob@example.com", "role": None}
    assert client.delete("/users/bob%40example.com", headers=admin).json() == {"id": "bob@example.com", "deleted": True}
    assert client.get("/users/bob%40example.com", headers=admin).status_code == 404


# Each id, with the ids a wrong reading of its path would land on.
_ODD_IDS = [
    ("https://id.example/users/bob/", ["https://id.example/users/bob", "https:/id.example/users/bob/"]),
    ("bob/", ["bob"]),
    ("/", ["", "//"]),
    ("bob/anything", ["bob", "anything"]),
    ("bob/roles", ["bob", "roles"]),
    ("a/../bob", ["bob", "a"]),
    ("a?b", ["a", "b"]),
    ("a#b", ["a", "b"]),
    ("a%b", ["a", "b"]),
    ("a b", ["a", "b"]),
    ("a+b", ["a b"]),
    ("metrics/", ["metrics"]),
]


@pytest.mark.parametrize("user_id, neighbours", _ODD_IDS)
def test_an_odd_id_reaches_its_own_record_and_no_other(user_id, neighbours):
    client, roles, users = _admin_client()
    admin = _auth("alice")
    neighbours = [n for n in neighbours if n]
    for neighbour in neighbours:
        users.upsert(neighbour, name="neighbour")
        roles.set_role(neighbour, "viewer")
    user_path = f"/users/{quote(user_id, safe='')}"
    role_path = f"/authz/subjects/{quote(user_id, safe='')}/roles"

    # Unknown yet: the handler answers for this id, and no neighbour's record comes back.
    missing = client.get(user_path, headers=admin)
    assert missing.status_code == 404 and missing.json()["detail"] == f"User {user_id!r} not found"

    created = client.patch(user_path, headers=admin, json={"name": "Odd"})
    assert created.status_code == 200, created.text
    assert created.json()["id"] == user_id
    assert client.get(user_path, headers=admin).json()["name"] == "Odd"

    assert client.get(role_path, headers=admin).json() == {"subject": user_id, "role": None}
    assert client.post(role_path, headers=admin, json={"role": "viewer"}).json() == {
        "subject": user_id,
        "role": "viewer",
    }
    assert client.delete(f"{role_path}/viewer", headers=admin).json() == {"subject": user_id, "role": None}

    # A non-admin is refused on every one of these paths.
    bob = _auth("mallory")
    assert client.get(user_path, headers=bob).status_code == 403
    assert client.patch(user_path, headers=bob, json={"name": "No"}).status_code == 403
    assert client.delete(user_path, headers=bob).status_code == 403
    assert client.post(role_path, headers=bob, json={"role": "admin"}).status_code == 403
    assert client.get(user_path).status_code == 401

    assert client.delete(user_path, headers=admin).json() == {"id": user_id, "deleted": True}
    assert users.get(user_id) is None
    for neighbour in neighbours:
        assert users.get(neighbour)["name"] == "neighbour", neighbour
        assert roles.roles_of(neighbour) == ["viewer"], neighbour


def test_subject_that_ends_in_roles():
    client, roles, _ = _admin_client()
    admin = _auth("alice")
    roles.set_role("x", "viewer")

    path = "/authz/subjects/x%2Froles/roles"
    assert client.get(path, headers=admin).json() == {"subject": "x/roles", "role": None}
    assert client.post(path, headers=admin, json={"role": "viewer"}).json() == {"subject": "x/roles", "role": "viewer"}
    assert client.delete(f"{path}/viewer", headers=admin).json() == {"subject": "x/roles", "role": None}
    assert roles.roles_of("x") == ["viewer"]


@pytest.mark.parametrize("role", ["roles/viewer", "a/b"])
def test_revoking_a_role_name_with_a_slash_names_no_role(role):
    """A role slug holds no slash. Sent encoded, its first part would read as the end of the
    subject, so the request is refused and no subject's role changes."""
    client, roles, _ = _admin_client()
    admin = _auth("alice")
    for subject in ("bob", "bob/roles", "bob/roles/a", "bob/roles/viewer"):
        roles.set_role(subject, "viewer")

    refused = client.delete(f"/authz/subjects/bob/roles/{quote(role, safe='')}", headers=admin)

    assert refused.status_code == 404, refused.text
    for subject in ("bob", "bob/roles", "bob/roles/a", "bob/roles/viewer"):
        assert roles.roles_of(subject) == ["viewer"], subject
    # The same subjects stay addressable when the request names them.
    assert client.delete("/authz/subjects/bob%2Froles/roles/viewer", headers=admin).json() == {
        "subject": "bob/roles",
        "role": None,
    }
    assert client.delete("/authz/subjects/bob/roles/viewer/", headers=admin).json() == {"subject": "bob", "role": None}


def test_an_empty_subject_holds_no_role_and_cannot_be_given_one():
    client, roles, _ = _admin_client()
    admin = _auth("alice")

    assert client.get("/authz/subjects//roles", headers=admin).json() == {"subject": "", "role": None}
    assert client.post("/authz/subjects//roles", headers=admin, json={"role": "viewer"}).status_code == 400
    assert roles.roles_of("") == []


def test_a_base_app_route_under_users_stays_ahead_of_the_path_parameter(tmp_path):
    """Routes on the app AgentOS is built on are matched first, so an application's own
    /users/<id>/... route is not read as a user id."""
    from fastapi import FastAPI

    from agno.db.sqlite import SqliteDb

    base = FastAPI()

    @base.get("/users/{user_id}/orders")
    async def orders(user_id: str) -> dict:
        return {"orders_of": user_id}

    db = SqliteDb(db_file=str(tmp_path / "base.db"))
    app = AgentOS(
        id=OS_ID, agents=[Agent(id="a", name="A", db=db)], db=db, user_directory=True, base_app=base
    ).get_app()
    client = TestClient(app)

    assert client.get("/users/bob/orders").json() == {"orders_of": "bob"}
    assert client.get("/users/bob/other").json()["detail"] == "User 'bob/other' not found"
