"""Delete a Goal's scheduler records while the Goal archive holds its hierarchy lock."""

import asyncio
import os
import time
from typing import Any

from sqlalchemy import MetaData, Table, and_, func, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine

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


def delete_goal_schedules(conn: Any, db: Any, goal_id: str) -> None:
    """Remove only Company-owned rows, including archived Routines already unlinked from the Goal."""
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
        .returning(schedules.c.id, schedules.c.locked_by, schedules.c.locked_at, schedules.c.timeout_seconds)
    ).all()
    if not rows:
        return
    ids = [row.id for row in rows]
    running = {}
    runs = None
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
    if runs is not None:
        conn.execute(runs.delete().where(runs.c.schedule_id.in_(ids)))
    conn.execute(schedules.delete().where(schedules.c.id.in_(ids)))


async def delete_external_goal_schedules(db: Any, goal_id: str) -> None:
    """Finish the scheduler-side deletion before the separate Company database commits its archive."""
    engine = getattr(db, "db_engine", None)
    if isinstance(engine, AsyncEngine):
        async with engine.begin() as conn:
            await conn.run_sync(delete_goal_schedules, db, goal_id)
    elif isinstance(engine, Engine):

        def delete() -> None:
            with engine.begin() as conn:
                delete_goal_schedules(conn, db, goal_id)

        await asyncio.to_thread(delete)
    else:
        from agno.company.execution import _call
        from agno.scheduler import ScheduleManager

        if not await _call(db, "table_exists", db.schedules_table_name):
            return
        manager = ScheduleManager(db)
        owned = []
        for schedule in await manager.alist_all():
            metadata = (schedule.payload or {}).get("metadata") or {}
            if (
                schedule.managed_by == "company"
                and schedule.id != COMPANY_AUTOMATION_SCHEDULE_ID
                and (metadata.get("goal_id") or metadata.get("product_id")) == goal_id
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
                owned.append(schedule.id)
        for schedule_id in owned:
            if not await manager.adelete(schedule_id):
                raise RuntimeError(f"Could not delete Routine {schedule_id}")
