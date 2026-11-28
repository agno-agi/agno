"""The compaction route's contract: a decline is a 200 with a status, a missing session is a 404."""

import tempfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.agents.langgraph import LangGraphAgent
from agno.compaction import Compaction
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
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


def _coding_agent_client(agent) -> TestClient:
    if isinstance(agent.db, SqliteDb):
        agent.db.upsert_session(AgentSession(session_id="s1", agent_id=agent.id, runs=[]))
    app = FastAPI()
    app.include_router(get_agent_router(AgentOS(agents=[agent], telemetry=False)))
    return TestClient(app, raise_server_exceptions=False)


def _db() -> SqliteDb:
    return SqliteDb(db_file=str(Path(tempfile.mkdtemp()) / "compaction.db"))


def _sandboxed() -> dict:
    """What a sandboxed agent is built with. It requires Postgres; nothing is listening at this address,
    and the route must answer without reading the conversation, which lives in the sandbox."""
    return {
        "db": PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:1/ai"),
        "sandbox": DockerSandbox("agno-sandbox:agent", network="isolated"),
    }


@pytest.mark.parametrize(
    "build",
    [
        lambda: ClaudeAgent(id="claude-1", name="Claude 1", db=_db()),
        lambda: ClaudeAgent(id="claude-1", name="Claude 1", **_sandboxed()),
        lambda: CodexAgent(id="codex-1", name="Codex 1", db=_db()),
        lambda: CodexAgent(id="codex-1", name="Codex 1", **_sandboxed()),
    ],
    ids=["claude", "claude-sandboxed", "codex", "codex-sandboxed"],
)
def test_a_coding_agent_says_why_it_cannot_be_compacted(build):
    """A coding agent keeps its conversation in its own session, so the route answers with a reason
    in its usual shape. It must not fail, and must not touch the agent's own conversation."""
    agent = build()

    response = _coding_agent_client(agent).post(f"/agents/{agent.id}/sessions/s1/compact")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"status", "message", "compacted", "record", "metrics"}
    assert body["status"] == "not_supported"
    assert body["compacted"] is False
    assert body["record"] is None
    assert body["message"] == (
        f"{agent.name} keeps its conversation in its own session and compacts it itself, "
        "so there is nothing to compact from AgentOS."
    )


def test_another_external_agent_is_told_it_cannot_be_compacted():
    """A LangGraph agent replays the history Agno stores, so the answer must not say its
    conversation is kept somewhere else. It says only that AgentOS cannot compact it."""
    agent = LangGraphAgent(id="graph-1", name="Graph 1", graph=object(), db=_db())

    response = _coding_agent_client(agent).post("/agents/graph-1/sessions/s1/compact")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "not_supported"
    assert body["compacted"] is False
    assert body["message"] == "Graph 1 cannot be compacted from AgentOS."


def test_a_codex_agent_is_not_compacted_by_the_route(monkeypatch):
    """The route reports not_supported, so it must not also compact the Codex conversation behind it."""
    called = []

    async def record(self, *args, **kwargs):
        called.append(args)
        return True

    monkeypatch.setattr(CodexAgent, "acompact", record)
    agent = CodexAgent(id="codex-1", name="Codex 1", db=_db())

    assert _coding_agent_client(agent).post("/agents/codex-1/sessions/s1/compact").status_code == 200
    assert called == []


def test_an_agent_is_still_compacted_by_its_own_compact(monkeypatch):
    """An ordinary Agent's compact is what the route returns, unchanged."""
    from agno.compaction import CompactionResult, CompactionStatus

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
