"""Work lifecycle parity on PostgreSQL and SQLite, sync and native async."""

import asyncio
import inspect
import threading
import time
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from agno.agent import Agent
from agno.company import AsyncCompanyManager, CompanyManager
from agno.db.base import AsyncBaseDb
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.registry import Registry
from agno.team import Team


@pytest_asyncio.fixture(params=["sqlite", "async_sqlite", "postgres", "async_postgres"])
async def db(request, tmp_path):
    backend = request.param
    suffix = uuid4().hex[:12]
    kwargs = {
        "goals_table": "goals_" + suffix,
        "projects_table": "projects_" + suffix,
        "tasks_table": "tasks_" + suffix,
    }
    if "postgres" in backend:
        kwargs.update(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai", db_schema="goals_" + suffix)
        cls = AsyncPostgresDb if backend.startswith("async") else PostgresDb
    else:
        kwargs.update(db_file=str(tmp_path / "goals.db"))
        cls = AsyncSqliteDb if backend.startswith("async") else SqliteDb
    database = cls(**kwargs)
    try:
        yield database
    finally:
        if "postgres" in backend:
            # Only this fixture's randomly named schema is removed.
            if isinstance(database, AsyncBaseDb):
                async with database.db_engine.begin() as conn:
                    await conn.execute(text('DROP SCHEMA IF EXISTS "' + database.db_schema + '" CASCADE'))
            else:
                with database.db_engine.begin() as conn:
                    conn.execute(text('DROP SCHEMA IF EXISTS "' + database.db_schema + '" CASCADE'))
        await call(database.close)


async def call(fn, /, *args, **kwargs):
    result = fn(*args, **kwargs)
    return await result if inspect.isawaitable(result) else result


def manager(db):
    registry = Registry(
        agents=[Agent(id="writer"), Agent(id="current"), Agent(id="stale")], teams=[Team(id="writers", members=[])]
    )
    return AsyncCompanyManager(db, registry) if isinstance(db, AsyncBaseDb) else CompanyManager(db, registry)


@pytest.mark.asyncio
@pytest.mark.parametrize("db", ["postgres", "async_postgres"], indirect=True)
async def test_postgres_acceptance_uses_current_project_after_lock(db, monkeypatch):
    import agno.db.sql.company as company

    m = manager(db)
    goal = await call(m.create, name="Project move race")
    approved = await call(m.create_project, goal_id=goal["id"], name="Approved")
    proposed = await call(m.create_project, goal_id=goal["id"], name="Proposed")
    await call(m.transition_project, project_id=approved["id"], target="active", reason="Approve")
    task = await call(m.create_task, goal_id=goal["id"], project_id=approved["id"], title="Draft")
    accept_args = (task["id"], "ready", "Accept")
    accept_kwargs = {"executor_type": "agent", "executor_id": "writer"}

    if isinstance(db, AsyncPostgresDb):
        paused = asyncio.Event()
        proceed = asyncio.Event()
        original = AsyncSession.run_sync

        async def pause_before_lock(session, fn, *args, **kwargs):
            # The async adapter takes the Goal lock through lock_parent.
            if asyncio.current_task() is acceptance and fn is company.lock_parent:
                paused.set()
                await asyncio.wait_for(proceed.wait(), 10)
            return await original(session, fn, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(AsyncSession, "run_sync", pause_before_lock)
            acceptance = asyncio.create_task(db.transition_task(*accept_args, **accept_kwargs))
            await asyncio.wait_for(paused.wait(), 10)
            moved = await db.update_task(task["id"], project_id=proposed["id"])
            proceed.set()
            with pytest.raises(ValueError, match="Project approval is required"):
                await acceptance
    else:
        paused = threading.Event()
        proceed = threading.Event()
        original = company.lock_goal

        def pause_before_lock(*args, **kwargs):
            if not paused.is_set():
                paused.set()
                assert proceed.wait(10)
            return original(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(company, "lock_goal", pause_before_lock)
            acceptance = asyncio.create_task(asyncio.to_thread(db.transition_task, *accept_args, **accept_kwargs))
            assert await asyncio.to_thread(paused.wait, 10)
            moved = await asyncio.to_thread(db.update_task, task["id"], project_id=proposed["id"])
            proceed.set()
            with pytest.raises(ValueError, match="Project approval is required"):
                await acceptance

    assert moved is not None
    current = await call(db.get_task, task["id"])
    assert current["project_id"] == proposed["id"]
    assert current["status"] == "backlog"


@pytest.mark.asyncio
@pytest.mark.parametrize("db", ["postgres", "async_postgres"], indirect=True)
async def test_postgres_transition_hides_archived_or_other_owner_task(db):
    m = manager(db)
    goal = await call(m.create, name="Archived work")
    project = await call(m.create_project, goal_id=goal["id"], name="Project")
    task = await call(m.create_task, goal_id=goal["id"], project_id=project["id"], title="Draft", user_id="alice")
    assert await call(db.transition_task, task["id"], "cancelled", "Stop", user_id="bob") is None
    await call(m.archive_task, task["id"])
    await call(m.archive_project, project["id"])
    assert await call(db.transition_task, task["id"], "cancelled", "Stop") is None
    assert await call(db.transition_task, task["id"], "cancelled", "Stop", user_id="bob") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("initial_status", ["backlog", "ready"])
async def test_cancelled_project_allows_task_cleanup_only(db, initial_status):
    m = manager(db)
    goal = await call(m.create, name="Rejected plan")
    project = await call(m.create_project, goal_id=goal["id"], name="Draft")
    task = await call(m.create_task, goal_id=goal["id"], project_id=project["id"], title="Work")
    if initial_status == "ready":
        await call(m.transition_project, project_id=project["id"], target="active", reason="Approve")
        task = await call(
            m.transition_task,
            task_id=task["id"],
            target="ready",
            reason="Accept",
            executor_type="agent",
            executor_id="writer",
        )
    await call(m.transition_project, project_id=project["id"], target="cancelled", reason="Reject")

    blocked_target = "ready" if initial_status == "backlog" else "backlog"
    with pytest.raises(ValueError, match="cancelled Project"):
        await call(
            m.transition_task,
            task_id=task["id"],
            target=blocked_target,
            reason="Restart",
            **({"executor_type": "agent", "executor_id": "writer"} if blocked_target == "ready" else {}),
        )
    stored = await call(m.get_task, task["id"])
    assert stored["status"] == initial_status
    assert stored["transitions"] == task["transitions"]

    cleaned = await call(m.transition_task, task_id=task["id"], target="cancelled", reason="Stop")
    assert cleaned["status"] == "cancelled"


@pytest.mark.asyncio
async def test_proposed_project_allows_backlog_task_cancellation(db):
    m = manager(db)
    goal = await call(m.create, name="Draft plan")
    project = await call(m.create_project, goal_id=goal["id"], name="Draft")
    task = await call(m.create_task, goal_id=goal["id"], project_id=project["id"], title="Work")

    cancelled = await call(m.transition_task, task_id=task["id"], target="cancelled", reason="Stop")
    assert cancelled["status"] == "cancelled"


@pytest.mark.asyncio
async def test_cancelled_project_rejects_new_task_run_reservation(db):
    m = manager(db)
    goal = await call(m.create, name="Rejected run")
    project = await call(m.create_project, goal_id=goal["id"], name="Draft")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approve")
    task = await call(m.create_task, goal_id=goal["id"], project_id=project["id"], title="Work")
    ready = await call(
        m.transition_task,
        task_id=task["id"],
        target="ready",
        reason="Accept",
        executor_type="agent",
        executor_id="writer",
    )
    await call(m.transition_project, project_id=project["id"], target="cancelled", reason="Reject")

    assert await call(db.start_task_run, task["id"], 1, ready["transitions"]) is None
    assert await call(m.get_task, task["id"]) == ready


@pytest.mark.asyncio
async def test_cancelled_project_allows_started_task_run_to_finish(db):
    m = manager(db)
    goal = await call(m.create, name="Run in progress")
    project = await call(m.create_project, goal_id=goal["id"], name="Work")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approve")
    task = await call(m.create_task, goal_id=goal["id"], project_id=project["id"], title="Work")
    ready = await call(
        m.transition_task,
        task_id=task["id"],
        target="ready",
        reason="Accept",
        executor_type="agent",
        executor_id="writer",
    )
    running = await call(db.start_task_run, task["id"], 1, ready["transitions"])
    assert running is not None
    await call(m.transition_project, project_id=project["id"], target="cancelled", reason="Stop")

    completed = await call(db.complete_task_run, task["id"], running["job_id"], {"status": "COMPLETED"})
    assert completed is not None
    assert completed["status"] == "in_review"


@pytest.mark.asyncio
async def test_lifecycle_and_owner_guards(db):
    m = manager(db)
    assert await call(m.list_tasks) == ([], 0)
    parent = await call(m.create, name="SDK", user_id="alice")
    project = await call(m.create_project, goal_id=parent["id"], name="Release", user_id="alice")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    record = await call(
        m.create_task,
        goal_id=parent["id"],
        title="Ship",
        user_id="alice",
        scoped_user_id="alice",
        project_id=project["id"],
    )
    rid = record["id"]
    assert record["status"] == "backlog"
    assert await call(m.get_task, rid, user_id="bob") is None
    assert await call(m.update_task, rid, user_id="bob", brief="No") is None
    assert await call(m.archive_task, rid, user_id="bob") is False
    assert await call(m.transition_task, task_id=rid, target="cancelled", reason="Stop", user_id="bob") is None
    changed = await call(m.update_task, rid, brief="Changed")
    assert changed["brief"] == "Changed"
    assert changed["updated_at"] >= record["created_at"]
    with pytest.raises(ValueError):
        await call(m.transition_task, task_id=rid, target="done", reason="Skip")
    with pytest.raises(ValueError):
        await call(m.transition_task, task_id=rid, target="cancelled", reason=" ")
    states = ["ready", "in_progress", "in_review", "done"]
    for state in states:
        kwargs = {"executor_type": "agent", "executor_id": "writer"} if state == "ready" else {}
        result = await call(
            m.transition_task, task_id=rid, target=state, reason="Reviewed", accepted_by="reviewer", **kwargs
        )
        assert result["status"] == state
    assert [entry["target"] for entry in result["transitions"]] == states
    assert all(entry["user_id"] == "reviewer" for entry in result["transitions"])
    done = result
    result = await call(m.transition_task, task_id=rid, target="cancelled", reason="Withdrawn", accepted_by="reviewer")
    assert result["status"] == "cancelled"
    assert [entry["target"] for entry in result["transitions"]] == states + ["cancelled"]
    assert result["transitions"][-1]["from"] == "done" and result["transitions"][-1]["user_id"] == "reviewer"
    for kept in ("executor_type", "executor_id", "accepted_by", "accepted_at", "result"):
        assert result[kept] == done[kept]
    with pytest.raises(ValueError):
        await call(m.transition_task, task_id=rid, target="cancelled", reason="Again")
    assert await call(m.restore_task, rid) is None
    assert await call(m.archive_task, rid)
    assert await call(m.get_task, rid) is None
    assert await call(m.update_task, rid, brief="Deleted") is None
    assert await call(m.get_task, rid, include_deleted=True)
    assert (await call(m.list_tasks))[1] == 0
    assert (await call(m.list_tasks, include_deleted=True))[1] == 1
    assert await call(m.restore_task, rid, user_id="bob") is None
    assert (await call(m.restore_task, rid))["status"] == "cancelled"
    assert await call(m.get_task, "missing") is None
    assert await call(m.transition_task, task_id="missing", target="cancelled", reason="Missing") is None


@pytest.mark.asyncio
async def test_filters_and_stable_paging(db):
    m = manager(db)
    parents = [await call(m.create, name="A"), await call(m.create, name="B")]
    now = int(time.time())
    for i, owner in enumerate(["alice", "bob", "alice", None, "alice", "bob"]):
        await call(
            db.create_task,
            {
                "id": str(i),
                "goal_id": parents[i % 2]["id"],
                "title": "Same",
                "status": "backlog",
                "user_id": owner,
                "created_at": now,
                "transitions": [],
            },
        )
    await call(m.transition_task, task_id="0", target="cancelled", reason="Stop")
    pages = [await call(m.list_tasks, user_id="alice", status="backlog", limit=1, page=p) for p in [1, 2]]
    assert [p[1] for p in pages] == [2, 2]
    assert [p[0][0]["id"] for p in pages] == ["4", "2"]
    assert (await call(m.list_tasks, goal_id=parents[1]["id"]))[1] == 3
    assert (await call(m.list_tasks, status="cancelled"))[1] == 1
    assert (await call(m.list_tasks, user_id="absent")) == ([], 0)


@pytest.mark.asyncio
async def test_validation_parent_visibility_and_immutable_fields(db):
    m = manager(db)
    parent = await call(m.create, name="SDK", user_id="alice")
    project = await call(m.create_project, goal_id=parent["id"], name="Release", user_id="alice")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    with pytest.raises(LookupError):
        await call(
            m.create_task,
            goal_id=parent["id"],
            title="Hidden",
            user_id="bob",
            scoped_user_id="bob",
            project_id=project["id"],
        )
    project = await call(m.create_project, goal_id=parent["id"], name="Release", user_id="alice")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    record = await call(m.create_task, goal_id=parent["id"], title="Work", project_id=project["id"])
    for fields in [
        {"status": "done"},
        {"id": "other"},
        {"goal_id": "other"},
        {"created_at": 0},
        {"deleted_at": 1},
        {"title": None},
        {"brief": []},
    ]:
        with pytest.raises(ValueError):
            await call(m.update_task, record["id"], **fields)
        with pytest.raises(ValueError):
            await call(db.update_task, record["id"], **fields)
    for kwargs in [{"limit": 0}, {"page": 0}]:
        with pytest.raises(ValueError):
            await call(m.list_tasks, **kwargs)
        with pytest.raises(ValueError):
            await call(db.get_tasks, **kwargs)


@pytest.mark.asyncio
async def test_custom_table_migrations_and_configuration_roundtrip(db):
    m = manager(db)
    parent = await call(m.create, name="SDK")
    project = await call(m.create_project, goal_id=parent["id"], name="Release", user_id="alice")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    record = await call(
        m.create_task, goal_id=parent["id"], title="Roundtrip", user_id="alice", project_id=project["id"]
    )
    assert await call(db.table_exists, db.tasks_table_name)
    assert not await call(db.table_exists, "agno_company_tasks")
    assert await call(db.get_latest_schema_version, db.tasks_table_name)
    data = db.to_dict()
    assert data["tasks_table"] == db.tasks_table_name
    reopened = type(db).from_dict(data)
    try:
        assert reopened.tasks_table_name == db.tasks_table_name
        assert await call(reopened.get_task, record["id"], user_id="alice") == record
    finally:
        await call(reopened.close)


@pytest.mark.asyncio
async def test_task_acceptance_and_project_consistency(db):
    m = manager(db)
    a = await call(m.create, name="A")
    b = await call(m.create, name="B")
    project = await call(m.create_project, goal_id=b["id"], name="Other")
    with pytest.raises(ValueError):
        await call(m.create_task, goal_id=a["id"], title="Wrong", project_id=project["id"])
    own_project = await call(m.create_project, goal_id=a["id"], name="Release")
    await call(m.transition_project, project_id=own_project["id"], target="active", reason="Approved")
    task = await call(m.create_task, goal_id=a["id"], title="Work", project_id=own_project["id"])
    with pytest.raises(ValueError):
        await call(m.update_task, task["id"], project_id=project["id"])
    ready = await call(
        m.transition_task,
        task_id=task["id"],
        target="ready",
        reason="Accepted",
        accepted_by="alice",
        executor_type="team",
        executor_id="writers",
    )
    assert ready["accepted_by"] == "alice"
    assert ready["accepted_at"] >= task["created_at"]
    with pytest.raises(ValueError, match="Backlog"):
        await call(m.update_task, task["id"], executor_id="stale")
    assert await call(db.update_task, task["id"], executor_id="stale") is None
    backlog = await call(m.transition_task, task_id=task["id"], target="backlog", reason="Rescope", accepted_by="alice")
    # The acceptance is withdrawn. The Task keeps its executor, as the one it suggests.
    assert backlog["accepted_at"] is None and backlog["accepted_by"] is None
    assert (backlog["executor_type"], backlog["executor_id"]) == ("team", "writers")
    assert (await call(m.update_task, task["id"], brief="Changed"))["brief"] == "Changed"


STAGES = ["backlog", "ready", "in_progress", "in_review", "done", "cancelled"]
STRUCTURAL = [{"executor_id": "stale"}, {"evidence": [{"url": "https://example.test"}]}, {"executor_type": "team"}]


async def task_at(m, stage):
    goal = await call(m.create, name="SDK")
    project = await call(m.create_project, goal_id=goal["id"], name="Release")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    task = await call(m.create_task, goal_id=goal["id"], title="Original", brief="Body", project_id=project["id"])
    if stage == "cancelled":
        return await call(m.transition_task, task_id=task["id"], target="cancelled", reason="Stop"), project
    for target in ["ready", "in_progress", "in_review", "done"][: STAGES.index(stage)]:
        kwargs = {"executor_type": "agent", "executor_id": "writer"} if target == "ready" else {}
        task = await call(m.transition_task, task_id=task["id"], target=target, reason="Move", **kwargs)
    return task, project


def content_only(row):
    return {k: v for k, v in row.items() if k not in {"title", "brief", "updated_at"}}


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", STAGES)
async def test_title_edits_at_every_stage_and_the_manager_edits_a_brief_only_in_backlog(db, stage, monkeypatch):
    m = manager(db)
    task, _ = await task_at(m, stage)
    monkeypatch.setattr(time, "time", lambda: 2_000_000_000)
    if stage == "backlog":
        edited = await call(m.update_task, task["id"], title="Retitled", brief="Rewritten")
        assert (edited["title"], edited["brief"], edited["updated_at"]) == ("Retitled", "Rewritten", 2_000_000_000)
    else:
        for fields in [{"brief": "Rewritten"}, {"brief": None}, {"title": "Retitled", "brief": "Rewritten"}]:
            with pytest.raises(ValueError, match="^Accepted task scope requires a return to Backlog$"):
                await call(m.update_task, task["id"], **fields)
        assert await call(m.get_task, task["id"]) == task
        # The stored brief sent with a new title is not a brief edit, however it is spaced.
        edited = await call(m.update_task, task["id"], title="Retitled", brief=" Body\n")
        assert (edited["title"], edited["brief"], edited["updated_at"]) == ("Retitled", "Body", 2_000_000_000)
    assert content_only(edited) == content_only(task)
    # The store writes what it is given; the manager decides what an accepted Task accepts.
    for fields in [{"title": "Storage title"}, {"brief": "Storage brief"}, {"brief": None}]:
        direct = await call(db.update_task, task["id"], **fields)
        assert direct is not None and content_only(direct) == content_only(task)
        assert {k: direct[k] for k in fields} == fields
    twice = await call(m.update_task, task["id"], title="Again")
    assert twice["title"] == "Again" and twice["brief"] is None and content_only(twice) == content_only(task)
    assert (await call(m.update_task, "missing", title="Nope")) is None
    assert (await call(db.update_task, "missing", title="Nope")) is None
    with pytest.raises(ValueError, match="title"):
        await call(m.update_task, task["id"], title=" ")
    assert (await call(m.get_task, task["id"]))["title"] == "Again"


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", STAGES)
async def test_expected_status_makes_the_content_write_conditional(db, stage):
    m = manager(db)
    task, _ = await task_at(m, stage)
    stale = "ready" if stage == "backlog" else "backlog"
    assert await call(db.update_task, task["id"], expected_status=stale, title="Stale", brief="Stale") is None
    assert await call(m.update_task, task["id"], expected_status=stale, title="Stale") is None
    if stage == "backlog":
        assert await call(m.update_task, task["id"], expected_status=stale, title="Stale", brief="Stale") is None
    else:
        # The manager refuses a brief outside Backlog before the store compares the stage.
        with pytest.raises(ValueError, match="^Accepted task scope requires a return to Backlog$"):
            await call(m.update_task, task["id"], expected_status=stale, title="Stale", brief="Stale")
    assert await call(m.get_task, task["id"]) == task
    assert await call(m.update_task, task["id"], expected_status=stage, title="Fresh") is not None
    assert (await call(m.get_task, task["id"]))["title"] == "Fresh"
    assert (await call(db.update_task, task["id"], expected_status=stage, brief="Direct"))["brief"] == "Direct"
    if stage == "backlog":
        assert (await call(m.update_task, task["id"], brief="Human"))["brief"] == "Human"


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", STAGES[1:])
@pytest.mark.parametrize("structural", STRUCTURAL, ids=lambda f: next(iter(f)))
async def test_structural_edit_outside_backlog_stays_refused_and_mixed_edit_is_atomic(db, stage, structural):
    m = manager(db)
    task, project = await task_at(m, stage)
    other = await call(m.create_project, goal_id=task["goal_id"], name="Other")
    await call(m.transition_project, project_id=other["id"], target="active", reason="Approved")
    # A change of Project alone is allowed in some stages. Together with a structural field it is not.
    for fields in [structural, {**structural, "project_id": other["id"]}]:
        with pytest.raises(ValueError, match="Backlog"):
            await call(m.update_task, task["id"], **fields)
        with pytest.raises(ValueError, match="Backlog"):
            await call(m.update_task, task["id"], title="Mixed", brief="Mixed", **fields)
        assert await call(db.update_task, task["id"], **fields) is None
        assert await call(db.update_task, task["id"], title="Mixed", brief="Mixed", **fields) is None
    assert await call(m.get_task, task["id"]) == task


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", STAGES[1:])
async def test_a_project_move_outside_backlog_follows_the_stage(db, stage):
    from agno.db.schemas.tasks import MOVABLE_TASK_STATUSES, TASK_MOVE_REFUSAL

    m = manager(db)
    task, project = await task_at(m, stage)
    other = await call(m.create_project, goal_id=task["goal_id"], name="Other")
    # An accepted Task does not move into a Project nobody approved, whatever its stage.
    with pytest.raises(ValueError):
        await call(m.update_task, task["id"], moved_by="alice", project_id=other["id"])
    assert await call(m.get_task, task["id"]) == task
    await call(m.transition_project, project_id=other["id"], target="active", reason="Approved")
    if stage not in MOVABLE_TASK_STATUSES:
        with pytest.raises(ValueError) as refused:
            await call(m.update_task, task["id"], moved_by="alice", project_id=other["id"])
        assert str(refused.value) == TASK_MOVE_REFUSAL[stage]
        # The storage layer changes nothing in this stage, as for any other frozen field.
        assert await call(db.update_task, task["id"], moved_by="alice", project_id=other["id"]) is None
        assert await call(m.get_task, task["id"]) == task
        return
    moved = await call(m.update_task, task["id"], moved_by="alice", project_id=other["id"])
    entry = moved["transitions"][-1]
    assert (entry["action"], entry["user_id"], entry["project"]) == (
        "move",
        "alice",
        {"from": project["id"], "to": other["id"]},
    )
    assert moved["transitions"][:-1] == task["transitions"]
    for key in ("status", "brief", "executor_type", "executor_id", "accepted_by", "goal_id"):
        assert moved[key] == task[key], key
    assert moved["project_id"] == other["id"]


@pytest.mark.asyncio
async def test_archived_task_and_archived_parent_still_refuse_content_edits(db):
    m = manager(db)
    task, project = await task_at(m, "done")
    assert await call(m.archive_task, task["id"])
    assert await call(m.update_task, task["id"], title="Archived") is None
    assert await call(db.update_task, task["id"], title="Archived") is None
    await call(m.restore_task, task["id"])
    assert await call(m.archive_project, project["id"])
    assert await call(m.update_task, task["id"], title="Archived parent") is None
    with pytest.raises(ValueError, match="archived"):
        await call(db.update_task, task["id"], title="Archived parent")


@pytest.mark.asyncio
async def test_a_transition_applies_only_to_the_stage_and_run_the_caller_observed(db):
    m = manager(db)
    task, _ = await task_at(m, "ready")
    running = await call(db.start_task_run, task["id"], 1, task["transitions"])
    reviewed = await call(db.complete_task_run, task["id"], running["job_id"], {"status": "COMPLETED"})
    assert reviewed["status"] == "in_review"
    observed = dict(expected_status="in_review", expected_job_id=reviewed["job_id"])

    # A caller that observed another stage, or another run, changes nothing.
    for stale in ({**observed, "expected_status": "ready"}, {**observed, "expected_job_id": "another-run"}):
        assert await call(db.transition_task, task["id"], "done", "Stale", **stale) is None
        assert await call(m.transition_task, task_id=task["id"], target="done", reason="Stale", **stale) is None
    assert (await call(db.get_task, task["id"]))["status"] == "in_review"

    done = await call(m.transition_task, task_id=task["id"], target="done", reason="Good", **observed)
    assert done["status"] == "done"
    # A second reviewer who observed the same review cannot send the finished Task back, even in the same second.
    executor = {"executor_type": "agent", "executor_id": "writer"}
    assert (
        await call(m.transition_task, task_id=task["id"], target="ready", reason="Redo", **executor, **observed) is None
    )
    saved = await call(db.get_task, task["id"])
    assert (saved["status"], saved["transitions"][-1]["reason"]) == ("done", "Good")


@pytest.mark.asyncio
async def test_stale_acceptance_cannot_overwrite_a_backlog_roundtrip(db, monkeypatch):
    import agno.db.schemas.tasks as task_schema

    m = manager(db)
    parent = await call(m.create, name="SDK")
    project = await call(m.create_project, goal_id=parent["id"], name="Release")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    task = await call(m.create_task, goal_id=parent["id"], title="Work", project_id=project["id"])
    if isinstance(db, (PostgresDb, AsyncPostgresDb)):
        import agno.db.sql.company as company

        if isinstance(db, AsyncPostgresDb):
            paused = asyncio.Event()
            proceed = asyncio.Event()
            attempted = asyncio.Event()
            original_run_sync = AsyncSession.run_sync
            second = None

            async def hold_first_transition(session, fn, *args, **kwargs):
                if asyncio.current_task() is first and fn is company.require_project:
                    paused.set()
                    await asyncio.wait_for(proceed.wait(), 5)
                if asyncio.current_task() is second and fn is company.lock_parent:
                    attempted.set()
                return await original_run_sync(session, fn, *args, **kwargs)

            with monkeypatch.context() as patch:
                patch.setattr(AsyncSession, "run_sync", hold_first_transition)
                first = asyncio.create_task(
                    m.transition_task(
                        task_id=task["id"],
                        target="ready",
                        reason="Current",
                        executor_type="agent",
                        executor_id="current",
                    )
                )
                await asyncio.wait_for(paused.wait(), 5)
                second = asyncio.create_task(m.transition_task(task_id=task["id"], target="backlog", reason="Rescope"))
                await asyncio.wait_for(attempted.wait(), 5)
                with pytest.raises(asyncio.TimeoutError):
                    await asyncio.wait_for(asyncio.shield(second), 0.05)
                proceed.set()
                accepted = await first
                returned = await asyncio.wait_for(second, 5)
        else:
            from concurrent.futures import ThreadPoolExecutor

            original = task_schema.task_transition_fields
            original_lock = company.lock_goal
            owner = threading.current_thread()
            attempted = threading.Event()

            def tracked_lock(*args, **kwargs):
                if threading.current_thread() is not owner:
                    attempted.set()
                return original_lock(*args, **kwargs)

            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = None

                def start_competing_move(existing, *args, **kwargs):
                    nonlocal pending
                    if pending is None:
                        pending = pool.submit(m.transition_task, task_id=task["id"], target="backlog", reason="Rescope")
                        assert attempted.wait(5)
                        assert not pending.done()
                    return original(existing, *args, **kwargs)

                with monkeypatch.context() as patch:
                    patch.setattr(task_schema, "task_transition_fields", start_competing_move)
                    patch.setattr(company, "lock_goal", tracked_lock)
                    accepted = m.transition_task(
                        task_id=task["id"],
                        target="ready",
                        reason="Current",
                        executor_type="agent",
                        executor_id="current",
                    )
                assert pending is not None
                returned = pending.result(timeout=5)
        assert accepted["status"] == "ready" and returned["status"] == "backlog"
        saved = await call(m.get_task, task["id"])
        # The return to Backlog keeps the executor of the acceptance it withdrew, never the stale one
        assert saved["status"] == "backlog" and saved["executor_id"] == "current"
        assert [entry["reason"] for entry in saved["transitions"]] == ["Current", "Rescope"]
        return
    # Capture the observed row at the SQL validation boundary. The later writer
    # sees Backlog again, but must not overwrite the intervening history.
    original = task_schema.task_transition_fields
    if isinstance(db, AsyncBaseDb):
        # Native async concurrency is covered by the same SQL predicate. Use
        # two async transactions below instead of reentering the event loop.
        observed = asyncio.Event()
        resume = asyncio.Event()
        first = True
        original_execute = db.async_session_factory.class_.execute

        async def execute(session, statement, *args, **kwargs):
            nonlocal first
            # Pause the transition transaction, not preliminary manager validation.
            in_transition = session.in_transaction()
            result = await original_execute(session, statement, *args, **kwargs)
            if (
                first
                and in_transition
                and statement.is_select
                and getattr(statement, "selected_columns", None) is not None
                and "executor_type" in statement.selected_columns
            ):
                first = False
                observed.set()
                await resume.wait()
            return result

        monkeypatch.setattr(db.async_session_factory.class_, "execute", execute)
        pending = asyncio.create_task(
            m.transition_task(
                task_id=task["id"], target="ready", reason="Stale", executor_type="agent", executor_id="stale"
            )
        )
        await asyncio.wait_for(observed.wait(), timeout=5)
        await m.transition_task(
            task_id=task["id"], target="ready", reason="Current", executor_type="agent", executor_id="current"
        )
        await m.transition_task(task_id=task["id"], target="backlog", reason="Rescope")
        resume.set()
        assert await asyncio.wait_for(pending, timeout=5) is None
    else:
        first = True

        def intervening(existing, *args, **kwargs):
            nonlocal first
            if first:
                first = False
                from concurrent.futures import ThreadPoolExecutor

                # Sync adapters use thread-scoped Sessions; the competing writer
                # needs its own thread to represent a separate transaction.
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(
                        m.transition_task,
                        task_id=task["id"],
                        target="ready",
                        reason="Current",
                        executor_type="agent",
                        executor_id="current",
                    ).result(timeout=5)
                    pool.submit(m.transition_task, task_id=task["id"], target="backlog", reason="Rescope").result(
                        timeout=5
                    )
            return original(existing, *args, **kwargs)

        monkeypatch.setattr(task_schema, "task_transition_fields", intervening)
        assert (
            m.transition_task(
                task_id=task["id"], target="ready", reason="Stale", executor_type="agent", executor_id="stale"
            )
            is None
        )
    saved = await call(m.get_task, task["id"])
    # The return to Backlog keeps the executor of the acceptance it withdrew, never the stale one
    assert saved["status"] == "backlog" and saved["executor_id"] == "current"
    assert [entry["reason"] for entry in saved["transitions"]] == ["Current", "Rescope"]


@pytest.mark.asyncio
@pytest.mark.parametrize("resource", ["projects", "tasks"])
@pytest.mark.parametrize("isolation", [False, True])
async def test_http_collaborative_work_and_shared_deletion(db, resource, isolation):
    import jwt
    from httpx import ASGITransport, AsyncClient

    from agno.os import AgentOS, CompanyConfig
    from agno.os.config import AuthorizationConfig

    secret = "company-shared-work-tests"
    os_id = "company-shared-work"

    def headers(user):
        token = jwt.encode(
            {
                "sub": user,
                "aud": os_id,
                "scopes": [resource + ":read", resource + ":write", resource + ":delete", "agents:writer:run"],
                "exp": int(time.time()) + 3600,
                "iat": int(time.time()),
            },
            secret,
            algorithm="HS256",
        )
        return {"Authorization": "Bearer " + token}

    m = manager(db)
    goal = await call(m.create, name="Shared", user_id="alice")
    project = await call(m.create_project, goal_id=goal["id"], name="Shared project", user_id="alice")
    if resource == "tasks":
        await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    app = AgentOS(
        agents=[Agent(id="writer")],
        id=os_id,
        db=db,
        company=CompanyConfig(),
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[secret], algorithm="HS256", user_isolation=isolation
        ),
    ).get_app()
    field = "title" if resource == "tasks" else "name"
    initial_status = "backlog" if resource == "tasks" else "proposed"
    root = "/company/" + resource
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = {"goal_id": goal["id"], field: "Work"}
        if resource == "tasks":
            body["project_id"] = project["id"]
        # A writer may propose its own work under another owner's shared parent.
        response = await client.post(root, json=body, headers=headers("bob"))
        assert response.status_code == 201, response.text
        own = response.json()
        assert own["user_id"] == "bob" and own["status"] == initial_status
        other = (
            project
            if resource == "projects"
            else await call(
                m.create_task, goal_id=goal["id"], title="Alice task", user_id="alice", project_id=project["id"]
            )
        )
        path = root + "/" + other["id"]
        assert (await client.get(path, headers=headers("bob"))).status_code == 200
        pages = [
            (
                await client.get(
                    root, params={"status": initial_status, "limit": 1, "page": page}, headers=headers("bob")
                )
            ).json()
            for page in (1, 2)
        ]
        assert all(page["meta"]["total_count"] == 2 for page in pages)
        assert {page["data"][0]["id"] for page in pages} == {own["id"], other["id"]}
        assert (await client.patch(path, json={field: "Renamed"}, headers=headers("bob"))).status_code == 200
        if resource == "tasks":
            # Collaborators can assign another creator's Task to a shared Project.
            own_path = path
            # Taken out of its Project, the Task moves to the Default Project and keeps its Goal.
            loose = await client.patch(own_path, json={"project_id": None}, headers=headers("bob"))
            assert loose.status_code == 200, loose.text
            assert (loose.json()["project_id"], loose.json()["goal_id"]) == ("default", own["goal_id"])
            assert (
                await client.patch(own_path, json={"project_id": project["id"]}, headers=headers("bob"))
            ).status_code == 200
            target = {"target": "ready", "executor_type": "agent", "executor_id": "writer", "reason": "Accept"}
        else:
            target = {"target": "active", "reason": "Accept"}
        accepted = await client.post(path + "/transitions", json=target, headers=headers("bob"))
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["user_id"] == "alice"
        assert accepted.json()["transitions"][-1]["user_id"] == "bob"
        if resource == "tasks":
            assert accepted.json()["accepted_by"] == "bob"
            assert (await client.patch(path, json={"executor_id": "other"}, headers=headers("bob"))).status_code == 409
            returned = await client.post(
                path + "/transitions", json={"target": "backlog", "reason": "Clarify scope"}, headers=headers("bob")
            )
            assert returned.status_code == 200
            assert returned.json()["accepted_by"] is None
            assert (await client.patch(path, json={field: "Rescoped"}, headers=headers("bob"))).status_code == 200
        cancelled = await client.post(
            path + "/transitions", json={"target": "cancelled", "reason": "Stop"}, headers=headers("bob")
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["transitions"][-1]["user_id"] == "bob"
        assert (await client.post(path + "/archive", headers=headers("alice"))).status_code == 200
        assert (await client.get(path, headers=headers("bob"))).status_code == 404
        assert (await client.get(path, params={"include_deleted": True}, headers=headers("bob"))).status_code == 200
        # Archive and restore need only the delete scope; the creator stays recorded.
        restored = await client.post(path + "/restore", headers=headers("bob"))
        assert restored.status_code == 200, restored.text
        assert restored.json()["user_id"] == "alice"
        assert (await client.patch(root + "/missing", json={field: "No"}, headers=headers("bob"))).status_code == 404


@pytest.mark.asyncio
async def test_the_store_refuses_an_automatic_acceptance_past_the_routines_open_limit(db):
    from agno.db.schemas.tasks import OpenTaskLimitError

    m = manager(db)
    goal = await call(m.create, name="SDK")
    project = await call(m.create_project, goal_id=goal["id"], name="Release")
    await call(m.transition_project, project_id=project["id"], target="active", reason="Approved")
    tasks = [
        await call(
            m.create_task,
            goal_id=goal["id"],
            title=f"Task {n}",
            project_id=project["id"],
            origin="routine",
            routine_id="routine" if n < 3 else "other-routine",
        )
        for n in range(4)
    ]
    receipt = {"routine_id": "routine", "policy": "version", "max_open": 1}

    async def accept(task, auto_accept):
        return await call(
            db.transition_task,
            task["id"],
            "ready",
            "Authorized Routine proposal",
            executor_type="agent",
            executor_id="writer",
            expected_updated_at=task["updated_at"],
            auto_accept=auto_accept,
        )

    first = await accept(tasks[0], receipt)
    assert first["status"] == "ready" and first["transitions"][-1]["auto_accept"] == receipt
    with pytest.raises(OpenTaskLimitError, match="^Routine has 1 Tasks open, its limit"):
        await accept(tasks[1], receipt)
    assert (await call(db.get_task, tasks[1]["id"]))["status"] == "backlog"
    # Another Routine's Tasks do not count, and a receipt with no bound is not counted at all.
    assert (await accept(tasks[3], {**receipt, "routine_id": "other-routine"}))["status"] == "ready"
    assert (await accept(tasks[2], {"routine_id": "routine", "policy": "version"}))["status"] == "ready"
    # A finished Task makes room.
    for target in ("cancelled",):
        await call(db.transition_task, first["id"], target, "Not needed")
        await call(db.transition_task, tasks[2]["id"], target, "Not needed")
    assert (await accept(tasks[1], receipt))["status"] == "ready"
