"""Saved evaluation definitions shared by the PostgreSQL and SQLite adapters."""

from time import time
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from sqlalchemy import Table, func, select
from sqlalchemy.orm import Session

from agno.db.schemas.evals import EvalSuiteConflict


def insert_suite(session: Session, table: Table, definition: Dict[str, Any], user_id: Optional[str]) -> Dict[str, Any]:
    now = int(time())
    row = {
        "id": str(uuid4()),
        "revision": 1,
        "user_id": user_id,
        "created_at": now,
        "updated_at": now,
        "name": definition["name"],
        "cases": definition["cases"],
        "default_timeout": definition["default_timeout"],
    }
    session.execute(table.insert().values(**row))
    return row


def _scope(stmt: Any, table: Table, user_id: Optional[str]) -> Any:
    return stmt.where(table.c.user_id == user_id) if user_id is not None else stmt


def read_suite(session: Session, table: Table, suite_id: str, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
    stmt = _scope(select(table).where(table.c.id == suite_id), table, user_id)
    row = session.execute(stmt).mappings().first()
    return dict(row) if row else None


def list_suites(
    session: Session, table: Table, user_id: Optional[str], limit: int, page: int
) -> Tuple[List[Dict[str, Any]], int]:
    if page < 1 or limit < 1:
        raise ValueError("limit and page must be positive")
    # List the catalog without loading case inputs and judge criteria.
    stmt = select(table.c.id, table.c.name, table.c.revision, table.c.created_at, table.c.updated_at)
    query = _scope(stmt, table, user_id).order_by(table.c.updated_at.desc(), table.c.id)
    total = session.scalar(_scope(select(func.count()).select_from(table), table, user_id))
    rows = session.execute(query.limit(limit).offset((page - 1) * limit)).mappings()
    return [dict(row) for row in rows], total or 0


def change_suite(
    session: Session,
    table: Table,
    suite_id: str,
    expected_revision: int,
    user_id: Optional[str],
    definition: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Replace or delete exactly the scoped revision the caller read. Never change its owner."""
    if definition is None:
        stmt: Any = table.delete()
    else:
        stmt = table.update().values(
            name=definition["name"],
            cases=definition["cases"],
            default_timeout=definition["default_timeout"],
            revision=table.c.revision + 1,
            updated_at=int(time()),
        )
    stmt = _scope(stmt, table, user_id).where(table.c.id == suite_id, table.c.revision == expected_revision)
    row = session.execute(stmt.returning(table)).mappings().first()
    if row is not None:
        return dict(row)
    if read_suite(session, table, suite_id, user_id) is not None:
        raise EvalSuiteConflict("The suite has changed. Read the current revision and try again.")
    return None
