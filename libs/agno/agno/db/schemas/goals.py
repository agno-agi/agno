"""Validation shared by Goal managers and database adapters."""

from typing import Any, Dict, Optional, Tuple, cast

# Tells an update that names no expected objective from one that expects a Goal with no objective.
_UNSET_OBJECTIVE = cast(Optional[str], object())


class GoalUnavailable(ValueError):
    """A hierarchy write lost its parent Goal before it acquired the lock."""


class ObjectiveChanged(ValueError):
    """A Goal no longer holds the objective the caller read. Nothing was written."""

    def __init__(self, current: Optional[str]):
        super().__init__("The Goal's objective changed after it was read")
        # The objective the Goal holds now.
        self.current = current


def same_text(sent: Optional[str], stored: Optional[str]) -> bool:
    """Whether two texts have the same words. No text and empty text are the same, and spacing is not compared."""
    return (sent or "").split() == (stored or "").split()


def declaration_value(field: str, value: Optional[str]) -> Optional[str]:
    """Compare objectives across YAML and editor line endings, retaining meaningful Markdown whitespace."""
    if field == "objective":
        return (value or "").replace("\r\n", "\n").rstrip("\n")
    return value


def validate_goal_fields(fields: Dict[str, Any]) -> None:
    """Accept only descriptive edits; identity and lifecycle use dedicated methods."""
    unknown = set(fields) - {"name", "objective", "metadata"}
    if unknown:
        raise ValueError(f"Unsupported goal fields: {sorted(unknown)}")
    if "name" in fields and (not isinstance(fields["name"], str) or not fields["name"].strip()):
        raise ValueError("name must be a non-empty string")
    if fields.get("objective") is not None and not isinstance(fields["objective"], str):
        raise ValueError("objective must be a string or None")
    if fields.get("metadata") is not None and not isinstance(fields["metadata"], dict):
        raise ValueError("metadata must be a dictionary or None")
    if "metadata" in fields:
        goal_metadata(fields["metadata"])


def goal_metadata(metadata: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Apply the archive policy without changing unrelated Goal metadata."""
    result = {"archive_window_days": 14, **(metadata or {})}
    days = result["archive_window_days"]
    if not isinstance(days, int) or isinstance(days, bool) or days < 0:
        raise ValueError("metadata.archive_window_days must be a nonnegative integer")
    return result


def company_sort(sort_by: Optional[str], sort_order: Optional[str]) -> Tuple[str, str]:
    """Keep the existing default and permit explicit activity ordering."""
    field, order = sort_by or "created_at", sort_order or "desc"
    if field not in {"created_at", "updated_at"} or order not in {"asc", "desc"}:
        raise ValueError("sort_by must be created_at or updated_at; sort_order must be asc or desc")
    return field, order
