"""Finding transactions shared by SQLite and PostgreSQL."""

import time

from sqlalchemy import func, select

from agno.db.sql.company import active_parents, lock_goal


def insert_finding(session, goals, table, sources, data):
    # All writers, including Goal archive, take this lock before checking the key and run limit.
    goal_id = data["goal_id"]
    lock_goal(session, goals, goal_id)
    existing = (
        session.execute(select(table).where(table.c.goal_id == goal_id, table.c.key == data["key"])).mappings().first()
    )
    if existing:
        return dict(existing), False
    schedule_run_id = data.get("schedule_run_id")
    if schedule_run_id is not None:
        # Members and steps of a Routine share the same allowance.
        scope = (table.c.goal_id == goal_id) & (table.c.schedule_run_id == schedule_run_id)
    else:
        # A single agent run can report on several Goals. SQLite already holds a write lock.
        run_id = data["run_id"]
        if session.get_bind().dialect.name == "postgresql":
            session.execute(select(func.pg_advisory_xact_lock(func.hashtext("finding:" + run_id))))
        scope = table.c.schedule_run_id.is_(None) & (table.c.run_id == run_id)
    count = session.scalar(select(func.count()).select_from(table).where(scope))
    if count >= 3:
        return None, False

    ids = {item["source_id"] for item in data["evidence"]}
    if not ids or sources is None:
        raise ValueError("A Finding requires evidence")
    active = select(sources.c.id).where(
        sources.c.goal_id == goal_id, sources.c.deleted_at.is_(None), sources.c.id.in_(ids)
    )
    if set(session.scalars(active)) != ids:
        raise ValueError("Finding evidence must come from active Sources on this Goal")
    # New discoveries start pending. Omit the JSON column so the database stores SQL NULL.
    data = {k: v for k, v in data.items() if k not in ("delivery", "acknowledged_at", "acknowledged_by")}
    row = session.execute(table.insert().values(**data).returning(table)).mappings().one()
    return dict(row), True


def list_findings(session, goals, table, goal_id, acknowledged, pending_only, limit, page):
    if page < 1 or (limit is not None and limit < 1):
        raise ValueError("limit and page must be positive")
    query = active_parents(select(table), table, goals)
    if goal_id is not None:
        query = query.where(table.c.goal_id == goal_id)
    if pending_only:
        query = query.where(table.c.acknowledged_at.is_(None), table.c.delivery.is_(None))
    if acknowledged is not None:
        column = table.c.acknowledged_at
        query = query.where(column.is_not(None) if acknowledged else column.is_(None))
    query = query.order_by(table.c.created_at.desc(), table.c.id.desc())
    if limit is None:
        rows = [dict(row) for row in session.execute(query).mappings()]
        return rows, len(rows)
    total = session.scalar(query.with_only_columns(func.count()).order_by(None).select_from(table))
    rows = session.execute(query.limit(limit).offset((page - 1) * limit)).mappings()
    return [dict(row) for row in rows], total


def read_finding(session, goals, table, finding_id):
    query = active_parents(select(table).where(table.c.id == finding_id), table, goals)
    row = session.execute(query).mappings().first()
    return dict(row) if row else None


def _acknowledge(session, goals, table, where, user_id):
    # Record only the first acknowledgement, even when two people click together.
    stmt = table.update().where(where, table.c.acknowledged_at.is_(None))
    return session.execute(
        active_parents(stmt, table, goals).values(acknowledged_at=int(time.time()), acknowledged_by=user_id)
    ).rowcount


def acknowledge_goal_findings(session, goals, table, goal_id, user_id, finding_id):
    where = table.c.goal_id == goal_id
    if finding_id is not None:
        where &= table.c.id == finding_id
    return _acknowledge(session, goals, table, where, user_id)


def acknowledge_finding(session, goals, table, finding_id, user_id):
    _acknowledge(session, goals, table, table.c.id == finding_id, user_id)
    return read_finding(session, goals, table, finding_id)


def record_finding_delivery(session, goals, table, finding_id, delivery):
    from agno.company.findings import FindingDelivery

    # Slack may confirm a send after the Goal was archived. Keep its receipt through restore.
    receipt = FindingDelivery.model_validate(delivery).model_dump()
    stmt = table.update().where(table.c.id == finding_id, table.c.delivery.is_(None))
    session.execute(stmt.values(delivery=receipt))
    return read_finding(session, goals, table, finding_id)
