"""Archive a Goal's Routines while the Goal archive holds its hierarchy lock."""

import asyncio
import os
import time
from typing import Any

from sqlalchemy import MetaData, Table, and_, func, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine

from agno.db.schemas.goals import routine_archived_with_goal
from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID


def shares_goal_transaction(db: Any, scheduler: Any) -> bool:
    if scheduler is db:
        return True
    engine = getattr(scheduler, "db_engine", None)
    if engine is db.db_engine:
        return True
    if engine is None or db.db_engine.dialect.name != "sqlite" or engine.dialect.name != "sqlite":
        return False
    # Separate SQLite adapters for the same file must use the Goal's existing writer.
    left, right = db.db_engine.url.database, engine.url.database
    return bool(left and right and os.path.isfile(left) and os.path.isfile(right) and os.path.samefile(left, right))


def _require_idle(schedule_id: str, started: Any, timeout: int) -> None:
    from agno.scheduler.executor import run_deadline

    if started is not None and (not timeout or run_deadline(started, timeout) >= time.time()):
        raise ValueError(
            f"Routine {schedule_id} is running. Wait for it to finish or cancel it before deleting its Goal."
        )


def archive_goal_schedules(conn: Any, db: Any, goal_id: str) -> None:
    """Archive the Goal's Routines and keep their run history. A Routine a person archived is left as it is."""
    schema = getattr(db, "db_schema", None)
    inspector = inspect(conn)
    if not inspector.has_table(db.schedules_table_name, schema=schema):
        return
    metadata = MetaData(schema=schema)
    schedules = Table(db.schedules_table_name, metadata, autoload_with=conn)
    owner = schedules.c.payload["metadata"]
    # Older Company rows used product_id for the same parent, before the Goal rename.
    goal = func.coalesce(owner["goal_id"].as_string(), owner["product_id"].as_string())
    owned = and_(schedules.c.managed_by == "company", schedules.c.id != COMPANY_AUTOMATION_SCHEDULE_ID, goal == goal_id)
    # A read-only scheduler can serve deployments whose Goals have no Routines.
    if conn.execute(select(schedules.c.id).where(owned).limit(1)).first() is None:
        return
    rows = conn.execute(
        # A no-op write also locks the matching rows on SQLite. A manual dispatch
        # must acquire this same lock before it can insert a running history row.
        schedules.update()
        .where(owned)
        .values(updated_at=schedules.c.updated_at)
        .returning(
            schedules.c.id,
            schedules.c.locked_by,
            schedules.c.locked_at,
            schedules.c.timeout_seconds,
            schedules.c.enabled,
            schedules.c.payload,
        )
    ).all()
    now = int(time.time())
    writes = {}
    for row in rows:
        write = routine_archived_with_goal({"enabled": row.enabled, "payload": row.payload}, goal_id, now)
        if write is not None:
            writes[row.id] = write
    rows = [row for row in rows if row.id in writes]
    if not rows:
        return
    ids = [row.id for row in rows]
    running = {}
    if inspector.has_table(db.schedule_runs_table_name, schema=schema):
        runs = Table(db.schedule_runs_table_name, metadata, autoload_with=conn)
        running = dict(
            conn.execute(
                select(runs.c.schedule_id, func.max(runs.c.triggered_at))
                .where(runs.c.schedule_id.in_(ids), runs.c.status == "running")
                .group_by(runs.c.schedule_id)
            ).all()
        )
    for row in rows:
        _require_idle(row.id, row.locked_at if row.locked_by else None, row.timeout_seconds)
        _require_idle(row.id, running.get(row.id), row.timeout_seconds)
    for row in rows:
        # Archiving with the Goal is not an edit, so the Routine keeps its updated_at.
        conn.execute(schedules.update().where(schedules.c.id == row.id).values(**writes[row.id]))


async def archive_external_goal_schedules(db: Any, goal_id: str) -> None:
    """Finish the scheduler-side archive before the separate Company database commits its own."""
    engine = getattr(db, "db_engine", None)
    if isinstance(engine, AsyncEngine):
        async with engine.begin() as conn:
            await conn.run_sync(archive_goal_schedules, db, goal_id)
    elif isinstance(engine, Engine):

        def archive() -> None:
            with engine.begin() as conn:
                archive_goal_schedules(conn, db, goal_id)

        await asyncio.to_thread(archive)
    else:
        from agno.company.execution import _call
        from agno.scheduler import ScheduleManager

        if not await _call(db, "table_exists", db.schedules_table_name):
            return
        from agno.scheduler.executor import _preserve_updated_at

        manager = ScheduleManager(db)
        now = int(time.time())
        owned = []
        for schedule in await manager.alist_all():
            metadata = (schedule.payload or {}).get("metadata") or {}
            write = routine_archived_with_goal(schedule.to_dict(), goal_id, now)
            if (
                schedule.managed_by == "company"
                and schedule.id != COMPANY_AUTOMATION_SCHEDULE_ID
                and (metadata.get("goal_id") or metadata.get("product_id")) == goal_id
                and write is not None
            ):
                _require_idle(schedule.id, schedule.locked_at if schedule.locked_by else None, schedule.timeout_seconds)
                page = 1
                while True:
                    runs, total = await _call(db, "get_schedule_runs", schedule.id, limit=100, page=page)
                    for run in runs:
                        if run["status"] == "running":
                            _require_idle(schedule.id, run["triggered_at"], schedule.timeout_seconds)
                    if page * 100 >= total:
                        break
                    page += 1
                owned.append((schedule, write))
        for schedule, write in owned:
            preserve = _preserve_updated_at(db, "update_schedule", schedule)
            if await _call(db, "update_schedule", schedule.id, **write, **preserve) is None:
                raise RuntimeError(f"Could not archive Routine {schedule.id}")
