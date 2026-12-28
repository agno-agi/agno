"""Deployment ownership and lifecycle of declared service accounts."""

import time
from typing import Any, Callable, Dict, Tuple

from sqlalchemy import select, text

from agno.db.schemas.service_accounts import ServiceAccountType
from agno.db.sql.service_account_tokens import CredentialStore
from agno.utils.log import log_warning


def _can_adopt(bindings: Dict[str, Any], expected: Dict[str, Tuple[ServiceAccountType, str]]) -> bool:
    """A first explicit ID must preserve all live bindings in the unnamed installation."""
    for key, row in bindings.items():
        if row.deployment_id != "":
            return False
        if row.retired_at is not None or (
            row.managed_by == ServiceAccountType.SCHEDULER.managed_by and key not in expected
        ):
            continue
        binding = expected.get(key)
        if binding is None or (binding[0].managed_by, binding[1]) != (row.managed_by, row.role_id):
            return False
    return True


def _retire_missing(
    store: CredentialStore, conn: Any, record: Callable, expected: Dict[str, Tuple[ServiceAccountType, str]]
) -> None:
    a = store.accounts
    missing = (
        a.update()
        .where(
            a.c.managed_by == ServiceAccountType.DECLARED.managed_by,
            a.c.deployment_id == store.deployment_id,
            a.c.revoked_at.is_(None),
            a.c.retired_at.is_(None),
            a.c.id.not_in(list(expected)),
        )
        .values(retired_at=int(time.time()))
        .returning(a.c.id)
    )
    for account_id in conn.execute(missing).scalars().all():
        store._revoke_all(conn, record, account_id, "deployment")
        record("deployment", "retired", account_id)


async def bind_service_accounts(
    store: CredentialStore, declared: Dict[str, Any], scheduler: Any, *, explicit_id: bool, reconcile: bool = False
) -> None:
    """Provision new identities. Only explicit reconciliation can replace or retire a binding."""
    a = store.accounts
    expected = {
        account._id: (
            ServiceAccountType.SCHEDULER if account == scheduler else ServiceAccountType.DECLARED,
            account.role.id,
        )
        for account in declared.values()
    }

    def bind(conn, record):
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": a.fullname})
        bindings = {
            row.id: row
            for row in conn.execute(
                select(a.c.id, a.c.deployment_id, a.c.managed_by, a.c.role_id, a.c.retired_at).where(
                    a.c.deployment_id.is_not(None), a.c.revoked_at.is_(None)
                )
            )
        }
        adopt = explicit_id and _can_adopt(bindings, expected)
        if adopt:
            # Move history and reservations too, preserving all lifecycle timestamps.
            conn.execute(a.update().where(a.c.deployment_id == "").values(deployment_id=store.deployment_id))

        for account in declared.values():
            account_type, role_id = expected[account._id]
            previous = bindings.get(account._id)
            if previous:
                if previous.deployment_id != store.deployment_id and not adopt:
                    raise ValueError(
                        f"Service account {account.name!r} belongs to AgentOS {previous.deployment_id or '(unnamed)'!r}. "
                        "Restore the original AgentOS ID or use a separate service account table. "
                        "To give an unnamed deployment its first ID, keep its accounts and roles unchanged."
                    )
                if previous.retired_at is None and (previous.managed_by, previous.role_id) == (
                    account_type.managed_by,
                    role_id,
                ):
                    continue
                if not reconcile:
                    log_warning(
                        f"Stored binding for {account.name!r} differs from this replica. "
                        "Run reconcile_service_accounts from the intended release to apply changes."
                    )
                    continue

            target = a.update().where(
                a.c.id == account._id,
                a.c.name == account.name,
                a.c.token_hash == "internal:" + account._id,
                a.c.revoked_at.is_(None),
                a.c.deployment_id == (store.deployment_id if previous else None),
            )
            # Scheduler identities remain reserved even after a rename or rollback.
            if account_type is not ServiceAccountType.SCHEDULER:
                target = target.where(
                    a.c.created_by == "deployment",
                    a.c.managed_by.is_distinct_from(ServiceAccountType.SCHEDULER.managed_by),
                )
            changed = conn.execute(
                target.values(
                    managed_by=account_type.managed_by,
                    role_id=role_id,
                    deployment_id=store.deployment_id,
                    retired_at=None,
                )
            )
            if not changed.rowcount:
                continue
            if previous and previous.retired_at is not None:
                record("deployment", "reactivated", account._id)
            if previous and previous.role_id != role_id:
                record("deployment", "role_changed", account._id, before=[{"role": previous.role_id}], role=role_id)
            if account_type is ServiceAccountType.SCHEDULER:
                store._revoke_all(conn, record, account._id, "deployment")
        if reconcile:
            _retire_missing(store, conn, record, expected)

    await store._change(bind)
