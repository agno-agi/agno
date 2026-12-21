"""AgentOS routes for sharing an agent session with other users."""

import asyncio
import tempfile
from pathlib import Path
from typing import Any, List, Optional

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware

from agno.db.base import AsyncBaseDb, SessionType
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb
from agno.db.sqlite.async_sqlite import AsyncSqliteDb
from agno.os.middleware.user_scope import assert_session_writable
from agno.os.routers.session.session import get_session_router
from agno.os.settings import AgnoAPISettings
from agno.run.agent import RunOutput
from agno.session import AgentSession
from agno.session.sharing import SHARING_KEY, aadd_session_member, ajoin_shared_session, session_members, share_session
from tests.unit.agent.test_session_sharing import gate


@pytest.fixture
def db():
    database = SqliteDb(db_file=str(Path(tempfile.mkdtemp()) / "sessions.db"))
    database.upsert_session(AgentSession(session_id="team", user_id="alice", agent_id="a1"))
    database.upsert_run(
        run=RunOutput(run_id="r1", session_id="team", user_id="alice", agent_id="a1", content="hi"),
        session_id="team",
        user_id="alice",
        run_index=0,
    )
    return database


def client(db, user: Optional[str]) -> TestClient:
    app = FastAPI()
    app.include_router(get_session_router({"default": [db]}, AgnoAPISettings()))

    class ScopedJWT(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            request.state.user_id = user
            request.state.user_isolation_enabled = True
            request.state.scopes = []
            return await call_next(request)

    if user is not None:
        app.add_middleware(ScopedJWT)
    return TestClient(app, raise_server_exceptions=False)


def share(db, user: Optional[str], members):
    return client(db, user).put("/sessions/team/sharing", json={"members": members})


def test_owner_shares_and_members_read(db):
    response = share(db, "alice", ["bob"])
    assert response.status_code == 200, response.text
    assert session_members(db.get_session(session_id="team", session_type=SessionType.AGENT)) == ["bob"]
    bob = client(db, "bob")
    assert bob.get("/sessions/team?type=agent").status_code == 200
    assert bob.get("/sessions/team/runs?type=agent").status_code == 200
    assert bob.get("/sessions/team/runs/r1?type=agent").status_code == 200
    assert client(db, "carol").get("/sessions/team?type=agent").status_code == 404


def test_only_owner_or_admin_changes_sharing(db):
    share(db, "alice", ["bob"])
    assert share(db, "bob", ["bob", "carol"]).status_code == 403
    assert share(db, "carol", ["carol"]).status_code == 404
    assert share(db, None, []).status_code == 200
    assert client(db, "bob").get("/sessions/team?type=agent").status_code == 404


def test_sharing_cannot_be_set_through_metadata(db):
    share(db, "alice", ["bob"])
    forged = {"metadata": {"tag": "x", SHARING_KEY: {"members": ["mallory"]}}}
    assert client(db, "alice").patch("/sessions/team?type=agent", json=forged).status_code == 200
    stored = db.get_session(session_id="team", session_type=SessionType.AGENT)
    assert stored.metadata["tag"] == "x"
    assert session_members(stored) == ["bob"]
    created = client(db, "mallory").post(
        "/sessions?type=agent", json={"session_id": "own", "metadata": {SHARING_KEY: {"members": ["eve"]}}}
    )
    assert created.status_code in (200, 201), created.text
    assert session_members(db.get_session(session_id="own", session_type=SessionType.AGENT)) == []


@pytest.mark.asyncio
async def test_run_guard_admits_members_only(db):
    share(db, "alice", ["bob"])
    await assert_session_writable(db, "team", "bob", session_type=SessionType.AGENT)
    with pytest.raises(HTTPException):
        await assert_session_writable(db, "team", "carol", session_type=SessionType.AGENT)


@pytest.mark.asyncio
async def test_chat_senders_join_the_thread_session(db):
    from agno.agent import Agent
    from agno.team import Team

    agent = Agent(id="a1", db=db)
    await ajoin_shared_session(agent, "team", "bob")
    await ajoin_shared_session(agent, "team", "alice")
    await ajoin_shared_session(Team(id="t1", members=[], db=db), "team", "carol")
    await ajoin_shared_session(agent, "missing", "dave")
    assert session_members(db.get_session(session_id="team", session_type=SessionType.AGENT)) == ["bob"]
    assert db.get_session(session_id="missing", session_type=SessionType.AGENT) is None


def test_unowned_session_cannot_be_claimed_through_sharing(db):
    db.upsert_session(AgentSession(session_id="anon", agent_id="a1"))
    response = client(db, "mallory").put("/sessions/anon/sharing", json={"members": ["eve"]})
    assert response.status_code == 404
    assert db.get_session(session_id="anon", session_type=SessionType.AGENT).user_id is None


def client_with(db, user: str, scopes, isolation: bool) -> TestClient:
    app = FastAPI()
    app.include_router(get_session_router({"default": [db]}, AgnoAPISettings()))

    class JWT(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            request.state.user_id = user
            request.state.user_isolation_enabled = isolation
            request.state.scopes = list(scopes)
            return await call_next(request)

    app.add_middleware(JWT)
    return TestClient(app, raise_server_exceptions=False)


def test_sharing_needs_real_admin_authority_when_isolation_is_off(db):
    # With auth on and isolation off every caller is unscoped; only the owner or an admin may reshare.
    mallory = client_with(db, "mallory", ["sessions:write"], isolation=False)
    assert mallory.put("/sessions/team/sharing", json={"members": ["mallory"]}).status_code == 404
    assert session_members(db.get_session(session_id="team", session_type=SessionType.AGENT)) == []
    alice = client_with(db, "alice", ["sessions:write"], isolation=False)
    assert alice.put("/sessions/team/sharing", json={"members": ["bob"]}).status_code == 200
    root = client_with(db, "root", ["agent_os:admin"], isolation=False)
    assert root.put("/sessions/team/sharing", json={"members": []}).status_code == 200
    assert session_members(db.get_session(session_id="team", session_type=SessionType.AGENT)) == []


def test_sharing_an_unowned_session_is_refused_for_trusted_callers_too(db):
    db.upsert_session(AgentSession(session_id="anon", agent_id="a1"))
    assert client(db, None).put("/sessions/anon/sharing", json={"members": ["eve"]}).status_code == 409
    assert db.get_session(session_id="anon", session_type=SessionType.AGENT).user_id is None


@pytest.fixture(params=["sqlite", "async-sqlite", "memory"])
def any_db(request, tmp_path):
    """An owned session on each database whose member updates are atomic."""
    if request.param == "memory":
        return InMemoryDb()
    cls = AsyncSqliteDb if request.param == "async-sqlite" else SqliteDb
    return cls(db_file=str(tmp_path / "sessions.db"))


async def _stored_members(db: Any) -> List[str]:
    if isinstance(db, AsyncBaseDb):
        return session_members(await db.get_session(session_id="team", session_type=SessionType.AGENT))
    return session_members(db.get_session(session_id="team", session_type=SessionType.AGENT))


@pytest.mark.asyncio
async def test_two_joins_that_read_before_either_writes_both_stay(any_db, monkeypatch):
    db = any_db
    session = AgentSession(session_id="team", user_id="alice", agent_id="a1")
    if isinstance(db, AsyncBaseDb):
        await db.upsert_session(session)

        async def carol_joins() -> None:
            await aadd_session_member(db, "team", "carol")
    else:
        db.upsert_session(session)

        def carol_joins() -> None:  # type: ignore[misc]
            # A sync database is read in a worker thread, which has no event loop of its own.
            asyncio.run(aadd_session_member(db, "team", "carol"))

    # Bob's join reads the member list, then Carol's whole join lands before Bob writes.
    fired = gate(monkeypatch, db, "get_session", carol_joins, after=True)
    await aadd_session_member(db, "team", "bob")
    raced = bool(fired)
    monkeypatch.undo()
    if not raced:
        # The join reads inside its own write: there is no earlier read to put Carol's join after.
        await aadd_session_member(db, "team", "carol")
    assert sorted(await _stored_members(db)) == ["bob", "carol"]


def test_a_patch_overlapping_an_unshare_does_not_restore_the_member(db, monkeypatch):
    share(db, "alice", ["bob"])
    fired = gate(monkeypatch, db, "get_session", lambda: share_session(db, "team", [], user_id="alice"), after=True)
    assert client(db, "alice").patch("/sessions/team?type=agent", json={"metadata": {"tag": "y"}}).status_code == 200
    assert fired
    stored = db.get_session(session_id="team", session_type=SessionType.AGENT)
    assert stored.metadata["tag"] == "y"
    assert session_members(stored) == []
    assert client(db, "bob").get("/sessions/team?type=agent").status_code == 404


def test_members_read_a_shared_sessions_compactions(db):
    db.upsert_compaction(
        {
            "compaction_id": "fold",
            "session_id": "team",
            "run_id": "r1",
            "user_id": "alice",
            "first_kept_message_id": "m-2",
            "summary": "summary",
            "archived_messages": "transcript",
            "messages_compacted": 2,
            "tokens_before": 100,
            "tokens_after": 10,
            "created_at": 100,
        }
    )
    share(db, "alice", ["bob"])
    response = client(db, "bob").get("/sessions/team/compactions?type=agent")
    assert response.status_code == 200, response.text
    assert [compaction["id"] for compaction in response.json()] == ["fold"]
    assert client(db, "carol").get("/sessions/team/compactions?type=agent").status_code == 404


@pytest.mark.asyncio
async def test_members_read_a_shared_session_on_in_memory_sqlite():
    # Every thread gets its own empty in-memory database: the routes must read on the event loop's thread.
    db = SqliteDb(db_url="sqlite:///:memory:")
    db.upsert_session(AgentSession(session_id="team", user_id="alice", agent_id="a1"))
    db.upsert_run(
        run=RunOutput(run_id="r1", session_id="team", user_id="alice", agent_id="a1", content="hi"),
        session_id="team",
        user_id="alice",
        run_index=0,
    )

    async def call(user: str, method: str, path: str, **kwargs: Any) -> int:
        app = FastAPI()
        app.include_router(get_session_router({"default": [db]}, AgnoAPISettings()))

        class ScopedJWT(BaseHTTPMiddleware):
            async def dispatch(self, request, call_next):
                request.state.user_id = user
                request.state.user_isolation_enabled = True
                request.state.scopes = []
                return await call_next(request)

        app.add_middleware(ScopedJWT)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            return (await http.request(method, path, **kwargs)).status_code

    assert await call("alice", "PUT", "/sessions/team/sharing", json={"members": ["bob"]}) == 200
    assert await call("bob", "GET", "/sessions/team?type=agent") == 200
    # The runs listing reads through the sessions service, which has its own thread hop; a member gets
    # what the owner gets.
    runs = "/sessions/team/runs?type=agent"
    assert await call("bob", "GET", runs) == await call("alice", "GET", runs)


@pytest.mark.asyncio
async def test_member_lookup_reads_a_sync_database_off_the_event_loop(db, monkeypatch):
    from agno.os.routers.session import session as session_module

    offloaded = []

    async def record(func, *args, **kwargs):
        offloaded.append(kwargs.get("runs_limit"))
        return func(*args, **kwargs)

    share(db, "alice", ["bob"])
    monkeypatch.setattr(asyncio, "to_thread", record)
    assert await session_module._member_read_scope(db, "team", SessionType.AGENT, "bob") is None
    assert offloaded == [1], "one bounded row read, in the thread pool"
