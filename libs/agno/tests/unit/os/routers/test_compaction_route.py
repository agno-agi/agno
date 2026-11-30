"""The compaction route's contract: a decline is a 200 with a status, a missing session is a 404."""

import asyncio
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.agents.langgraph import LangGraphAgent
from agno.compaction import Compaction, CompactionRecord, CompactionResult, CompactionStatus
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.exceptions import AgentBusyError, SessionBusyError
from agno.os import AgentOS
from agno.os.routers.agents.router import get_agent_router
from agno.sandbox.docker import DockerSandbox
from agno.session import AgentSession


def _client(authorization: bool = False) -> TestClient:
    db = SqliteDb(db_file=str(Path(tempfile.mkdtemp()) / "compaction.db"))
    db.upsert_session(AgentSession(session_id="s1", agent_id="a1", runs=[]))
    db.upsert_session(AgentSession(session_id="s2", agent_id="a2", runs=[]))
    agents = [Agent(id=agent_id, db=db, compaction=Compaction()) for agent_id in ("a1", "a2")]
    app = FastAPI()
    if authorization:

        @app.middleware("http")
        async def enable_authorization(request, call_next):
            request.state.authorization_enabled = True
            return await call_next(request)

    app.include_router(get_agent_router(AgentOS(agents=agents)))
    return TestClient(app)


@pytest.fixture
def client() -> TestClient:
    return _client()


def test_route_is_registered():
    db = SqliteDb(db_file=str(Path(tempfile.mkdtemp()) / "compaction.db"))
    agent_os = AgentOS(agents=[Agent(id="a1", db=db, compaction=Compaction())])

    paths = {(route.path, tuple(sorted(route.methods))) for route in get_agent_router(agent_os).routes}

    assert ("/agents/{agent_id}/sessions/{session_id}/compact", ("POST",)) in paths


def test_decline_is_a_200_with_a_reason(client: TestClient):
    """Declining to fold is a normal outcome, so a UI must not have to treat it as an error.

    Raising would make "folding would not help here" indistinguishable from a failure.
    """
    response = client.post("/agents/a1/sessions/s1/compact")

    assert response.status_code == 200
    body = response.json()
    assert body["compacted"] is False
    assert body["status"] == "no_history"
    assert body["message"]  # always something displayable
    assert body["record"] is None


def test_unknown_session_is_a_404(client: TestClient):
    """A session that does not exist is a 404, as on the other session routes - not no_history,
    which would read as "exists, nothing to fold yet"."""
    response = client.post("/agents/a1/sessions/does-not-exist/compact")

    assert response.status_code == 404


def test_another_agents_session_is_a_404(monkeypatch):
    """The resource gate authorised a1, so a1's route must not fold a2's session."""

    async def may_run_a1_only(request, resource_id, resource_type, action):
        return resource_id == "a1"

    monkeypatch.setattr("agno.os.auth.acheck_resource_access", may_run_a1_only)
    client = _client(authorization=True)

    assert client.post("/agents/a1/sessions/s1/compact").status_code == 200
    response = client.post("/agents/a1/sessions/s2/compact")

    assert response.status_code == 404


def test_unknown_agent_is_a_404(client: TestClient):
    """A missing agent IS an error - it means the caller asked for something that does not exist."""
    response = client.post("/agents/nope/sessions/s1/compact")

    assert response.status_code == 404


def test_response_shape_is_stable(client: TestClient):
    """These keys are the contract the FE renders; adding is safe, renaming is not."""
    body = client.post("/agents/a1/sessions/s1/compact").json()

    assert set(body) == {"status", "message", "compacted", "record", "metrics"}


def _external_agent_client(agent) -> TestClient:
    app = FastAPI()
    app.include_router(get_agent_router(AgentOS(agents=[agent], telemetry=False)))
    return TestClient(app)


@pytest.fixture
def stored_session(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "compaction.db"))
    db.upsert_session(AgentSession(session_id="s1", agent_id="external", user_id="owner", runs=[]))
    return db


@pytest.mark.parametrize(
    "adapter,sandboxed", [(ClaudeAgent, False), (ClaudeAgent, True), (CodexAgent, True), (LangGraphAgent, False)]
)
def test_unsupported_adapter_checks_the_scoped_session(adapter, sandboxed, stored_session, monkeypatch):
    kwargs = {"db": stored_session}
    if sandboxed:
        # The sandbox requires a Postgres configuration. Serve its session reads from the test database.
        db = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai")
        monkeypatch.setattr(db, "get_session", stored_session.get_session)
        kwargs.update(db=db, sandbox=DockerSandbox("agno-sandbox:agent", network="isolated"))
    if adapter is LangGraphAgent:
        kwargs["graph"] = object()
    agent = adapter(id="external", **kwargs)
    assert not agent.supports_on_demand_compaction
    assert agent.compact_session("s1").status == CompactionStatus.NOT_SUPPORTED
    compact = AsyncMock()
    monkeypatch.setattr(CodexAgent, "acompact", compact)
    client = _external_agent_client(agent)
    path = "/agents/external/sessions"
    response = client.post(f"{path}/s1/compact", params={"user_id": "owner"})

    assert response.status_code == 200
    assert response.json() == {
        "status": "not_supported",
        "compacted": False,
        "message": "On-demand compaction is unavailable for this agent in AgentOS.",
        "record": None,
        "metrics": None,
    }
    assert client.post(f"{path}/deleted/compact").status_code == 404
    assert client.post(f"{path}/s1/compact", params={"user_id": "other"}).status_code == 404
    compact.assert_not_awaited()


def test_remote_agent_declines_without_a_local_session():
    from agno.agent.remote import RemoteAgent

    agent = RemoteAgent(base_url="http://unused.invalid", agent_id="external")
    response = _external_agent_client(agent).post("/agents/external/sessions/s1/compact")
    assert response.status_code == 200
    assert response.json()["status"] == "not_supported"


def test_host_codex_compaction_returns_the_adapter_result(stored_session, monkeypatch):
    agent = CodexAgent(id="external", db=stored_session)
    assert agent.supports_on_demand_compaction
    folded = CompactionResult(
        status=CompactionStatus.COMPACTED,
        message="Compacted the Codex conversation.",
        record=CompactionRecord(messages_compacted=0, summary="", id="c1", owner_id="external"),
    )
    compact = AsyncMock(return_value=folded)
    monkeypatch.setattr(CodexAgent, "acompact_session", compact)
    client = _external_agent_client(agent)
    path = "/agents/external/sessions/s1/compact"

    assert client.post(path, params={"user_id": "other"}).status_code == 404
    compact.assert_not_awaited()
    response = client.post(path, params={"user_id": "owner"})

    compact.assert_awaited_once_with(session_id="s1", user_id="owner")
    assert response.status_code == 200
    assert response.json() == folded.to_dict()


@pytest.mark.parametrize(
    "error,status,error_id",
    [
        (TimeoutError(), 504, None),
        (asyncio.TimeoutError(), 504, None),
        (SessionBusyError("A run is active."), 409, "session_busy"),
        (AgentBusyError("Codex is busy."), 409, "agent_busy"),
    ],
)
def test_host_codex_compaction_errors(error, status, error_id, stored_session, monkeypatch):
    agent = CodexAgent(id="external", db=stored_session)
    monkeypatch.setattr(CodexAgent, "acompact_session", AsyncMock(side_effect=error))
    app = AgentOS(agents=[agent], telemetry=False).get_app()

    response = TestClient(app).post("/agents/external/sessions/s1/compact")

    assert response.status_code == status
    assert response.json().get("error_id") == error_id


def test_an_agent_is_still_compacted_by_its_own_compact(monkeypatch):
    """An ordinary Agent's compact is what the route returns, unchanged."""
    seen = {}

    async def compacted(self, session_id=None, user_id=None):
        seen["session_id"] = session_id
        return CompactionResult(status=CompactionStatus.COMPACTED, message="Compacted 18 messages.")

    monkeypatch.setattr(Agent, "acompact", compacted)

    body = _client().post("/agents/a1/sessions/s1/compact").json()

    assert seen == {"session_id": "s1"}
    assert body == {
        "status": "compacted",
        "message": "Compacted 18 messages.",
        "compacted": True,
        "record": None,
        "metrics": None,
    }
