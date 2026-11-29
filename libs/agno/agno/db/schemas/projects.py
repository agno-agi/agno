"""Validation and explicit lifecycle rules for Company projects."""

import time
from typing import Any, Dict, Optional, Sequence

PROJECT_TRANSITIONS = {
    "proposed": {"cancelled", "active"},
    "active": {"cancelled", "done"},
    "done": set(),
    "cancelled": set(),
}


# The one Project every company has. It holds the Tasks that fit no other Project, has no Goal,
# is always active and never finishes.
DEFAULT_PROJECT_ID = "default"
DEFAULT_PROJECT_NAME = "Default"

_DEFAULT_PROJECT_REFUSALS = {
    "edit": "The Default Project cannot be renamed or edited: it is the company's fixed place for Tasks that fit no other Project.",
    "transition": "The Default Project is always active and cannot be approved, completed or cancelled: it never finishes.",
    "archive": "The Default Project cannot be archived or deleted: Tasks that fit no other Project live in it.",
}


def is_default_project(project_id: Any) -> bool:
    return project_id == DEFAULT_PROJECT_ID


def default_project_row() -> Dict[str, Any]:
    """The Default Project as it is first stored."""
    return {
        "id": DEFAULT_PROJECT_ID,
        "goal_id": None,
        "name": DEFAULT_PROJECT_NAME,
        "outcome": "Tasks that fit no other Project.",
        "target_date": None,
        "status": "active",
        "user_id": None,
        "transitions": [],
        "created_at": int(time.time()),
        "updated_at": None,
        "deleted_at": None,
    }


def refuse_default_project(project_id: Any, change: str) -> None:
    """Raise when an edit, a transition or an archive names the Default Project."""
    if is_default_project(project_id):
        raise ValueError(_DEFAULT_PROJECT_REFUSALS[change])


def validate_project_fields(fields: Dict[str, Any]) -> None:
    """Identity, acceptance and lifecycle are never descriptive edits."""
    unknown = set(fields) - {"target_date", "name", "outcome"}
    if unknown:
        raise ValueError(f"Unsupported project fields: {sorted(unknown)}")
    if "name" in fields and (not isinstance(fields["name"], str) or not fields["name"].strip()):
        raise ValueError("name must be a non-empty string")
    if fields.get("outcome") is not None and not isinstance(fields["outcome"], str):
        raise ValueError("outcome must be a string or None")
    if fields.get("target_date") is not None and (
        not isinstance(fields["target_date"], int) or isinstance(fields["target_date"], bool)
    ):
        raise ValueError("target_date must be epoch seconds or None")


def project_transition_fields(
    existing: Dict[str, Any],
    target: str,
    reason: str,
    accepted_by: Optional[str] = None,
    tasks: Sequence[Dict[str, Any]] = (),
) -> Dict[str, Any]:
    """Build lifecycle fields after validating a transition; callers persist atomically."""
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("A transition requires a non-empty reason")
    refuse_default_project(existing.get("id"), "transition")
    if target not in PROJECT_TRANSITIONS.get(existing["status"], set()):
        raise ValueError(f"Invalid project transition from {existing['status']} to {target}")
    if target == "done":
        validate_project_completion(tasks)
    now = int(time.time())
    fields: Dict[str, Any] = {"status": target, "updated_at": now}
    fields["transitions"] = [
        *(existing.get("transitions") or []),
        {"from": existing["status"], "target": target, "reason": reason, "user_id": accepted_by, "created_at": now},
    ]
    return fields


def task_blocks_project_completion(task: Dict[str, Any]) -> bool:
    return (
        task.get("deleted_at") is None
        and task["status"] not in {"done", "cancelled"}
        and not (task.get("metadata") or {}).get("superseded_by")
    )


def validate_project_completion(tasks: Sequence[Dict[str, Any]]) -> None:
    """A Project cannot finish while it still has outstanding work."""
    open_tasks = [task for task in tasks if task_blocks_project_completion(task)]
    if open_tasks:
        names = ", ".join(str(task["title"]) + " (" + str(task["id"]) + ")" for task in open_tasks)
        raise ValueError("Project has open Tasks: " + names)
