"""SQL for completing the first-time setup of a tokenless scheduler identity."""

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
