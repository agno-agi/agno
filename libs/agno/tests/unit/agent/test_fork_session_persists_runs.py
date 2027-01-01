"""Regression tests for reviewer comment #17 on PR #8350.

Under v3 storage, ``save_session()`` no longer writes runs — the whole point
of the denormalization is that runs live in ``agno_runs``, not in the
sessions blob. But ``fork_session_dispatch`` still only called
``save_session(new_session)``, so the forked session's inherited history
never made it into the runs table. The user saw an empty session.

These tests reproduce the loss (with SQLite as a real DB so the split-write
semantics kick in end-to-end) for both sync and async agent variants, plus
the sync + async team variants. Each asserts:

1. ``db.get_session(new_id)`` returns the forked runs.
2. ``db.get_runs(session_id=new_id)`` returns rows in the runs table
   (the raw persistence check — separate from the merge path).
"""

from __future__ import annotations

import tempfile
from typing import List

import pytest

from agno.agent._run import (
    afork_session_dispatch as agent_afork,
)
from agno.agent._run import (
    fork_session_dispatch as agent_fork,
)
from agno.agent.agent import Agent
from agno.db.sqlite.sqlite import SqliteDb
from agno.exceptions import RunNotFoundError
from agno.models.message import Message
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.session.agent import AgentSession
from agno.session.summary import SessionSummary
from agno.session.team import TeamSession
from agno.team._run import (
    afork_session_dispatch as team_afork,
)
from agno.team._run import (
    fork_session_dispatch as team_fork,
)
from agno.team.team import Team


def _make_sqlite() -> SqliteDb:
    tmp = tempfile.mkdtemp()
    return SqliteDb(
        db_file=f"{tmp}/fork_test.db",
        session_table="s",
        memory_table="m",
        metrics_table="mt",
        eval_table="e",
        knowledge_table="k",
    )


def _agent_run(run_id: str, content: str) -> RunOutput:
    return RunOutput(
        run_id=run_id,
        agent_id="a1",
        session_id="src",
        status=RunStatus.completed,
        content=content,
        messages=[
            Message(role="user", content=f"q-{content}"),
            Message(role="assistant", content=f"a-{content}"),
        ],
    )


def _team_run(run_id: str, content: str) -> TeamRunOutput:
    return TeamRunOutput(
        run_id=run_id,
        team_id="t1",
        session_id="src",
        status=RunStatus.completed,
        content=content,
        messages=[Message(role="assistant", content=content)],
    )


def _seed_agent_source(db: SqliteDb, run_ids: List[str]) -> AgentSession:
    src = AgentSession(session_id="src", agent_id="a1", user_id="u1")
    for rid in run_ids:
        src.upsert_run(_agent_run(rid, content=rid))
    db.upsert_session(src)
    for r in src.runs or []:
        db.upsert_run(run=r, session_id="src", user_id="u1")
    return src


def _seed_team_source(db: SqliteDb, run_ids: List[str]) -> TeamSession:
    src = TeamSession(session_id="src", team_id="t1", user_id="u1")
    for rid in run_ids:
        src.upsert_run(_team_run(rid, content=rid))
    db.upsert_session(src)
    for r in src.runs or []:
        db.upsert_run(run=r, session_id="src", user_id="u1")
    return src


def _agno_runs_count(db: SqliteDb, session_id: str) -> int:
    result = db.get_runs(session_id=session_id, deserialize=False)
    if isinstance(result, tuple):
        _, total = result
        return total
    return len(result)  # pragma: no cover — defensive


# ---------------------------------------------------------------------------
# Agent — sync
# ---------------------------------------------------------------------------


class TestAgentForkSessionPersistsRuns:
    def test_sync_fork_writes_all_runs_to_runs_table(self):
        db = _make_sqlite()
        _seed_agent_source(db, ["r1", "r2", "r3"])

        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()

        new_sid = agent_fork(agent, source_session_id="src", user_id="u1")

        # 1. Every run made it into agno_runs (was 0 before the fix)
        assert _agno_runs_count(db, new_sid) == 3, (
            "fork must persist each inherited run to the runs table — "
            "save_session alone no longer writes runs under v3 storage"
        )

        # 2. get_session round-trips the runs (which is what a user actually sees)
        forked = db.get_session(session_id=new_sid, deserialize=False)
        assert forked is not None
        assert len(forked.get("runs") or []) == 3

    def test_sync_fork_preserves_run_content_and_order(self):
        db = _make_sqlite()
        _seed_agent_source(db, ["r1", "r2", "r3"])

        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()
        new_sid = agent_fork(agent, source_session_id="src", user_id="u1")

        rows, _ = db.get_runs(session_id=new_sid, deserialize=False)
        rows_sorted = sorted(rows, key=lambda r: r["run_index"])
        assert [r["run_index"] for r in rows_sorted] == [0, 1, 2]
        # Content survives the fork
        contents = [r.get("run_data", {}).get("content") for r in rows_sorted]
        assert contents == ["r1", "r2", "r3"]

    def test_sync_fork_assigns_fresh_run_ids(self):
        db = _make_sqlite()
        _seed_agent_source(db, ["r1", "r2"])
        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()

        new_sid = agent_fork(agent, source_session_id="src", user_id="u1")

        rows, _ = db.get_runs(session_id=new_sid, deserialize=False)
        new_ids = {r["run_id"] for r in rows}
        # None of the new run_ids collide with the source's
        assert new_ids.isdisjoint({"r1", "r2"})
        assert len(new_ids) == 2


# ---------------------------------------------------------------------------
# Agent — async
# ---------------------------------------------------------------------------


class TestAgentAforkSessionPersistsRuns:
    @pytest.mark.asyncio
    async def test_async_fork_writes_all_runs_to_runs_table(self):
        db = _make_sqlite()
        _seed_agent_source(db, ["r1", "r2"])

        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()
        new_sid = await agent_afork(agent, source_session_id="src", user_id="u1")

        assert _agno_runs_count(db, new_sid) == 2


# ---------------------------------------------------------------------------
# Team — sync
# ---------------------------------------------------------------------------


class TestTeamForkSessionPersistsRuns:
    def test_sync_team_fork_writes_all_runs_to_runs_table(self):
        db = _make_sqlite()
        _seed_team_source(db, ["r1", "r2", "r3"])

        team = Team(id="t1", members=[], db=db, session_id="src", user_id="u1")
        team.initialize_team()
        new_sid = team_fork(team, source_session_id="src", user_id="u1")

        assert _agno_runs_count(db, new_sid) == 3, "team fork must persist each inherited run to the runs table"
        forked = db.get_session(session_id=new_sid, deserialize=False)
        assert forked is not None
        assert len(forked.get("runs") or []) == 3


# ---------------------------------------------------------------------------
# Team — async
# ---------------------------------------------------------------------------


class TestTeamAforkSessionPersistsRuns:
    @pytest.mark.asyncio
    async def test_async_team_fork_writes_all_runs_to_runs_table(self):
        db = _make_sqlite()
        _seed_team_source(db, ["r1", "r2"])

        team = Team(id="t1", members=[], db=db, session_id="src", user_id="u1")
        team.initialize_team()
        new_sid = await team_afork(team, source_session_id="src", user_id="u1")

        assert _agno_runs_count(db, new_sid) == 2


class TestForkEmptySourceStillRejects:
    """Sanity check the pre-existing guard still fires — a source with no runs
    can't be forked, regardless of our persistence changes."""

    def test_agent_fork_raises_on_source_without_runs(self):
        db = _make_sqlite()
        # Session exists but has no runs
        db.upsert_session(AgentSession(session_id="src", agent_id="a1", user_id="u1"))

        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()
        with pytest.raises(ValueError, match="no runs"):
            agent_fork(agent, source_session_id="src", user_id="u1")


class TestForkSessionUntilRunId:
    """Partial session branching via ``until_run_id`` across Agent, Team, and HTTP routers."""

    def test_agent_sync_fork_truncates_runs_clears_summary_and_restores_state(self):
        db = _make_sqlite()
        r1 = _agent_run("r1", "step-1")
        r1.session_state = {"step": 1}
        r2 = _agent_run("r2", "step-2")
        r2.session_state = {"step": 2}
        r3 = _agent_run("r3", "step-3")
        r3.session_state = {"step": 3}

        src = AgentSession(
            session_id="src",
            agent_id="a1",
            user_id="u1",
            session_data={"session_state": {"step": 3}},
            summary=SessionSummary(summary="Covers steps 1 through 3"),
        )
        for item in (r1, r2, r3):
            src.upsert_run(item)
        db.upsert_session(src)
        for stored_run in src.runs or []:
            db.upsert_run(run=stored_run, session_id="src", user_id="u1")

        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()

        new_sid = agent.fork_session(source_session_id="src", user_id="u1", until_run_id="r2")

        assert _agno_runs_count(db, new_sid) == 2
        rows, _ = db.get_runs(session_id=new_sid, deserialize=False)
        assert isinstance(rows, list)
        rows_sorted = sorted(rows, key=lambda r: r["run_index"])
        assert [r["run_index"] for r in rows_sorted] == [0, 1]
        assert [r.get("run_data", {}).get("content") for r in rows_sorted] == ["step-1", "step-2"]

        forked = db.get_session(session_id=new_sid, deserialize=False)
        assert isinstance(forked, dict)
        assert forked["session_data"]["forked_from_session_id"] == "src"
        assert forked["session_data"]["forked_from_run_id"] == "r2"
        assert forked["session_data"]["session_state"] == {"step": 2}
        assert forked["summary"] is None

        # Source session remains untouched
        original = db.get_session(session_id="src", deserialize=False)
        assert isinstance(original, dict)
        assert len(original.get("runs") or []) == 3
        assert original["session_data"]["session_state"] == {"step": 3}
        assert original["summary"] is not None

        # A subsequent full-session re-fork clears stale forked_from_run_id
        refork_sid = agent.fork_session(source_session_id=new_sid, user_id="u1")
        reforked = db.get_session(session_id=refork_sid, deserialize=False)
        assert isinstance(reforked, dict)
        assert reforked["session_data"]["forked_from_session_id"] == new_sid
        assert "forked_from_run_id" not in reforked["session_data"]

    @pytest.mark.asyncio
    async def test_agent_async_fork_at_last_run_preserves_summary(self):
        db = _make_sqlite()
        src = AgentSession(
            session_id="src",
            agent_id="a1",
            user_id="u1",
            summary=SessionSummary(summary="All runs included"),
        )
        for rid in ("r1", "r2"):
            src.upsert_run(_agent_run(rid, content=rid))
        db.upsert_session(src)
        for run in src.runs or []:
            db.upsert_run(run=run, session_id="src", user_id="u1")

        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()

        new_sid = await agent.afork_session(source_session_id="src", user_id="u1", until_run_id="r2")

        assert _agno_runs_count(db, new_sid) == 2
        forked = db.get_session(session_id=new_sid, deserialize=False)
        assert isinstance(forked, dict)
        assert forked["session_data"]["forked_from_run_id"] == "r2"
        assert forked["summary"] is not None

    def test_agent_fork_raises_run_not_found_for_unknown_until_run_id(self):
        db = _make_sqlite()
        _seed_agent_source(db, ["r1", "r2"])
        agent = Agent(db=db, id="a1", session_id="src", user_id="u1")
        agent.initialize_agent()

        with pytest.raises(RunNotFoundError, match="missing-run"):
            agent.fork_session(source_session_id="src", user_id="u1", until_run_id="missing-run")

    @pytest.mark.asyncio
    async def test_team_fork_truncates_and_remaps_member_parent_run_ids(self):
        db = _make_sqlite()
        t1 = _team_run("t1", "team-1")
        t1.session_state = {"phase": "draft"}
        m1 = RunOutput(
            run_id="m1",
            agent_id="member-a",
            parent_run_id="t1",
            session_id="src",
            status=RunStatus.completed,
            content="member-1",
            messages=[Message(role="assistant", content="member-1")],
        )
        t2 = _team_run("t2", "team-2")
        t2.session_state = {"phase": "final"}
        m2 = RunOutput(
            run_id="m2",
            agent_id="member-a",
            parent_run_id="t2",
            session_id="src",
            status=RunStatus.completed,
            content="member-2",
            messages=[Message(role="assistant", content="member-2")],
        )

        src = TeamSession(
            session_id="src",
            team_id="t1",
            user_id="u1",
            session_data={"session_state": {"phase": "final"}},
            summary=SessionSummary(summary="Both turns"),
        )
        for run in (t1, m1, t2, m2):
            src.upsert_run(run)
        db.upsert_session(src)
        for stored_run in src.runs or []:
            db.upsert_run(run=stored_run, session_id="src", user_id="u1")

        team = Team(id="t1", members=[], db=db, session_id="src", user_id="u1")
        team.initialize_team()

        new_sid = await team.afork_session(source_session_id="src", user_id="u1", until_run_id="t1")

        # Retains leader t1 and its member run m1, drops t2 and m2
        assert _agno_runs_count(db, new_sid) == 2
        rows, _ = db.get_runs(session_id=new_sid, deserialize=False)
        assert isinstance(rows, list)
        rows_sorted = sorted(rows, key=lambda r: r["run_index"])
        assert [r.get("run_data", {}).get("content") for r in rows_sorted] == ["team-1", "member-1"]
        forked_leader_id = rows_sorted[0]["run_id"]
        forked_member_parent_id = rows_sorted[1].get("run_data", {}).get("parent_run_id")
        assert forked_leader_id != "t1"
        assert forked_member_parent_id == forked_leader_id

        forked = db.get_session(session_id=new_sid, deserialize=False)
        assert isinstance(forked, dict)
        assert forked["session_data"]["forked_from_run_id"] == "t1"
        assert forked["session_data"]["session_state"] == {"phase": "draft"}
        assert forked["summary"] is None

        with pytest.raises(RunNotFoundError, match="missing-team-run"):
            team.fork_session(source_session_id="src", user_id="u1", until_run_id="missing-team-run")

    def test_http_fork_routes_forward_until_run_id_and_map_404(self, monkeypatch: pytest.MonkeyPatch):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from agno.os.routers.agents.router import get_agent_router
        from agno.os.routers.teams.router import get_team_router

        agent = SimpleNamespace(db=None, afork_session=AsyncMock(return_value="fork-agent-1"))
        team = SimpleNamespace(db=None, afork_session=AsyncMock(return_value="fork-team-1"))
        fake_os = SimpleNamespace(agents=[agent], teams=[team], db=None, registry=None)

        monkeypatch.setattr("agno.os.routers.agents.router.get_agent_by_id", lambda **kwargs: agent)
        monkeypatch.setattr("agno.os.routers.agents.router.verify_run_belongs_to_component", AsyncMock())
        monkeypatch.setattr("agno.os.routers.teams.router.get_team_by_id", lambda **kwargs: team)
        monkeypatch.setattr("agno.os.routers.teams.router.verify_run_belongs_to_component", AsyncMock())

        app = FastAPI()
        app.include_router(get_agent_router(fake_os))  # type: ignore[arg-type]
        app.include_router(get_team_router(fake_os))  # type: ignore[arg-type]
        client = TestClient(app)

        resp = client.post("/agents/a1/sessions/s1/fork?until_run_id=r2")
        assert resp.status_code == 200
        assert resp.json() == {
            "session_id": "fork-agent-1",
            "forked_from_session_id": "s1",
            "forked_from_run_id": "r2",
        }
        agent.afork_session.assert_awaited_once_with(source_session_id="s1", user_id=None, until_run_id="r2")

        team_resp = client.post("/teams/t1/sessions/s1/fork?until_run_id=tr2")
        assert team_resp.status_code == 200
        assert team_resp.json() == {
            "session_id": "fork-team-1",
            "forked_from_session_id": "s1",
            "forked_from_run_id": "tr2",
        }
        team.afork_session.assert_awaited_once_with(source_session_id="s1", user_id=None, until_run_id="tr2")

        agent.afork_session = AsyncMock(side_effect=RunNotFoundError("No run found with run_id 'nope'"))
        not_found = client.post("/agents/a1/sessions/s1/fork?until_run_id=nope")
        assert not_found.status_code == 404
        assert "nope" in not_found.json()["detail"]

        team.afork_session = AsyncMock(side_effect=RunNotFoundError("No run found with run_id 'nope-team'"))
        team_not_found = client.post("/teams/t1/sessions/s1/fork?until_run_id=nope-team")
        assert team_not_found.status_code == 404
        assert "nope-team" in team_not_found.json()["detail"]
