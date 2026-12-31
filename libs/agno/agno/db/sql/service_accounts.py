"""Shared SQL for service account listings and scheduler setup."""

from typing import Any

from agno.db.schemas.service_accounts import PENDING_SCHEDULER_PREFIX


def finish_scheduler_setup(table: Any, account_id: str) -> Any:
    return (
        table.update()
        .where(
            table.c.id == account_id,
            table.c.created_by == "deployment:scheduler",
            table.c.token_prefix == PENDING_SCHEDULER_PREFIX,
            table.c.token_hash == f"internal:{account_id}",
            table.c.revoked_at.is_(None),
        )
        .values(token_prefix="internal")
    )


def _not_revoked_or_retired(table: Any) -> Any:
    """Legacy account tables can serve listings before the retirement migration."""
    condition = table.c.revoked_at.is_(None)
    if "retired_at" in table.c:
        condition &= table.c.retired_at.is_(None)
    elif "managed_by" in table.c:
        condition &= table.c.managed_by.is_distinct_from("retired")
    return condition
