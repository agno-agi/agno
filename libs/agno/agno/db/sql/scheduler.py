"""Schedule claim predicates shared by the SQLite and PostgreSQL adapters."""

from typing import Dict, List, Optional

from sqlalchemy import Table, or_


def schedule_claim_filters(
    table: Table,
    exclude_managed_by: Optional[str],
    exclude_schedule_id: Optional[str],
    allowed_endpoints_by_owner: Optional[Dict[str, List[str]]],
):
    filters = []
    if exclude_managed_by is not None:
        filters.append(table.c.managed_by.is_distinct_from(exclude_managed_by))
    if exclude_schedule_id is not None:
        filters.append(table.c.id != exclude_schedule_id)
    for owner, endpoints in (allowed_endpoints_by_owner or {}).items():
        # Schedules outside this owner, including NULL owners, remain eligible.
        filters.append(or_(table.c.managed_by.is_distinct_from(owner), table.c.endpoint.in_(endpoints)))
    return filters
