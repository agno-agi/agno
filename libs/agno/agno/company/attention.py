"""Decisions waiting on a person in Company records."""

from typing import Any, Dict, Literal, Optional

DecisionKind = Literal["finding", "project_proposed", "proposed", "needs_input", "in_review", "failed"]


def decision_kind(row: Dict[str, Any], project: bool = False) -> Optional[DecisionKind]:
    """What the item waits on a person for, or None when it waits on nobody."""
    from agno.db.schemas.tasks import FAILED_RUN_TASK_STATUSES, task_attempt_answered

    if "acknowledged_at" in row:
        return "finding" if row.get("acknowledged_at") is None else None
    status = row.get("status")
    if project:
        return "project_proposed" if status == "proposed" else None
    result = row.get("result") or {}
    if status in FAILED_RUN_TASK_STATUSES and result.get("status") == "CANCELLED":
        # A run a person cancelled is not finished work and is not raised for a retry.
        return None
    if status in FAILED_RUN_TASK_STATUSES and result.get("status") == "ERROR":
        return "failed"
    if status == "in_review":
        return "needs_input" if result.get("needs_input") and not task_attempt_answered(row) else "in_review"
    return "proposed" if status == "backlog" else None
