"""Statements for the trigger events table, shared by the PostgreSQL and SQLite adapters."""

import time
from typing import Any, Dict, List, Optional, Union

from sqlalchemy import func, select

# Columns a caller may change after an event is recorded.
UPDATABLE = frozenset({"status", "reason", "run_id", "session_id", "event", "updated_at"})


def insert_event(table: Any, event: Dict[str, Any]) -> Any:
    return table.insert().values(**event)


def select_event(table: Any, event_id: str) -> Any:
    return select(table).where(table.c.id == event_id)


def _filtered(
    stmt: Any,
    table: Any,
    trigger_name: Optional[str],
    status: Optional[Union[str, List[str]]],
    event_key: Optional[str],
    delivery_id: Optional[str],
) -> Any:
    for column, value in (
        (table.c.trigger_name, trigger_name),
        (table.c.event_key, event_key),
        (table.c.delivery_id, delivery_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    if status is not None:
        stmt = stmt.where(table.c.status.in_([status] if isinstance(status, str) else status))
    return stmt


def select_events(table: Any, limit: int = 20, page: int = 1, **filters: Any) -> Any:
    """One page of events, newest first."""
    stmt = _filtered(select(table), table, **filters)
    return stmt.order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit).offset((max(page, 1) - 1) * limit)


def count_events(table: Any, **filters: Any) -> Any:
    return _filtered(select(func.count()).select_from(table), table, **filters)


def update_event(table: Any, event_id: str, fields: Dict[str, Any]) -> Any:
    unknown = set(fields) - UPDATABLE
    if unknown:
        raise ValueError(f"A trigger event's {sorted(unknown)} cannot be changed")
    return table.update().where(table.c.id == event_id).values(**{"updated_at": int(time.time()), **fields})


def delete_events(table: Any, before: int, status: Optional[str] = None) -> Any:
    stmt = table.delete().where(table.c.created_at < before)
    return stmt.where(table.c.status == status) if status is not None else stmt
