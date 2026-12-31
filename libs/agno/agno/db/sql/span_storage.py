"""Bulk retrieval of referenced tool spans for SQLAlchemy backends."""

from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from agno.db.span_storage import _references, _restore
from agno.tracing.schemas import Span


def read_spans(session: Session, table: Any, rows: Any) -> List[Span]:
    """Resolve references from this page first, fetching omitted sources in batches."""
    spans = [Span.from_dict(dict(row._mapping)) for row in rows]
    compact, sources, ids = _references(spans)
    for start in range(0, len(ids), 500):
        stmt = select(table.c.trace_id, table.c.span_id, table.c.attributes).where(
            table.c.span_id.in_(ids[start : start + 500])
        )
        for row in session.execute(stmt):
            sources[row.trace_id, row.span_id] = row.attributes

    _restore(compact, sources)
    return spans


def read_trace_inputs(session: Session, table: Any, trace_ids: List[str]) -> dict:
    """Load only the roots for a trace summary page."""
    inputs: Dict[str, Any] = {}
    for start in range(0, len(trace_ids), 500):
        stmt = select(table).where(
            table.c.trace_id.in_(trace_ids[start : start + 500]),
            table.c.parent_span_id.is_(None),
        )
        for span in read_spans(session, table, session.execute(stmt)):
            inputs.setdefault(span.trace_id, span.attributes.get("input.value"))
    return inputs
