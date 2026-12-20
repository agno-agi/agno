"""Schedule claim predicates shared by the SQLite and PostgreSQL adapters."""

from typing import List, Optional

from sqlalchemy import Table, or_


def schedule_claim_filters(
    table: Table,
    exclude_managed_by: Optional[str],
    exclude_schedule_id: Optional[str],
    exclude_company_endpoints: Optional[List[str]],
):
    filters = []
    if exclude_managed_by is not None:
        filters.append(table.c.managed_by.is_distinct_from(exclude_managed_by))
    if exclude_schedule_id is not None:
        filters.append(table.c.id != exclude_schedule_id)
    if exclude_company_endpoints:
        # Ordinary schedules can use the same route and usually have a NULL owner.
        filters.append(
            or_(table.c.managed_by.is_distinct_from("company"), table.c.endpoint.not_in(exclude_company_endpoints))
        )
    return filters
