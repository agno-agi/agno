"""Default-role-on-provision.

When a user is auto-provisioned (JIT) under managed roles, they are granted the default
role so they land usable rather than inert. Single-role model (a subject holds one role):
the default is the role flagged ``is_default`` in the role store (``define_role(...,
default=True)`` or ``UserDirectory(default_role=...)``), nothing else. If none is flagged the
user gets no role and nothing is logged: it is a setup that works, and their token scopes still
count. These exercise the shared choke-point helper
(``provision_user_with_default_role``) and the role-store plumbing it relies on.
"""

import os
import tempfile

import pytest

pytest.importorskip("sqlalchemy")  # managed roles persist/enforce via the native engine + SQLAlchemy

from agno.os.auth import aprovision_user_with_default_role, provision_user_with_default_role  # noqa: E402
from agno.os.authz import Authorization  # noqa: E402
from agno.os.authz.user_directory import UserDirectory  # noqa: E402


def _db_url() -> str:
    fd, path = tempfile.mkstemp(suffix=".authz.db")
    os.close(fd)
    return f"sqlite:///{path}"


def _roles() -> Authorization:
    return Authorization(db_url=_db_url())


def _users() -> UserDirectory:
    return UserDirectory(db_url=_db_url())


# ------------------------------------------------ role store: default_role + uniqueness
def test_default_role_returns_the_flagged_role():
    roles = _roles()
    roles.set_role_scopes("member", ["agents:*:read"], is_default=True)
    roles.set_role_scopes("admin", ["agent_os:admin"])
    assert roles.default_role() == "member"


def test_default_role_is_none_when_nothing_flagged():
    roles = _roles()
    roles.set_role_scopes("member", ["agents:*:read"])
    assert roles.default_role() is None


def test_is_default_is_unique_setting_a_new_default_clears_the_old():
    """Single-default model: only one role may carry is_default, so default_role() is
    unambiguous. Flagging a second role clears the first."""
    roles = _roles()
    roles.set_role_scopes("member", ["agents:*:read"], is_default=True)
    roles.set_role_scopes("staff", ["agents:*:read"], is_default=True)
    assert roles.default_role() == "staff"
    flags = {r["slug"]: r["is_default"] for r in roles._list_roles_detailed()}
    assert flags["staff"] is True
    assert flags["member"] is False


# ------------------------------------------------ provision_user_with_default_role
def test_new_user_gets_the_is_default_role():
    roles, users = _roles(), _users()
    roles.set_role_scopes("member", ["agents:*:read"], is_default=True)
    user = provision_user_with_default_role(users, roles, "alice", {"email": "a@co", "name": "A"})
    assert user["email"] == "a@co"
    assert roles.roles_of("alice") == ["member"]


def test_existing_user_is_not_regranted_on_later_login():
    """The grant is materialised only on first creation: a later login never re-writes an
    assignment (``roles_of`` stays empty after an admin unassigns). Note the subject is not
    "locked out" by this -- with an ``is_default`` role it falls back to the default's permissions
    at decision time (see test_subject_with_no_role_is_treated_as_the_default_role). ``disabled``,
    not zero roles, is the lockout."""
    roles, users = _roles(), _users()
    roles.set_role_scopes("member", ["agents:*:read"], is_default=True)
    # first login: provisioned + granted the default role
    provision_user_with_default_role(users, roles, "carol", {"email": "c@co"})
    assert roles.roles_of("carol") == ["member"]
    # admin revokes; a subsequent login must NOT silently re-materialise the assignment
    roles.unassign("carol", "member")
    provision_user_with_default_role(users, roles, "carol", {"email": "c@co"})
    assert roles.roles_of("carol") == []


def test_no_default_leaves_user_without_a_role_and_logs_nothing(monkeypatch):
    roles, users = _roles(), _users()
    roles.set_role_scopes("member", ["agents:*:read"])  # exists, but not flagged default
    warnings: list[str] = []
    monkeypatch.setattr("agno.os.auth.log_warning", lambda msg: warnings.append(msg))
    provision_user_with_default_role(users, roles, "dave", {"email": "d@co"})
    # user exists (provisioned) and holds no role until an admin assigns one
    assert users.get("dave") is not None
    assert roles.roles_of("dave") == []
    assert warnings == []


def test_no_role_store_is_a_noop_no_grant_no_warn(monkeypatch):
    """Under the scope plane (no role store) roles do not apply: provision only, no grant,
    no warning."""
    users = _users()
    warnings: list[str] = []
    monkeypatch.setattr("agno.os.auth.log_warning", lambda msg: warnings.append(msg))
    user = provision_user_with_default_role(users, None, "erin", {"email": "e@co"})
    assert user["email"] == "e@co"
    assert users.get("erin") is not None
    assert warnings == []


# ------------------------------------------------ no role == default role (decision-time fallback)
def test_no_role_default_applies_only_to_a_known_directory_user(tmp_path):
    """ "no role is equivalent to default role" -- but ONLY for a known directory user. A provisioned
    user with no assigned role gets the default (``is_default``) role's permissions at DECISION time
    (never inert); an arbitrary authenticated ``sub`` that was never provisioned stays DENIED, so a
    permissive default is not a floor for every valid token. Nothing is written (``roles_of`` empty);
    ``disabled`` (not zero roles) remains the lockout. Requires the directory to share the store db."""
    from agno.os.authz.user_directory import UserDirectory

    url = f"sqlite:///{tmp_path}/authz.db"
    roles = Authorization(db_url=url)
    roles.set_role_scopes("viewer", ["agents:*:read"], is_default=True)
    roles.set_role_scopes("admin", ["agent_os:admin"])
    users = UserDirectory(db_url=url)  # same db as the role store's engine
    users.upsert("known", name="Known")  # a directory user with NO assigned role
    engine = roles._store()._engine

    # known directory user, no role -> gets the default 'viewer', denied what it doesn't grant
    assert roles.roles_of("known") == []
    assert engine.check_scope("agents:x:read", subject="known") is True
    assert engine.check_scope("agent_os:admin", subject="known") is False
    # an UNKNOWN sub (a valid token never provisioned) -> denied, NOT handed the default
    assert engine.check_scope("agents:x:read", subject="stranger") is False
    assert roles.roles_of("known") == []  # decision-time only, nothing written


@pytest.mark.parametrize("subject", ["__oauth__:client-1", "sa:bot", "__scheduler__"])
async def test_a_reserved_principal_in_the_directory_never_gets_the_default_role(tmp_path, subject):
    """The MCP identity bridge provisions a built-in OAuth client (``__oauth__:<id>``) into the
    directory, but a reserved server principal cannot hold a role, so the no-role default must not
    reach it either -- on the sync and the async resolution."""
    from agno.os.authz import Authorization
    from agno.os.authz.user_directory import UserDirectory

    url = f"sqlite:///{tmp_path}/authz.db"
    roles = Authorization(db_url=url)
    roles.set_role_scopes("viewer", ["agents:*:read"], is_default=True)
    users = UserDirectory(db_url=url)
    users.upsert(subject)
    users.upsert("known")
    engine = roles._store()._engine

    assert engine.check_scope("agents:x:read", subject=subject) is False
    assert await engine.acheck_scope("agents:x:read", subject=subject) is False
    assert engine.check_scope("agents:x:read", subject="known") is True
    assert await engine.acheck_scope("agents:x:read", subject="known") is True


def test_no_default_role_means_a_roleless_directory_user_is_denied(tmp_path):
    """With no ``is_default`` role, even a known directory user with no role is denied -- the
    fallback never invents access where no default was chosen."""
    from agno.os.authz.user_directory import UserDirectory

    url = f"sqlite:///{tmp_path}/authz.db"
    roles = Authorization(db_url=url)
    roles.set_role_scopes("viewer", ["agents:*:read"])  # exists, but NOT flagged default
    UserDirectory(db_url=url).upsert("known")
    assert roles._store()._engine.check_scope("agents:x:read", subject="known") is False


def test_an_explicit_role_wins_over_the_default_fallback():
    """A subject WITH a role uses it, not the default: the fallback only fills the gap for a subject
    that has no role of its own."""
    roles = _roles()
    roles.set_role_scopes("viewer", ["agents:*:read"], is_default=True)
    roles.set_role_scopes("editor", ["agents:*:write"])
    roles.set_role("bob", "editor")  # bob has a real role
    engine = roles._store()._engine
    assert engine.check_scope("agents:x:write", subject="bob") is True  # editor grants write
    assert engine.check_scope("agents:x:read", subject="bob") is False  # editor is not the default viewer


def test_a_role_slug_is_never_provisioned_as_a_user():
    """Subjects and roles share one namespace. Provisioning a token whose sub is a role slug created a
    directory row named after the role and, before the store refused it, granted the role the default
    role as an inheritance edge. Now: no row, no grant, None returned (the caller falls back to the
    directory read, and the request stays denied by the collision guard)."""
    import asyncio

    roles, users = _roles(), _users()
    roles.set_role_scopes("viewer", ["agents:*:read"])
    roles.set_role_scopes("member", ["agents:*:run"], is_default=True)
    roles.assign("vic", "viewer")

    assert provision_user_with_default_role(users, roles, "viewer", {"email": "v@co"}) is None
    assert users.get("viewer") is None
    assert roles.roles_of("viewer") == []
    assert roles._store()._engine.check_scope("agents:run", subject="vic") is False  # no inheritance edge

    assert asyncio.run(aprovision_user_with_default_role(users, roles, "member", {})) is None
    assert users.get("member") is None

    assert provision_user_with_default_role(users, roles, "newbie", {}) is not None  # people still provision


def test_an_existing_directory_user_keeps_its_row_when_a_role_later_takes_its_name():
    """The role-slug refusal is for rows about to be CREATED. A person who was in the directory
    before an admin defined a role with the same slug must still get their row back on every
    request, or the middleware reads None as 'not disabled' and a disabled user slips past the
    revocation check."""
    roles, users = _roles(), _users()
    users.upsert("ops", email="ops@co")
    users.set_disabled("ops", True, actor="admin")
    roles.set_role_scopes("ops", ["agents:*:read"])  # a role now shares the name

    row = provision_user_with_default_role(users, roles, "ops", {})
    assert row is not None and row["disabled"] is True
    assert roles.roles_of("ops") == []  # and nothing was granted


def test_provisioning_an_existing_user_does_not_read_the_role_list(monkeypatch):
    """Provisioning runs on every authenticated request; the role-slug check only matters when a
    row is about to be created, so an existing user must not pay a role-store read for it."""
    roles, users = _roles(), _users()
    roles.set_role_scopes("viewer", ["agents:*:read"])
    users.upsert("bob", email="bob@co")
    calls = {"n": 0}
    real = roles.list_roles

    def counting():
        calls["n"] += 1
        return real()

    monkeypatch.setattr(roles, "list_roles", counting)
    assert provision_user_with_default_role(users, roles, "bob", {}) is not None
    assert calls["n"] == 0
    assert provision_user_with_default_role(users, roles, "newbie", {}) is not None  # a create still checks
    assert calls["n"] == 1
