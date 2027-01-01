"""Sources and durable evidence deduplication on all four supported SQL adapters."""

import asyncio
import inspect
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import create_engine, text

from agno.agent import Agent
from agno.company import Goal, Source
from agno.company.bootstrap import arehydrate_goal
from agno.company.manager import AsyncCompanyManager, CompanyManager
from agno.db.base import AsyncBaseDb, BaseDb
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.registry import Registry


@pytest_asyncio.fixture(params=["sqlite", "async_sqlite", "postgres", "async_postgres"])
async def heartbeat(request, tmp_path):
    schema = "heartbeat_" + uuid4().hex
    if "postgres" in request.param:
        cls = AsyncPostgresDb if request.param.startswith("async") else PostgresDb
        db = cls(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai", db_schema=schema)
    else:
        cls = AsyncSqliteDb if request.param.startswith("async") else SqliteDb
        db = cls(db_file=str(tmp_path / "heartbeat.db"))
    registry = Registry(agents=[Agent(id="reader", telemetry=False)])
    manager = (
        AsyncCompanyManager(db, registry=registry)
        if isinstance(db, AsyncBaseDb)
        else CompanyManager(db, registry=registry)
    )

    async def call(method, /, *args, **kwargs):
        fn = getattr(manager, method)
        return (
            await fn(*args, **kwargs)
            if inspect.iscoroutinefunction(fn)
            else await asyncio.to_thread(fn, *args, **kwargs)
        )

    yield db, manager, call
    if isinstance(db, AsyncBaseDb):
        await db.close()
    else:
        db.close()
    if "postgres" in request.param:
        cleanup = PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai")
        with cleanup.db_engine.begin() as conn:
            conn.execute(text('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE'))
        cleanup.close()


@pytest.mark.asyncio
async def test_evidence_repeat_failure_completion_and_goal_scope(heartbeat, tmp_path):
    db, manager, call = heartbeat
    path = tmp_path / "release.md"
    path.write_text("# Release\nA new feature.\n")
    goal = await call("create", name="Docs")
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    source = await call(
        "create_source", goal_id=goal["id"], type="markdown", reference=str(path), credential_ref="DOCS_TOKEN"
    )
    proposal = dict(
        title="Document the API",
        brief="Explain the released capability",
        proposal_key="api-docs",
        evidence_links=[path.as_uri()],
    )
    proposal["evidence_hashes"] = {
        item["link"]: item["content_hash"] for item in await call("read_source", source["id"], "observe")
    }
    first = await call(
        "intake", source_id=source["id"], run_id="first-run", proposal=proposal, project_id=goal_project["id"]
    )
    assert first["title"] == proposal["title"] and first["brief"] == proposal["brief"]
    assert "content" not in first["evidence"][0]
    assert first["status"] == "backlog"
    assert first["evidence"][0]["run_id"] == "first-run"
    assert first["evidence"][0]["content_hash"]
    repeat = await call(
        "intake", source_id=source["id"], run_id="repeat-run", proposal=proposal, project_id=goal_project["id"]
    )
    assert repeat["id"] == first["id"]
    (tmp_path / "unrelated.md").write_text("A sibling is not the configured Source")
    path.unlink()
    with pytest.raises(ValueError, match="Source root is unavailable"):
        await call(
            "intake", source_id=source["id"], run_id="failed-run", proposal=proposal, project_id=goal_project["id"]
        )
    assert (await call("list_tasks", goal_id=goal["id"]))[1] == 1
    path.write_text("# Release\nA new feature.\n")
    for target in ("ready", "in_progress", "in_review", "done"):
        kwargs = {"executor_type": "agent", "executor_id": "reader"} if target == "ready" else {}
        await call("transition_task", task_id=first["id"], target=target, reason="human review", **kwargs)
    after = await call(
        "intake", source_id=source["id"], run_id="after-completion", proposal=proposal, project_id=goal_project["id"]
    )
    assert after["id"] == first["id"] and after["status"] == "done"
    await call("archive_task", first["id"])
    assert (
        await call(
            "intake", source_id=source["id"], run_id="after-delete", proposal=proposal, project_id=goal_project["id"]
        )
    )["id"] == first["id"]
    other = await call("create", name="Other")
    other_project = await call("create_project", goal_id=other["id"], name="Work")
    await call("transition_project", project_id=other_project["id"], target="active", reason="Approved")
    second_source = await call("create_source", goal_id=other["id"], type="markdown", reference=str(path))
    assert (
        await call(
            "intake",
            source_id=second_source["id"],
            run_id="other-goal",
            proposal=proposal,
            project_id=other_project["id"],
        )
    )["id"] != first["id"]
    path.write_text("Changed evidence")
    with pytest.raises(ValueError, match="evidence changed"):
        await call("intake", source_id=source["id"], run_id="stale", proposal=proposal, project_id=goal_project["id"])
    proposal["evidence_hashes"] = {
        item["link"]: item["content_hash"] for item in await call("read_source", source["id"], "reread")
    }
    assert (
        await call("intake", source_id=source["id"], run_id="changed", proposal=proposal, project_id=goal_project["id"])
    )["id"] == first["id"]
    with pytest.raises(ValueError, match="Proposal evidence"):
        await call(
            "intake",
            source_id=source["id"],
            run_id="forged",
            proposal={**proposal, "evidence_links": ["https://unread.test"]},
            project_id=goal_project["id"],
        )


@pytest.mark.asyncio
async def test_source_last_read_tracks_the_current_reader(heartbeat, tmp_path):
    from agno.company.execution import _call

    db, _, call = heartbeat
    path = tmp_path / "release.md"
    path.write_text("New release")
    goal = await call("create", name="Docs")
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    key = source["id"]
    assert source["last_read_at"] is None
    assert (await call("list_sources", goal_id=goal["id"]))[0][0]["last_read_at"] is None
    with pytest.raises(ValueError):
        await call("browse_source", key, "scan", path=path.name, content_offset=9999)
    assert (await call("get_source", key))["last_read_at"] is None

    await call("browse_source", key, "scan")
    indexed = await call("get_source", key)
    assert indexed["last_read_at"] >= source["created_at"]
    assert indexed == {**source, "last_read_at": indexed["last_read_at"]}
    await call("browse_source", key, "scan", path=path.name, max_chars=3)
    (read,), _ = await call("list_sources", goal_id=goal["id"])
    assert read["last_read_at"] >= indexed["last_read_at"]
    # A delayed write from the original snapshot must not move the stored timestamp backwards.
    await _call(db, "record_source_read", source, read["last_read_at"] - 1)
    assert (await call("get_source", key)) == read
    assert (await call("edit_source", key, reference=str(path))) == read

    replacement = tmp_path / "next.md"
    replacement.write_text("Another release")
    edited = await call("edit_source", key, reference=str(replacement))
    assert edited["last_read_at"] is None
    # A read that finished after the edit still belongs to the previous reader.
    await _call(db, "record_source_read", read, read["last_read_at"] + 1)
    assert (await call("get_source", key))["last_read_at"] is None
    await call("read_source", key, "next")
    latest = await call("get_source", key)
    assert latest["last_read_at"] >= read["last_read_at"]
    assert latest["config"] == edited["config"] and latest["updated_at"] == edited["updated_at"]
    changed = await _call(db, "update_source", key, reference=str(path))
    assert changed["last_read_at"] is None


@pytest.mark.asyncio
async def test_source_reads_without_activity_tracking(heartbeat, tmp_path, monkeypatch):
    db, _, call = heartbeat
    # An existing adapter can support Sources without implementing the new activity hook.
    base = AsyncBaseDb if isinstance(db, AsyncBaseDb) else BaseDb
    monkeypatch.setattr(type(db), "record_source_read", base.record_source_read)
    path = tmp_path / "release.md"
    path.write_text("New release")
    goal = await call("create", name="Docs")
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    assert (await call("browse_source", source["id"], "scan"))["data"][0]["path"] == path.name
    assert (await call("read_source", source["id"], "scan"))[0]["content_hash"]
    assert (await call("get_source", source["id"]))["last_read_at"] is None


@pytest.mark.asyncio
async def test_source_reads_survive_a_locked_goal(heartbeat, tmp_path, monkeypatch):
    from agno.company.execution import _call

    db, _, call = heartbeat
    path = tmp_path / "release.md"
    path.write_text("New release")
    goal = await call("create", name="Docs")
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    warning = Mock()
    monkeypatch.setattr("agno.company.manager.log_warning", warning)
    goals = await _call(db, "_get_table", "goals")
    driver = "sqlite" if isinstance(db, (SqliteDb, AsyncSqliteDb)) else "postgresql+psycopg"
    other = create_engine(db.db_engine.url.set(drivername=driver))
    try:
        with other.begin() as conn:
            conn.execute(goals.update().where(goals.c.id == goal["id"]).values(updated_at=goals.c.updated_at))
            index = await asyncio.wait_for(call("browse_source", source["id"], "scan"), timeout=3)
            assert index["data"][0]["path"] == path.name
            docs = await asyncio.wait_for(call("read_source", source["id"], "scan"), timeout=3)
            assert docs[0]["content_hash"]
    finally:
        other.dispose()
    assert warning.call_count == 2
    assert (await call("get_source", source["id"]))["last_read_at"] is None
    await call("read_source", source["id"], "retry")
    assert (await call("get_source", source["id"]))["last_read_at"] is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("heartbeat", ["postgres", "async_postgres"], indirect=True)
async def test_postgres_source_reads_share_the_goal_lock(heartbeat):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    from agno.company.execution import _call
    from agno.db.sql.company import record_source_read

    db, _, call = heartbeat
    goal = await call("create", name="Docs")
    first = await call("create_source", goal_id=goal["id"], type="markdown", reference="first.md")
    second = await call("create_source", goal_id=goal["id"], type="markdown", reference="second.md")
    goals = await _call(db, "_get_table", "goals")
    sources = await _call(db, "_get_table", "sources")
    other = create_engine(db.db_engine.url.set(drivername="postgresql+psycopg"))
    try:
        with Session(other) as sess, sess.begin():
            # Keep the first activity write open while another Source records its read.
            record_source_read(sess, goals, sources, first, 100)
            await _call(db, "record_source_read", second, 200)
            assert (await call("get_source", second["id"]))["last_read_at"] == 200

            # An archive must still wait for the first reader to finish.
            with pytest.raises(OperationalError) as blocked, other.begin() as conn:
                conn.execute(text("SET LOCAL lock_timeout = '100ms'"))
                conn.execute(goals.update().where(goals.c.id == goal["id"]).values(deleted_at=300))
            assert blocked.value.orig.sqlstate == "55P03"
    finally:
        other.dispose()
    assert (await call("get_source", first["id"]))["last_read_at"] == 100


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
async def test_sqlite_source_activity_limits_commit_wait_and_restores_timeout(adapter, tmp_path):
    import sqlite3
    from contextlib import closing

    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import StaticPool

    from agno.company.execution import _call

    path = tmp_path / "activity.db"
    doc = tmp_path / "release.md"
    doc.write_text("New release")
    sync = adapter is SqliteDb
    engine = create_engine if sync else create_async_engine
    url = f"sqlite:///{path}" if sync else f"sqlite+aiosqlite:///{path}"
    db = adapter(db_engine=engine(url, poolclass=StaticPool, connect_args={"timeout": 4, "check_same_thread": False}))
    manager = CompanyManager(db) if sync else AsyncCompanyManager(db)

    @event.listens_for(db.db_engine if sync else db.db_engine.sync_engine, "connect")
    def rollback_journal(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode = DELETE")
        cursor.close()

    async def busy_timeout():
        if sync:
            with db.db_engine.connect() as conn:
                return conn.exec_driver_sql("PRAGMA busy_timeout").scalar_one()
        async with db.db_engine.connect() as conn:
            return (await conn.exec_driver_sql("PRAGMA busy_timeout")).scalar_one()

    try:
        goal = await _call(manager, "create", name="Docs")
        source = await _call(manager, "create_source", goal_id=goal["id"], type="markdown", reference=str(doc))
        assert await busy_timeout() == 4000
        # A shared reader permits the UPDATE in rollback journal mode but blocks its commit.
        with closing(sqlite3.connect(path)) as reader:
            assert reader.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
            reader.execute("BEGIN")
            reader.execute("SELECT count(*) FROM sqlite_master").fetchone()
            page = await asyncio.wait_for(_call(manager, "browse_source", source["id"], "scan"), timeout=2)
            assert page["data"][0]["path"] == doc.name
        assert await busy_timeout() == 4000
        assert (await _call(manager, "get_source", source["id"]))["last_read_at"] is None
        await _call(manager, "read_source", source["id"], "retry")
        assert (await _call(manager, "get_source", source["id"]))["last_read_at"] is not None
        assert await busy_timeout() == 4000
    finally:
        await _call(db, "close")


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
@pytest.mark.parametrize("writer", ["first_read", "edit"])
@pytest.mark.parametrize(
    "driver_transaction",
    [False, pytest.param(True, marks=pytest.mark.skipif(sys.version_info < (3, 12), reason="sqlite3 autocommit"))],
)
async def test_sqlite_source_update_serializes_reader_changes(
    adapter, writer, driver_transaction, tmp_path, monkeypatch
):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import create_async_engine

    from agno.company.execution import _call
    from agno.db.schemas import sources

    path = tmp_path / "sources.db"
    if driver_transaction:
        url = f"sqlite:///{path}" if adapter is SqliteDb else f"sqlite+aiosqlite:///{path}"
        engine = create_engine if adapter is SqliteDb else create_async_engine
        db = adapter(db_engine=engine(url, connect_args={"autocommit": False}))
    else:
        db = adapter(db_file=str(path))
    # Fail immediately if the other connection holds the write lock.
    other = SqliteDb(db_url=f"sqlite:///{path}?timeout=0")
    try:
        manager = CompanyManager(other)
        goal = manager.create(name="Docs")
        source = manager.create_source(goal_id=goal["id"], type="markdown", reference="old")
        if writer == "edit":
            other.record_source_read(source, 1)

        def concurrent_write():
            if writer == "first_read":
                other.record_source_read(source, 2)
            else:
                manager.edit_source(source["id"], config={"paths": ["release.md"]})

        original = sources.source_update_fields

        def update_fields(row, fields):
            # A read or edit cannot commit between the snapshot and the partial update.
            with pytest.raises(OperationalError, match="database is locked"):
                concurrent_write()
            return original(row, fields)

        monkeypatch.setattr(sources, "source_update_fields", update_fields)
        await _call(db, "update_source", source["id"], reference="new")
        concurrent_write()
        current = manager.get_source(source["id"])
        assert current["reference"] == "new" and current["last_read_at"] is None
        if writer == "edit":
            assert current["config"]["paths"] == ["release.md"]
            assert current["config"]["metadata"]["revision"]
    finally:
        other.close()
        await _call(db, "close")


@pytest.mark.asyncio
async def test_source_paging_soft_delete_and_restart(heartbeat, tmp_path):
    db, manager, call = heartbeat
    declaration = Goal(name="Declared", sources=[Source(type="markdown", reference=str(tmp_path / "x.md"))])
    first = await arehydrate_goal(db, declaration)
    await call("update", first["id"], objective="Human edit")
    again = await arehydrate_goal(db, declaration)
    assert again["objective"] == "Human edit"
    sources, total = await call("list_sources", goal_id=first["id"], limit=1)
    assert total == 1
    assert (await call("list_sources", user_id="other"))[1] == 0
    await call("archive_source", sources[0]["id"])
    assert (await call("list_sources"))[1] == 0
    assert (await call("list_sources", include_deleted=True))[1] == 1
    await arehydrate_goal(db, declaration)
    assert (await call("list_sources"))[1] == 0
    await call("restore_source", sources[0]["id"])
    assert (await call("list_sources"))[1] == 1


@pytest.mark.asyncio
async def test_setup_race_loser_joins_the_winners_goal(heartbeat, tmp_path, monkeypatch):
    db, _, call = heartbeat
    original = db.create_goal
    winner = Goal(id="company-setup", name="First owner", user_id="alice")

    async def raced(data):
        # Another setup request wins between our empty read and insert.
        monkeypatch.setattr(db, "create_goal", original)
        await arehydrate_goal(db, winner)
        return await original(data)

    def raced_sync(data):
        monkeypatch.setattr(db, "create_goal", original)
        original({**data, "user_id": "alice"})
        return original(data)

    monkeypatch.setattr(db, "create_goal", raced if isinstance(db, AsyncBaseDb) else raced_sync)
    loser = Goal(
        id="company-setup",
        name="Other owner",
        user_id="bob",
        sources=[Source(type="markdown", reference=str(tmp_path / "private.md"))],
    )
    # Setup is not owner-scoped: the loser adds its declarations and the winner stays the owner.
    await arehydrate_goal(db, loser)
    assert (await call("list_sources"))[1] == 1
    assert (await call("get", "company-setup"))["user_id"] == "alice"


def test_website_uses_existing_reader_and_hashes_extracted_content(monkeypatch):
    from agno.company.sources import read_source
    from agno.utils.string import hash_string_sha256

    requested = []

    def page(url, **kwargs):
        requested.append((url, kwargs))
        return url, b"<nav>Navigation</nav><main>Released API</main><a href='/other'>Next</a>"

    monkeypatch.setattr("agno.knowledge.reader.utils.public_fetch.fetch_public_page", page)
    monkeypatch.setattr("agno.knowledge.reader.website_reader.WebsiteReader.delay", lambda self: None)
    monkeypatch.setenv("DOCS_SECRET", "must-not-leave-diagnostics")
    source = dict(id="web", type="website", reference="https://docs.example.test/release", credential_ref="DOCS_SECRET")
    evidence = read_source(source, "web-run")
    assert evidence[0]["content"] == "Released API"
    assert evidence[0]["content_hash"] == hash_string_sha256("Released API")
    assert evidence[0]["run_id"] == "web-run"
    assert evidence[0]["link"] == source["reference"]
    assert len(requested) == 1 and "must-not-leave-diagnostics" not in str(requested)


@pytest.mark.asyncio
async def test_summary_wiki_and_configured_transport(heartbeat, monkeypatch):
    db, manager, call = heartbeat
    delivery = AsyncMock()
    monkeypatch.setattr("agno.company.summary.adeliver_summary", delivery)
    goal = await call("create", name="Docs", metadata={"summary": {"interface": "slack", "destination": "docs"}})
    result = await call(
        "summarize",
        goal_id=goal["id"],
        run_id="summary-run",
        interfaces=[SimpleNamespace(type="slack")],
        narrative="The Goal is quiet; no work awaits review.",
    )
    assert result["delivered"] is True and result["quiet"] is True
    assert "Quiet successful check" in (await call("read_wiki", goal["id"], result["path"])).content
    assert delivery.await_count == 1
    await call(
        "summarize",
        goal_id=goal["id"],
        run_id="summary-run",
        interfaces=[],
        narrative="The Goal is quiet; no work awaits review.",
    )
    assert delivery.await_count == 1
    again = await call(
        "summarize",
        goal_id=goal["id"],
        run_id="second-summary",
        interfaces=[],
        narrative="The Goal is quiet; no work awaits review.",
    )
    assert again["path"] == result["path"] == "summary.md"
    assert delivery.await_count == 2
    await call(
        "summarize",
        goal_id=goal["id"],
        run_id="summary-run",
        interfaces=[],
        narrative="The Goal is quiet; no work awaits review.",
    )
    assert delivery.await_count == 2
    delivery.side_effect = RuntimeError("Transport unavailable")
    with pytest.raises(RuntimeError, match="Transport unavailable"):
        await call(
            "summarize",
            goal_id=goal["id"],
            run_id="retry-summary",
            interfaces=[],
            narrative="The Goal is quiet; no work awaits review.",
        )
    delivery.side_effect = None
    await call(
        "summarize",
        goal_id=goal["id"],
        run_id="retry-summary",
        interfaces=[],
        narrative="The Goal is quiet; no work awaits review.",
    )
    assert delivery.await_count == 4


@pytest.mark.asyncio
async def test_concurrent_evidence_and_routine_linking(heartbeat, tmp_path):
    from agno.company.execution import _call

    db, manager, call = heartbeat
    goal = await call("create", name="Concurrent", metadata={"human": "keep"})
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    path = tmp_path / "race.md"
    path.write_text("Same evidence")
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    # Initialize the shared tables before racing independent transactions.
    proposal = dict(title="Fix API docs", brief="Describe the API", proposal_key="seed", evidence_links=[path.as_uri()])
    proposal["evidence_hashes"] = {
        item["link"]: item["content_hash"] for item in await call("read_source", source["id"], "observe")
    }
    await call("intake", source_id=source["id"], run_id="seed", proposal=proposal, project_id=goal_project["id"])
    proposal["proposal_key"] = "another-issue"
    path.write_text("New evidence")
    proposal["evidence_hashes"] = {
        item["link"]: item["content_hash"] for item in await call("read_source", source["id"], "reread")
    }
    results = await asyncio.gather(
        *(
            call(
                "intake",
                source_id=source["id"],
                run_id="run-" + str(i),
                proposal=proposal,
                project_id=goal_project["id"],
            )
            for i in range(6)
        )
    )
    assert len({result["id"] for result in results}) == 1
    assert (await call("list_tasks", goal_id=goal["id"]))[1] == 2
    await asyncio.gather(*(_call(db, "add_goal_routine", goal["id"], "schedule-" + str(i)) for i in range(6)))
    metadata = (await call("get", goal["id"]))["metadata"]
    assert metadata["human"] == "keep" and len(metadata["routine_ids"]) == 6


@pytest.mark.asyncio
async def test_git_provider_exclusions_and_failed_batch(heartbeat, tmp_path):
    db, manager, call = heartbeat
    root = tmp_path / "repo"
    root.mkdir()
    (root / "readme.md").write_text("Public content")
    (root / ".env").write_text("SECRET=never-in-evidence")
    goal = await call("create", name="Repository")
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    source = await call("create_source", goal_id=goal["id"], type="git", reference=str(root))
    evidence = await call("read_source", source["id"], "read")
    assert len(evidence) == 1 and "never-in-evidence" not in str(evidence)
    (root / "image.png").write_bytes(b"\x89PNG\xff")
    (root / "large.txt").write_text("x\n" * 100001)
    evidence = await call("read_source", source["id"], "mixed")
    assert len(evidence) == 1
    assert set(evidence[0]["skipped_paths"]) == {"image.png", "large.txt"}
    selected = await call(
        "create_source", goal_id=goal["id"], type="git", reference=str(root), config={"paths": ["image.png"]}
    )
    with pytest.raises(ValueError, match="Source read failed"):
        await call("read_source", selected["id"], "explicit")
    invalid = await call(
        "create_source",
        goal_id=goal["id"],
        type="git",
        reference=str(root),
        config={"paths": ["readme.md", ".env"]},
    )
    with pytest.raises(ValueError, match="Source read failed"):
        await call(
            "intake",
            source_id=invalid["id"],
            run_id="failed",
            proposal=dict(
                title="Proposal",
                brief="Never persisted",
                proposal_key="invalid",
                evidence_links=[(root / ".env").as_uri()],
                evidence_hashes={(root / ".env").as_uri(): "unavailable"},
            ),
            project_id=goal_project["id"],
        )
    assert (await call("list_tasks"))[1] == 0


@pytest.mark.asyncio
async def test_intake_requires_a_decision_and_only_stores_selected_evidence(heartbeat, tmp_path):
    _, _, call = heartbeat
    root = tmp_path / "docs"
    root.mkdir()
    for index in range(5):
        (root / (str(index) + ".md")).write_text("External business data " + str(index))
    goal = await call("create", name="Selective intake")
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    source = await call("create_source", goal_id=goal["id"], type="git", reference=str(root))
    evidence = await call("read_source", source["id"], "scan")
    assert len(evidence) == 5 and (await call("list_tasks", goal_id=goal["id"]))[1] == 0
    proposal = dict(
        title="Fix the release guide",
        brief="Explain the newly released options",
        proposal_key="release-options",
        evidence_links=[evidence[0]["link"], evidence[1]["link"]],
        evidence_hashes={item["link"]: item["content_hash"] for item in evidence[:2]},
    )
    task = await call(
        "intake", source_id=source["id"], run_id="proposal", proposal=proposal, project_id=goal_project["id"]
    )
    assert len(task["evidence"]) == 2
    assert "External business data" not in str(task)
    (root / "0.md").write_text("Changed business data")
    evidence = await call("read_source", source["id"], "next-scan")
    proposal["evidence_hashes"] = {item["link"]: item["content_hash"] for item in evidence[:2]}
    assert (await call("list_tasks", goal_id=goal["id"]))[1] == 1
    repeated = await call(
        "intake",
        source_id=source["id"],
        run_id="again",
        proposal={**proposal, "title": "Clarify the guide"},
        project_id=goal_project["id"],
    )
    assert repeated["id"] == task["id"]


@pytest.mark.asyncio
async def test_summary_preserves_narrative_changes_and_failure_detail(heartbeat, monkeypatch):
    from agno.company.execution import _call

    db, _, call = heartbeat
    delivery = AsyncMock()
    monkeypatch.setattr("agno.company.summary.adeliver_summary", delivery)
    goal = await call("create", name="Reports", metadata={"summary": {"interface": "slack", "destination": "reports"}})
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    task = await call("create_task", goal_id=goal["id"], title="Release docs", project_id=goal_project["id"])
    assert task["origin"] == "human"
    await call(
        "summarize",
        goal_id=goal["id"],
        run_id="before",
        interfaces=[],
        narrative="The release guide is proposed.",
    )
    await call(
        "transition_task",
        task_id=task["id"],
        target="ready",
        reason="Accepted",
        executor_type="agent",
        executor_id="reader",
    )
    task = await call("get_task", task["id"])
    started = await _call(db, "start_task_run", task["id"], 1, task["transitions"])
    await _call(
        db,
        "complete_task_run",
        task["id"],
        started["job_id"],
        {"status": "ERROR", "error": "Documentation build failed"},
    )
    await call(
        "summarize",
        goal_id=goal["id"],
        run_id="after",
        interfaces=[],
        narrative="The accepted guide failed its build; investigate the broken link.",
    )
    page = (await call("read_wiki", goal["id"], "summary.md")).content
    assert "The accepted guide failed its build" in page
    assert "backlog → in_review" in page
    assert "Documentation build failed" in page
    assert "## Failed Tasks" in page
    assert "Documentation build failed" in delivery.await_args.args[3]
    assert "Company summary snapshot" not in delivery.await_args.args[3]
    await call(
        "summarize",
        goal_id=goal["id"],
        run_id="unchanged",
        interfaces=[],
        narrative="The same build failure still needs attention.",
    )
    assert (
        "No Task changes since the last delivered summary."
        in (await call("read_wiki", goal["id"], "summary.md")).content
    )


@pytest.mark.asyncio
async def test_intake_rejects_stale_and_incomplete_observed_hashes(heartbeat, tmp_path):
    _, _, call = heartbeat
    path = tmp_path / "issue.md"
    path.write_text("Authentication example is broken")
    goal = await call("create", name="Observed evidence")
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    observed = (await call("read_source", source["id"], "observation"))[0]
    proposal = dict(
        title="Fix example",
        brief="Correct the authentication example",
        proposal_key="auth-example",
        evidence_links=[observed["link"]],
        evidence_hashes={observed["link"]: observed["content_hash"]},
    )
    path.write_text("Authentication example was fixed")
    with pytest.raises(ValueError, match="evidence changed.*read the Source again"):
        await call(
            "intake", source_id=source["id"], run_id="same-run", proposal=proposal, project_id=goal_project["id"]
        )
    assert (await call("list_tasks", goal_id=goal["id"]))[1] == 0
    missing_hashes = {key: value for key, value in proposal.items() if key != "evidence_hashes"}
    with pytest.raises(ValueError, match="evidence_hashes"):
        await call(
            "intake",
            source_id=source["id"],
            run_id="missing-hash",
            proposal=missing_hashes,
            project_id=goal_project["id"],
        )
    with pytest.raises(ValueError, match="observed content hash for every selected link"):
        await call(
            "intake",
            source_id=source["id"],
            run_id="wrong-link",
            proposal={**proposal, "evidence_hashes": {"unread": observed["content_hash"]}},
            project_id=goal_project["id"],
        )
    fresh = (await call("read_source", source["id"], "reconsider"))[0]
    revised = {
        **proposal,
        "title": "Document the corrected example",
        "brief": "Describe the corrected authentication flow",
        "evidence_hashes": {fresh["link"]: fresh["content_hash"]},
    }
    task = await call(
        "intake", source_id=source["id"], run_id="reconsider", proposal=revised, project_id=goal_project["id"]
    )
    assert task["evidence"][0]["content_hash"] == fresh["content_hash"]
    assert task["evidence"][0]["content_hash"] != observed["content_hash"]
    assert (await call("list_tasks", goal_id=goal["id"]))[1] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("prior_delivery", [False, True])
async def test_summary_delivery_failure_keeps_last_delivered_baseline(heartbeat, monkeypatch, prior_delivery):
    _, _, call = heartbeat
    delivery = AsyncMock()
    monkeypatch.setattr("agno.company.summary.adeliver_summary", delivery)
    goal = await call(
        "create", name="Reliable changes", metadata={"summary": {"interface": "slack", "destination": "docs"}}
    )
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    await call("create_task", goal_id=goal["id"], title="Task A", project_id=goal_project["id"])
    if prior_delivery:
        await call("summarize", goal_id=goal["id"], run_id="first", interfaces=[], narrative="First report")
    await call("create_task", goal_id=goal["id"], title="Task B", project_id=goal_project["id"])
    delivery.side_effect = RuntimeError("Transport unavailable")
    with pytest.raises(RuntimeError, match="Transport unavailable"):
        await call("summarize", goal_id=goal["id"], run_id="failed", interfaces=[], narrative="Pending report")
    assert "Pending report" in (await call("read_wiki", goal["id"], "summary.md")).content
    delivery.side_effect = None
    await call("summarize", goal_id=goal["id"], run_id="next", interfaces=[], narrative="Recovered report")
    changed = delivery.await_args.args[-1].split("## What changed")[1].split("## Waiting")[0]
    assert "Added Task B" in changed
    assert ("Added Task A" in changed) is (not prior_delivery)
    await call("summarize", goal_id=goal["id"], run_id="quiet", interfaces=[], narrative="Nothing further changed")
    assert "No Task changes since the last delivered summary." in delivery.await_args.args[-1]


@pytest.mark.asyncio
async def test_source_discovery_fragments_and_selected_intake(heartbeat, tmp_path, monkeypatch):
    from agno.tools.workspace import Workspace as WorkspaceTools
    from agno.utils.string import hash_string_sha256

    _, _, call = heartbeat
    root = tmp_path / "large-repo"
    root.mkdir()
    content = ('Useful Unicode evidence: 😀\\"\n' * 2000).rstrip("\n")
    for i in range(25):
        (root / (str(i).zfill(2) + ".md")).write_text(content)
    (root / "broken.png").write_bytes(b"\xff\xfe")
    goal = await call("create", name="Large checkout")
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    source = await call("create_source", goal_id=goal["id"], type="git", reference=str(root))
    original = WorkspaceTools._read_file
    reads = []

    def observe(self, path, *args, **kwargs):
        reads.append(path)
        return original(self, path, *args, **kwargs)

    monkeypatch.setattr(WorkspaceTools, "_read_file", observe)
    page = await call("browse_source", source["id"], "scan", pattern="*.md", limit=3)
    assert len(page["data"]) == 3 and page["total_count"] == 25 and page["next_offset"] == 3
    assert not reads and "content" not in page["data"][0]
    next_page = await call("browse_source", source["id"], "scan", pattern="*.md", offset=3, limit=3)
    assert not {item["path"] for item in page["data"]} & {item["path"] for item in next_page["data"]}
    selected = page["data"][0]["path"]
    first = await call("browse_source", source["id"], "scan", path=selected, max_chars=16000)
    import json

    assert len(json.dumps(first).encode()) <= 65536
    assert first["content_hash"] == hash_string_sha256(content)
    assert first["content"] == content[: first["next_content_offset"]]
    assert reads == [selected]
    second = await call(
        "browse_source", source["id"], "scan", path=selected, content_offset=first["next_content_offset"]
    )
    assert second["content_hash"] == first["content_hash"]
    assert content.startswith(first["content"] + second["content"])
    reads.clear()
    monkeypatch.setattr(
        WorkspaceTools,
        "_list_files",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Intake must not list the repository")),
    )
    task = await call(
        "intake",
        source_id=source["id"],
        run_id="scan",
        proposal=dict(
            title="Useful proposal",
            brief="Act on observed evidence",
            proposal_key="one-issue",
            evidence_links=[first["link"]],
            evidence_hashes={first["link"]: first["content_hash"]},
        ),
        project_id=goal_project["id"],
    )
    assert reads == [selected] and task["evidence"][0]["content_hash"] == first["content_hash"]
    assert "content" not in task["evidence"][0]


@pytest.mark.asyncio
async def test_routine_service_cannot_create_a_plain_task(heartbeat):
    from agno.company.routines import _RoutineAuthorization
    from agno.run.authorization import authorization_scope

    _, _, call = heartbeat
    goal = await call("create", name="Bounded proposals")
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    with authorization_scope(lambda: _RoutineAuthorization(None, "routine")):
        with pytest.raises(PermissionError, match="intake_goal_source"):
            await call("create_task", goal_id=goal["id"], title="Plain task", project_id=goal_project["id"])
    assert (await call("list_tasks", goal_id=goal["id"]))[1] == 0


@pytest.mark.asyncio
async def test_intake_proposes_before_project_approval_and_deduplicates_retry(heartbeat, tmp_path):
    _, _, call = heartbeat
    path = tmp_path / "release.md"
    path.write_text("Document the released API")
    goal = await call("create", name="API")
    project = await call("create_project", goal_id=goal["id"], name="Guide")
    project = await call("get_project", project["id"])
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    observed = (await call("read_source", source["id"], "observation"))[0]
    proposal = dict(
        title="Document API",
        brief="Write guide",
        proposal_key="guide",
        evidence_links=[observed["link"]],
        evidence_hashes={observed["link"]: observed["content_hash"]},
    )
    task = await call(
        "intake", source_id=source["id"], run_id="pending-first", proposal=proposal, project_id=project["id"]
    )
    assert task["status"] == "backlog" and task["project_id"] == project["id"]
    assert task["evidence"][0]["run_id"] == "pending-first"
    assert task["evidence"][0]["content_hash"] == observed["content_hash"]
    current = await call("get_project", project["id"])
    assert current["status"] == "proposed" and current["counts"]["tasks"]["backlog"] == 1
    assert current["transitions"] == project["transitions"]
    assert (
        await call(
            "intake", source_id=source["id"], run_id="pending-retry", proposal=proposal, project_id=project["id"]
        )
        == task
    )
    await call("transition_project", project_id=project["id"], target="active", reason="Human approved")
    assert (
        await call(
            "intake", source_id=source["id"], run_id="approved-retry", proposal=proposal, project_id=project["id"]
        )
        == task
    )
    assert await call("get_task", task["id"]) == task
    assert (await call("list_tasks", goal_id=goal["id"]))[1] == 1


@pytest.mark.asyncio
async def test_intake_preserves_proposed_executor_and_project(heartbeat, tmp_path):
    _, _, call = heartbeat
    path = tmp_path / "release.md"
    path.write_text("Document the API")
    goal = await call("create", name="API")
    project = await call("create_project", goal_id=goal["id"], name="Guide")
    await call("transition_project", project_id=project["id"], target="active", reason="Approved")
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    observed = (await call("read_source", source["id"], "observation"))[0]
    proposal = dict(
        title="Document API",
        brief="Write guide",
        proposal_key="guide",
        evidence_links=[observed["link"]],
        evidence_hashes={observed["link"]: observed["content_hash"]},
    )
    task = await call(
        "intake",
        source_id=source["id"],
        run_id="scan",
        proposal=proposal,
        routine_id="reader-routine",
        executor_type="agent",
        executor_id="writer",
        project_id=project["id"],
    )
    assert task["status"] == "backlog"
    assert task["executor_type"] == "agent" and task["executor_id"] == "writer"
    assert task["project_id"] == project["id"]
    assert task["origin"] == "routine" and task["routine_id"] == "reader-routine"
    other = await call("create", name="Other")
    outside = await call("create_project", goal_id=other["id"], name="Outside")
    with pytest.raises(ValueError, match="same Goal"):
        await call("intake", source_id=source["id"], run_id="outside", proposal=proposal, project_id=outside["id"])


@pytest.mark.asyncio
@pytest.mark.parametrize("window", [0, 14])
@pytest.mark.parametrize("legacy", [False, True])
async def test_summary_retention_preserves_delivery_state(heartbeat, monkeypatch, window, legacy):
    import time

    from agno.company.summary import _summary_state_filesystem

    db, _, call = heartbeat
    delivery = AsyncMock()
    monkeypatch.setattr("agno.company.summary.adeliver_summary", delivery)
    goal = await call(
        "create",
        name="Durable reports",
        metadata={"archive_window_days": window, "summary": {"interface": "slack", "destination": "reports"}},
    )
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    await call("create_task", goal_id=goal["id"], title="Task A", project_id=goal_project["id"])
    await call("summarize", goal_id=goal["id"], run_id="first", interfaces=[], narrative="Initial report")
    # Multiple receipts must all survive migration and adjacent-marker parsing.
    await call("summarize", goal_id=goal["id"], run_id="second", interfaces=[], narrative="Second report")
    if legacy:
        await _summary_state_filesystem(db, goal["id"]).adelete("delivery.md")
    now = int(time.time())
    monkeypatch.setattr(time, "time", lambda: now + (window + 1) * 86400)
    refreshed = await call("refresh", goal["id"])
    assert "summary.md" in refreshed["deleted_pages"]
    for run_id in ("first", "second"):
        assert (await call("summarize", goal_id=goal["id"], run_id=run_id, interfaces=[], narrative="Retry"))["quiet"]
    assert delivery.await_count == 2
    with pytest.raises(LookupError):
        await call("read_wiki", goal["id"], "summary.md")
    await call("create_task", goal_id=goal["id"], title="Task B", project_id=goal_project["id"])
    delivery.side_effect = RuntimeError("Transport unavailable")
    with pytest.raises(RuntimeError, match="Transport unavailable"):
        await call("summarize", goal_id=goal["id"], run_id="failed", interfaces=[], narrative="Not delivered")
    monkeypatch.setattr(time, "time", lambda: now + (window + 1) * 2 * 86400)
    assert "summary.md" in (await call("refresh", goal["id"]))["deleted_pages"]
    delivery.side_effect = None
    await call("summarize", goal_id=goal["id"], run_id="recovered", interfaces=[], narrative="Recovered")
    report = delivery.await_args.args[-1]
    assert "Added Task B" in report and "Added Task A" not in report
    wiki = await call("get_wiki", goal["id"])
    assert {page.path for page in await wiki.backend.filesystem.alist()} == {"summary.md"}


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["link", "enable"])
@pytest.mark.parametrize("auto_accept", [False, True])
async def test_routine_creation_recovers_after_storage_failure(heartbeat, monkeypatch, failure, auto_accept):
    import time

    from httpx import ASGITransport, AsyncClient

    from agno.company.execution import _call
    from agno.os import AgentOS, CompanyConfig

    db, _, call = heartbeat
    goal = await call("create", name="Recovered routines")
    app = AgentOS(
        db=db, agents=[Agent(id="reader", telemetry=False)], company=CompanyConfig(), telemetry=False
    ).get_app()
    body = dict(
        goal_id=goal["id"],
        name="refresh",
        template="refresh",
        executor_type="agent",
        executor_id="reader",
        cron_expr="0 * * * *",
    )
    if auto_accept:
        body["auto_accept"] = {
            "executor_type": "agent",
            "executor_id": "reader",
            "limits": {"expires_at": int(time.time()) + 3600},
        }
    method = "add_goal_routine" if failure == "link" else "update_schedule"
    original = getattr(db, method)

    def fail(*args, **kwargs):
        raise RuntimeError("Interrupted creation")

    monkeypatch.setattr(db, method, fail)
    async with AsyncClient(transport=ASGITransport(app, raise_app_exceptions=False), base_url="http://test") as client:
        assert (await client.post("/company/routines", json=body)).status_code == 500
        pending, total = await _call(db, "get_schedules")
        assert total == 1 and not pending[0]["enabled"]
        assert pending[0]["next_run_at"] is None
        assert (await _call(db, "get_schedules", enabled=True))[1] == 0
        monkeypatch.setattr(db, method, original)
        response = await client.post("/company/routines", json=body)
        assert response.status_code == 201, response.text
        assert response.json()["id"] == pending[0]["id"] and response.json()["enabled"] is True
        assert (await call("get", goal["id"]))["metadata"]["routine_ids"] == [pending[0]["id"]]
        assert (await _call(db, "get_schedules"))[1] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("executor_type", ["agent", "team"])
async def test_agent_website_source_reuse_provenance_conflicts_and_archive(heartbeat, monkeypatch, executor_type):
    import json

    from agno.company.execution import _call
    from agno.knowledge.document import Document
    from agno.run.base import RunContext
    from agno.tools.company import CompanyTools

    db, _, call = heartbeat
    goal = await call("create", name="Discovery", user_id="owner")
    toolkit = CompanyTools(db, user_isolation=True)
    agent = SimpleNamespace(id="discoverer")
    context = RunContext(run_id="discovery-run", session_id="session", user_id="owner")

    async def add(**overrides):
        args = dict(
            goal_id=goal["id"],
            reference="https://example.test/release",
            _agno_run_context=context,
        )
        args["_agno_" + executor_type] = agent
        args.update(overrides)
        if isinstance(db, AsyncBaseDb):
            return json.loads(await toolkit.aadd_goal_source(**args))
        return json.loads(await asyncio.to_thread(toolkit.add_goal_source, **args))

    first, second = await asyncio.gather(add(), add())
    assert first["id"] == second["id"]
    assert first["config"]["metadata"] == {executor_type + "_id": "discoverer", "run_id": "discovery-run"}
    context.run_id = "later-run"
    assert (await add())["config"]["metadata"]["run_id"] == "discovery-run"
    with pytest.raises(ValueError, match=first["id"]):
        await add(config={"paths": ["other"]})
    with pytest.raises(PermissionError, match="only website"):
        await call(
            "add_source",
            goal_id=goal["id"],
            type="git",
            reference="/private/repo",
            executor_id="discoverer",
            executor_type=executor_type,
            run_id="discovery-run",
        )
    # Another member's agent may add to the Goal too; the same website reuses the Source.
    context.user_id = "other"
    assert (await add())["id"] == first["id"]
    context.user_id = "owner"
    with pytest.raises(ValueError, match="identity"):
        await add(**{"_agno_" + executor_type: None})
    monkeypatch.setattr(
        "agno.knowledge.reader.website_reader.WebsiteReader.read",
        lambda *args, **kwargs: [Document(content="A released capability needs documentation")],
    )
    await call("browse_source", first["id"], "index")
    assert (await call("get_source", first["id"]))["last_read_at"] is None
    observed = await call("read_source", first["id"], "observed")
    assert observed[0]["content_hash"]
    reused = await add()
    assert reused["last_read_at"] and reused["config"] == first["config"]
    assert (await call("list_sources", goal_id=goal["id"]))[1] == 1
    await call("archive_source", first["id"], user_id="owner")
    with pytest.raises(ValueError, match=first["id"]):
        await add()
    assert (await call("list_sources", goal_id=goal["id"]))[1] == 0
    assert await _call(db, "get_source", first["id"], include_deleted=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("acknowledgment", ["backlog", "ready", "cancelled", "done", "archived"])
async def test_summary_omits_acknowledged_failures(heartbeat, monkeypatch, acknowledgment):
    from agno.company.execution import _call

    db, _, call = heartbeat
    delivery = AsyncMock()
    monkeypatch.setattr("agno.company.summary.adeliver_summary", delivery)
    goal = await call("create", name="Reports", metadata={"summary": {"interface": "slack", "destination": "reports"}})
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    task = await call("create_task", goal_id=goal["id"], title="Recovered work", project_id=goal_project["id"])
    await call(
        "transition_task",
        task_id=task["id"],
        target="ready",
        reason="Accepted",
        executor_type="agent",
        executor_id="reader",
    )
    task = await call("get_task", task["id"])
    started = await _call(db, "start_task_run", task["id"], 1, task["transitions"])
    await _call(
        db, "complete_task_run", task["id"], started["job_id"], {"status": "ERROR", "error": "Historical failure"}
    )
    await call("summarize", goal_id=goal["id"], run_id="failed", interfaces=[], narrative="Failure needs review")
    assert "Historical failure" in delivery.await_args.args[-1]
    if acknowledgment in {"done", "archived"}:
        # The failed run left the Task in review.
        await call("transition_task", task_id=task["id"], target="done", reason="Accepted result")
        if acknowledgment == "archived":
            await call("archive_task", task["id"])
    else:
        if acknowledgment == "ready":
            await call("transition_task", task_id=task["id"], target="backlog", reason="Retry requested")
        kwargs = {"executor_type": "agent", "executor_id": "reader"} if acknowledgment == "ready" else {}
        await call("transition_task", task_id=task["id"], target=acknowledgment, reason="Acknowledged", **kwargs)
    await call("summarize", goal_id=goal["id"], run_id="acknowledged", interfaces=[], narrative="The owner has acted")
    report = delivery.await_args.args[-1]
    assert "No failed Tasks." in report and "Historical failure" not in report


@pytest.mark.asyncio
async def test_concurrent_summary_does_not_redeliver_the_same_delta(heartbeat, monkeypatch):
    import threading

    from agno.fs.errors import VersionConflictError

    db, manager, call = heartbeat
    entered, release = threading.Event(), threading.Event()
    delivered = []

    async def send(*args):
        delivered.append(args[-1])
        entered.set()
        while not release.is_set():
            await asyncio.sleep(0.01)

    monkeypatch.setattr("agno.company.summary.adeliver_summary", send)
    goal = await call("create", name="Reports", metadata={"summary": {"interface": "slack", "destination": "reports"}})
    goal_project = await call("create_project", goal_id=goal["id"], name="Work")
    await call("transition_project", project_id=goal_project["id"], target="active", reason="Approved")
    await call("create_task", goal_id=goal["id"], title="One change", project_id=goal_project["id"])
    first = asyncio.create_task(
        call("summarize", goal_id=goal["id"], run_id="first", interfaces=[], narrative="Changed")
    )
    try:
        assert await asyncio.to_thread(entered.wait, 10)
        with pytest.raises((ValueError, VersionConflictError)):
            await call("summarize", goal_id=goal["id"], run_id="overlap", interfaces=[], narrative="Same change")
    finally:
        release.set()
        await first
    assert len(delivered) == 1
    await call("summarize", goal_id=goal["id"], run_id="later", interfaces=[], narrative="Quiet")
    assert "No Task changes since the last delivered summary" in delivered[-1]


@pytest.mark.asyncio
async def test_goal_metadata_edits_keep_linked_routines(heartbeat):
    db, _, call = heartbeat
    goal = await call("create", name="Docs", metadata={"team": "a"})
    link = db.add_goal_routine(goal["id"], "routine-1")
    if inspect.isawaitable(link):
        await link

    updated = await call("update", goal["id"], metadata={"team": "b", "routine_ids": []})
    assert updated["metadata"]["team"] == "b"
    assert updated["metadata"]["routine_ids"] == ["routine-1"]
    cleared = await call("update", goal["id"], metadata=None)
    assert cleared["metadata"]["routine_ids"] == ["routine-1"]
    renamed = await call("update", goal["id"], name="Docs site")
    assert renamed["metadata"]["routine_ids"] == ["routine-1"]


@pytest.mark.asyncio
async def test_edit_saved_source_with_evidence(heartbeat, tmp_path):
    """Upgrade a reader and proposal saved before Sources had an edit revision."""
    from agno.company.routines import _has_source_evidence
    from agno.utils.string import hash_string_sha256

    db, manager, call = heartbeat
    path = tmp_path / "guide.md"
    path.write_text("# Install\nUse the supported package.")
    goal = await call("create", name="Docs")
    source = await call("create_source", goal_id=goal["id"], type="markdown", reference=str(path))
    source_id = source["id"]
    before = (await call("read_source", source_id, "observe"))[0]
    assert before["content_hash"] == hash_string_sha256(before["content"])
    proposal = dict(
        title="Fix guide",
        brief="Correct the example",
        proposal_key="guide",
        evidence_links=[before["link"]],
        evidence_hashes={before["link"]: before["content_hash"]},
    )
    original = await call("intake", source_id=source_id, proposal=proposal, run_id="observe")

    # The replacement root covers exactly the same link and identical bytes.
    edited = await call("edit_source", source_id, reference=str(tmp_path), config={"paths": [path.name]})
    assert (edited["id"], edited["goal_id"]) == (source_id, goal["id"])
    assert (await call("get_task", original["id"]))["evidence"] == original["evidence"]
    replacement = dict(proposal, proposal_key="another-proposal")
    with pytest.raises(ValueError, match="Proposal evidence changed"):
        await call("intake", source_id=source_id, proposal=replacement, run_id="observe")
    # An already-read proposal racing an edit is checked again inside the Task insert transaction.
    stale = dict(original, id="stale-proposal", dedupe_key="stale")
    if isinstance(db, AsyncBaseDb):
        with pytest.raises(ValueError, match="Proposal evidence changed"):
            await db.create_task(stale, proposal_source=source)
    else:
        with pytest.raises(ValueError, match="Proposal evidence changed"):
            db.create_task(stale, proposal_source=source)
    after = await call("browse_source", source_id, "observe", path=path.name)
    assert after["content_hash"] != before["content_hash"]
    replacement["evidence_hashes"] = {after["link"]: after["content_hash"]}
    saved = await call("intake", source_id=source_id, proposal=replacement, run_id="observe")
    assert saved["id"] != original["id"]

    # This proposal already had a revision when it was created. A later filter edit
    # can confirm its original document without replacing the stored evidence.

    await call("edit_source", source_id, config={})
    assert not await _has_source_evidence(saved, manager)
    reread = await call("browse_source", source_id, "recheck", path=path.name)
    replacement["evidence_hashes"] = {reread["link"]: reread["content_hash"]}
    repeat = await call("intake", source_id=source_id, proposal=replacement, run_id="recheck")
    assert repeat["id"] == saved["id"] and repeat["evidence"] == saved["evidence"]
    assert await _has_source_evidence(repeat, manager)


@pytest.mark.asyncio
@pytest.mark.parametrize("archive_peer", [False, True], ids=["active-peer", "archived-peer"])
async def test_edit_github_source_options_on_a_shared_repository(heartbeat, archive_peer):
    _, _, call = heartbeat
    goal = await call("create", name="SDK")
    source = {"goal_id": goal["id"], "type": "github", "reference": "acme/sdk"}
    issues = await call("create_source", **source, config={"kinds": ["issues"]})
    pulls = await call("create_source", **source, config={"kinds": ["pull_requests"]})
    if archive_peer:
        assert await call("archive_source", pulls["id"])

    edited = await call("edit_source", issues["id"], config={"kinds": ["issues"], "days": 14})
    assert (edited["id"], edited["reference"]) == (issues["id"], "acme/sdk")
    assert edited["config"]["kinds"] == ["issues"] and edited["config"]["days"] == 14
    peer = await call("get_source", pulls["id"], include_deleted=True)
    assert peer["config"] == {"kinds": ["pull_requests"]}
    assert (peer["deleted_at"] is not None) == archive_peer


@pytest.mark.asyncio
@pytest.mark.parametrize("archive_peer", [False, True], ids=["active-peer", "archived-peer"])
async def test_edit_github_source_to_a_shared_repository(heartbeat, archive_peer):
    _, _, call = heartbeat
    goal = await call("create", name="SDK")
    source = {"goal_id": goal["id"], "type": "github"}
    issues = await call("create_source", **source, reference="acme/old")
    peer = await call("create_source", **source, reference="acme/sdk")

    if archive_peer:
        assert await call("archive_source", peer["id"])
    edited = await call("edit_source", issues["id"], reference="acme/sdk")
    assert (edited["id"], edited["reference"]) == (issues["id"], "acme/sdk")
