"""Exercise the same bounded historical projections on all supported stores."""

import inspect
import json
import os
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text

from agno.db.base import AsyncBaseDb
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.schemas.scheduler import COMPONENT_VERSION_METADATA_KEY
from agno.db.sql.history import HistoryQuery
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os.manager.history import _page
from agno.session import AgentSession, TeamSession, WorkflowSession


async def _call(fn, *args, **kwargs):
    result = fn(*args, **kwargs)
    return await result if inspect.isawaitable(result) else result


@pytest_asyncio.fixture(params=["sqlite", "async_sqlite", "postgres", "async_postgres"])
async def db(request, tmp_path):
    if "postgres" in request.param:
        cls = AsyncPostgresDb if request.param.startswith("async") else PostgresDb
        store = cls(
            db_url=os.getenv("TEST_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
            db_schema="review_" + uuid4().hex,
        )
    else:
        cls = AsyncSqliteDb if request.param.startswith("async") else SqliteDb
        store = cls(db_file=str(tmp_path / "review.db"))
    yield store
    if "postgres" in request.param:
        drop = text('DROP SCHEMA IF EXISTS "' + store.db_schema + '" CASCADE')
        if isinstance(store, AsyncBaseDb):
            async with store.db_engine.begin() as conn:
                await conn.execute(drop)
        else:
            with store.db_engine.begin() as conn:
                conn.execute(drop)
    await _call(store.close)


@pytest.mark.asyncio
async def test_cross_user_history(db):
    for cls, sid, fields in [
        (AgentSession, "old", {"agent_id": "docs"}),
        (AgentSession, "other", {"agent_id": "finance"}),
        (TeamSession, "team", {"team_id": "research"}),
        (WorkflowSession, "workflow", {"workflow_id": "publish"}),
    ]:
        await _call(db.upsert_session, cls(session_id=sid, user_id="reader", created_at=1, updated_at=1, **fields))

    async def save(sid, rid, ts, **fields):
        row = {"run_id": rid, "created_at": ts, "status": "COMPLETED", **fields}
        await _call(db.upsert_run, row, session_id=sid, user_id="reader", run_index=0)

    allowed = {"agent": ["docs"], "team": ["research"], "workflow": ["publish"]}

    async def read(**filters):
        request = HistoryQuery(100, 200, **filters)
        part = await _call(db._query_run_history, allowed, request)
        return json.loads(_page([part], request, False))

    await save("old", "early", 99, agent_id="docs")
    await save(
        "old",
        "first",
        100,
        agent_id="docs",
        input={"input_content": " How? "},
        content="100%_ready",
        metrics={"duration": 1.75, "total_tokens": 64},
        tools=[
            {"tool_name": name, "tool_args": {"private": 1}, "result": "secret"} for name in ("a", "b", "c", "omitted")
        ],
        metadata={COMPONENT_VERSION_METADATA_KEY: 2},
    )
    await save("old", "child", 101, agent_id="docs", parent_run_id="first")
    await save("old", "copy", 101, agent_id="docs", forked_from_session_id="old")
    await save("old", "first.sandbox", 101, agent_id="docs")
    await save("old", "second", 100, agent_id="docs", input={"input_content": "how?"}, content="x" * 4000)
    await save("old", "late", 200, agent_id="docs")
    await save("other", "denied", 101, agent_id="finance")
    await save("other", "mismatch", 101, agent_id="docs")
    await save("team", "team-run", 105, team_id="research", messages=[{"content": "hidden"}], content="answer")
    await save("team", "member", 105, team_id="research", agent_id="docs")
    await save(
        "workflow",
        "failure",
        107,
        workflow_id="publish",
        input="publish this",
        status="ERROR",
        content="hidden",
        error_cause="hidden",
        step_results=[
            {
                "step_name": "store",
                "success": False,
                "error": "hidden",
                "steps": [{"step_name": "db", "content": "hidden"}],
            }
        ],
    )
    await save("workflow", "executor", 107, agent_id="docs", workflow_id="publish")

    summary = await read(group_by="component")
    assert summary["total_runs"] == 4 and summary["total_sessions"] == 3
    assert {g["group"] for g in summary["groups"]} == {"agent:docs", "team:research", "workflow:publish"}
    assert (await read(group_by="question"))["groups"] == [
        {"group": "how?", "runs": 2, "sessions": 1, "run_id": "first"},
        {"group": "publish this", "runs": 1, "sessions": 1, "run_id": "failure"},
    ]
    assert (await read(group_by="failure"))["groups"][0]["group"] == "unknown"
    assert (await read(group_by="day"))["groups"][0]["group"] == "1970-01-01"
    assert (await read(group_by="status", status="COMPLETED"))["total_runs"] == 3
    assert (await read(query="hidden"))["runs"] == []
    assert (await read(query="%_READY"))["runs"][0]["version"] == 2

    for filters in [{"query": "%_READY"}, {"run_id": "second", "before": 1}]:
        preview = await read(preview_tools=True, **filters)
        assert preview["runs"][0]["first_tool_names"] == ["a", "b", "c"]
        assert not any(word in str(preview) for word in ("omitted", "private", "secret", "tool_args"))
    page = await read(session_id="old", limit=1)
    assert page["runs"][0]["run_id"] == "second" and page["runs"][0]["truncated"] and page["cursor"]
    tail = await read(session_id="old", limit=1, cursor=(100, "second"))
    assert tail["runs"][0]["run_id"] == "first" and "cursor" not in tail
    rows = (await read(run_id="first", before=2, after=2))["runs"]
    assert [r["run_id"] for r in rows] == ["early", "first", "second", "late"]
    assert [r["in_window"] for r in rows] == [False, True, True, False]
    assert rows[1]["duration"] == 1.75 and rows[1]["total_tokens"] == 64
    assert len(rows[2]["output"]) == 2048
    for rid in ["denied", "mismatch", "member", "executor", "child", "copy", "first.sandbox"]:
        assert (await read(run_id=rid)) == {"error": "Run unavailable."}

    failure = await read(run_id="failure", include_steps=True)
    assert "hidden" not in str(failure)
    assert failure["runs"][0]["input"] == "publish this"
    assert [s["name"] for s in failure["runs"][0]["steps"]] == ["store", "db"]


@pytest.mark.asyncio
async def test_public_review_classifies_sessions_before_search_and_counts(db):
    allowed = {"agent": ["docs"], "team": ["research"], "workflow": ["publish"]}
    for kind, cls in [("agent", AgentSession), ("team", TeamSession), ("workflow", WorkflowSession)]:
        fields = {kind + "_id": allowed[kind][0]}
        for label, origins in [
            ("public", ["public", "public"]),
            ("mixed", [None, "public"]),
            ("legacy", [None]),
            ("private", ["private"]),
        ]:
            sid = kind + "-" + label
            await _call(db.upsert_session, cls(session_id=sid, user_id="same", created_at=1, updated_at=1, **fields))
            for index, origin in enumerate(origins):
                row = {
                    "run_id": sid + str(index),
                    "created_at": 50 if label == "mixed" and not index else 110 + index,
                    "input": {"input_content": "question"},
                    "status": "COMPLETED",
                    "metadata": {"origin": "public"},
                    **fields,
                }
                if origin:
                    row["origin"] = origin
                await _call(db.upsert_run, row, session_id=sid, user_id="same", run_index=index)

    async def query(**kwargs):
        return await _call(db._query_run_history, allowed, HistoryQuery(100, 200, public_only=True, **kwargs))

    result = await query(group_by="component")
    assert (result["total_runs"], result["total_sessions"]) == (6, 3)
    assert len(result["groups"]) == 3
    assert all("-public" in row["run_id"] for row in (await query(query="question"))["runs"])
    for kind in allowed:
        for label in ["mixed1", "legacy0", "private0"]:
            assert not (await query(run_id=kind + "-" + label, before=1))["runs"]
        assert len((await query(run_id=kind + "-public1", before=1))["runs"]) == 2


@pytest.mark.asyncio
async def test_overview_samples_distinct_eligible_sessions_across_the_window(db):
    from collections import Counter

    for i in range(154):
        sid = f"s{i:03}"
        cid = "finance" if i == 150 else "docs"
        await _call(db.upsert_session, AgentSession(session_id=sid, agent_id=cid, created_at=1, updated_at=1))
        for turn in range(2 if 20 <= i < 40 or i == 151 else 1):
            row = {
                "run_id": f"{sid}-{turn}",
                "agent_id": cid,
                "origin": "private" if i == 151 and not turn else "public",
                "status": "ERROR" if i < 20 else "COMPLETED",
                "created_at": 99 if i == 152 or (i == 151 and not turn) else 500 if i == 153 else 100 + 2 * i + turn,
                "input": {"input_content": f"Unique {i}" if 40 <= i < 50 else "Common question"},
            }
            await _call(db.upsert_run, row, session_id=sid, run_index=turn)

    async def sample(end):
        return await _call(
            db._query_run_history, {"agent": ["docs"]}, HistoryQuery(100, end, public_only=True, sample=True)
        )

    result = await sample(500)
    assert result["total_sessions"] == 150 and result["total_runs"] == 170
    examples = result["sample"]
    assert Counter(s["reason"] for s in examples) == {"time": 50, "failure": 20, "followup": 20, "infrequent": 10}
    assert len({s["turns"][-1]["session_id"] for s in examples}) == 100
    assert all(int(s["turns"][-1]["session_id"][1:]) < 150 for s in examples)
    assert all(s["turns"][0]["input"].startswith("Unique") for s in examples if s["reason"] == "infrequent")
    for example in examples:
        if example["reason"] == "followup":
            first, last = example["turns"]
            assert first["session_id"] == last["session_id"] and first["created_at"] < last["created_at"]
    assert max(s["turns"][-1]["created_at"] for s in examples) > 390
    small = await sample(112)
    assert len(small["sample"]) == small["total_sessions"] == 6
