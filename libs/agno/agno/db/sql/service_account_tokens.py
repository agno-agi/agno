"""Named credentials on the existing service account table, shared by SQLite and PostgreSQL."""

import asyncio
import json
import time
from typing import Any, Callable, Optional
from uuid import uuid4

from sqlalchemy import Table, case, func, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from agno.db.schemas.service_account_tokens import (
    DECLARED_ACCOUNT_COLUMNS,
    credential_audit_table,
    credential_token_table,
)
from agno.db.schemas.service_accounts import ServiceAccountType


class CredentialConflict(Exception):
    """The account or credential changed before a write could commit."""


async def _transaction(db: Any, operation: Callable[..., Any], *args: Any) -> Any:
    if isinstance(db.db_engine, AsyncEngine):
        async with db.db_engine.begin() as conn:
            return await conn.run_sync(operation, *args)

    def run():
        with db.db_engine.begin() as conn:
            return operation(conn, *args)

    return await asyncio.to_thread(run)


def _lock_sqlite_writer(conn: Any) -> None:
    # SQLite ignores FOR UPDATE. Acquire the write lock before checking account state.
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN IMMEDIATE")


def _prepare_tables(conn: Any, tokens: Table, audit: Table, create: bool) -> bool:
    if create:
        # Custom account tables may share one audit table across replicas.
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": audit.fullname})
        else:
            _lock_sqlite_writer(conn)
    inspector = inspect(conn)
    for table in (tokens, audit):
        if not inspector.has_table(table.name, schema=table.schema):
            if not create:
                return False
            table.create(conn)
        elif not set(table.c.keys()).issubset(
            c["name"] for c in inspector.get_columns(table.name, schema=table.schema)
        ):
            raise RuntimeError(f"Incomplete credential schema for {table.fullname}")
    return True


async def _is_new_account_table(db: Any) -> bool:
    """Only a confirmed missing parent permits provisioning. Propagate inspection failures."""

    def missing(conn: Any) -> bool:
        return not inspect(conn).has_table(db.service_accounts_table_name, schema=getattr(db, "db_schema", None))

    return await _transaction(db, missing)


async def _accounts(db: Any, create: bool = False) -> Any:
    if isinstance(db.db_engine, AsyncEngine):
        return await db._get_table("service_accounts", create_table_if_not_found=create)
    return await asyncio.to_thread(db._get_table, "service_accounts", create_table_if_not_found=create)


class CredentialStore:
    """The account database commits each change and a local audit record together."""

    def __init__(self, db: Any, accounts: Table, audit: Table, deployment_id: str, sink: Any):
        self.db, self.accounts, self.audit = db, accounts, audit
        self.tokens = credential_token_table(accounts)
        self.deployment_id = deployment_id
        self.sink = sink

    @classmethod
    async def _prepare(
        cls, db: Any, deployment_id: str, *, create: bool, sink: Any = None
    ) -> Optional["CredentialStore"]:
        accounts = await _accounts(db, create=create)
        if accounts is None:
            return None
        if not DECLARED_ACCOUNT_COLUMNS.keys() <= set(accounts.c.keys()):
            return None
        audit = credential_audit_table(accounts, db.authz_audit_table_name)
        store = cls(db, accounts, audit, deployment_id, sink)
        if not await _transaction(db, _prepare_tables, store.tokens, audit, create):
            return None
        return store

    async def _change(self, operation: Callable[..., Any]) -> Any:
        from agno.os.authz.audit import AuditEvent
        from agno.utils.log import log_warning

        events = []

        def change(conn):
            _lock_sqlite_writer(conn)

            def record(actor, action, account_id, *, before=None, **details):
                event = AuditEvent(
                    "service_account." + action,
                    actor,
                    account_id,
                    before=before,
                    after=[details],
                    timestamp=int(time.time()),
                )
                conn.execute(
                    self.audit.insert().values(
                        event_id=uuid4().hex,
                        created_at=event.timestamp,
                        actor=actor,
                        action=event.action,
                        target=account_id,
                        before=json.dumps(event.before) if event.before is not None else None,
                        after=json.dumps(event.after),
                    )
                )
                events.append(event)

            return operation(conn, record)

        result = await _transaction(self.db, change)
        # Deliver to a separate authorization database or custom sink only after commit.
        if self.sink is not None:
            for event in events:
                try:
                    await self.sink.arecord(event)
                except Exception:
                    log_warning("Could not forward service account audit event to the configured sink")
        return result

    def _revoke_all(self, conn: Any, record: Callable, account_id: str, actor: str) -> None:
        t = self.tokens
        for token_id in (
            conn.execute(
                t.update()
                .where(t.c.service_account_id == account_id, t.c.revoked_at.is_(None))
                .values(revoked_at=int(time.time()), revoked_by=actor)
                .returning(t.c.id)
            )
            .scalars()
            .all()
        ):
            record(actor, "token_revoked", account_id, token_id=token_id)

    async def _revoke_account(self, account_id: str, actor: str) -> None:
        a = self.accounts

        def revoke(conn, record):
            row = conn.execute(
                select(a.c.id, a.c.revoked_at)
                .where(a.c.id == account_id, a.c.deployment_id == self.deployment_id)
                .with_for_update()
            ).first()
            if row is None:
                raise LookupError()
            if row.revoked_at is None:
                conn.execute(a.update().where(a.c.id == account_id).values(revoked_at=int(time.time())))
                self._revoke_all(conn, record, account_id, actor)
                record(actor, "revoked", account_id)

        await self._change(revoke)

    async def _set_disabled(self, account_id: str, actor: str, disabled: bool) -> None:
        a = self.accounts

        def change(conn, record):
            result = conn.execute(
                a.update()
                .where(
                    a.c.id == account_id,
                    a.c.managed_by == ServiceAccountType.DECLARED.managed_by,
                    a.c.retired_at.is_(None),
                    a.c.deployment_id == self.deployment_id,
                    a.c.revoked_at.is_(None),
                )
                .values(disabled_at=int(time.time()) if disabled else None)
            )
            if not result.rowcount:
                raise CredentialConflict()
            record(actor, "disabled" if disabled else "enabled", account_id)

        await self._change(change)

    async def _account_metadata(
        self,
        *,
        user_id: Optional[str],
        account_id: Optional[str] = None,
        include_revoked: bool = True,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> tuple:
        """Aggregate before pagination so sorting by last use includes named credentials."""
        from agno.db.schemas.service_accounts import resolve_service_account_sort_column
        from agno.db.sql.service_accounts import _not_revoked_or_retired

        a, t = self.accounts, self.tokens

        def read(conn):
            base = select(a)
            if account_id is not None:
                base = base.where(a.c.id == account_id)
            if user_id is not None:
                base = base.where((a.c.user_id == user_id) | a.c.user_id.is_(None))
            if not include_revoked:
                base = base.where(_not_revoked_or_retired(a))
            active = t.c.revoked_at.is_(None) & (t.c.expires_at > int(time.time()))
            summary = select(
                t.c.service_account_id,
                func.max(t.c.last_used_at).label("last_used"),
                func.count(case((active, 1))).label("active_count"),
            ).group_by(t.c.service_account_id)
            if account_id is not None:
                summary = summary.where(t.c.service_account_id == account_id)
            stats = summary.subquery()
            managed = (a.c.deployment_id == self.deployment_id) & (
                a.c.managed_by == ServiceAccountType.DECLARED.managed_by
            )
            last_used = case((managed, stats.c.last_used), else_=a.c.last_used_at)
            count = case((managed, func.coalesce(stats.c.active_count, 0)))
            query = base.outerjoin(stats, stats.c.service_account_id == a.c.id).add_columns(
                last_used.label("account_last_used"), count.label("active_token_count")
            )
            key = resolve_service_account_sort_column(sort_by)
            column = last_used if key == "last_used_at" else a.c[key]
            order = column.asc() if sort_order == "asc" else column.desc()
            query = query.order_by(order.nulls_last() if key == "last_used_at" else order, a.c.id)
            rows = [dict(row) for row in conn.execute(query.limit(limit).offset((page - 1) * limit)).mappings()]
            for row in rows:
                row["last_used_at"] = row.pop("account_last_used")
            total = (
                len(rows) if account_id is not None else conn.scalar(select(func.count()).select_from(base.subquery()))
            )
            return rows, total

        return await _transaction(self.db, read)

    async def _lookup(self, *, digest: Optional[str] = None, token_id: Optional[str] = None) -> Optional[dict]:
        a, t = self.accounts, self.tokens

        def lookup(conn):
            now = int(time.time())
            query = (
                select(
                    a,
                    t.c.id.label("credential_id"),
                    t.c.expires_at.label("token_expiry"),
                    t.c.last_used_at.label("used"),
                )
                .join_from(a, t, t.c.service_account_id == a.c.id)
                .where(
                    t.c.token_hash == digest if digest is not None else t.c.id == token_id,
                    t.c.revoked_at.is_(None),
                    t.c.expires_at > now,
                    a.c.managed_by == ServiceAccountType.DECLARED.managed_by,
                    a.c.retired_at.is_(None),
                    a.c.deployment_id == self.deployment_id,
                    a.c.disabled_at.is_(None),
                    a.c.revoked_at.is_(None),
                    (a.c.expires_at.is_(None)) | (a.c.expires_at > now),
                )
            )
            row = conn.execute(query).mappings().first()
            if row is None:
                return None
            return dict(row)

        return await _transaction(self.db, lookup)

    async def _touch_token(self, token_id: str, now: int) -> None:
        t = self.tokens

        def touch(conn):
            conn.execute(
                t.update()
                .where(
                    t.c.id == token_id,
                    t.c.revoked_at.is_(None),
                    t.c.last_used_at.is_(None) | (t.c.last_used_at < now - 60),
                )
                .values(last_used_at=now)
            )

        await _transaction(self.db, touch)

    async def _list(self, account_id: str, page: int, limit: int) -> tuple:
        a, t = self.accounts, self.tokens
        query = (
            select(*(c for c in t.c if c.name != "token_hash"))
            .join_from(t, a, a.c.id == t.c.service_account_id)
            .where(t.c.service_account_id == account_id, a.c.deployment_id == self.deployment_id)
        )

        def fetch(conn):
            total = conn.scalar(select(func.count()).select_from(query.subquery()))
            rows = query.order_by(t.c.created_at.desc(), t.c.id).offset((page - 1) * limit).limit(limit)
            return [dict(r) for r in conn.execute(rows).mappings()], total

        return await _transaction(self.db, fetch)

    async def _revoke_token(self, account_id: str, actor: str, token_id: str) -> None:
        a, t = self.accounts, self.tokens

        def revoke(conn, record):
            token = conn.execute(
                select(t.c.revoked_at)
                .join_from(t, a, a.c.id == t.c.service_account_id)
                .where(t.c.id == token_id, a.c.id == account_id, a.c.deployment_id == self.deployment_id)
                .with_for_update(of=t)
            ).first()
            if token is None:
                raise LookupError()
            if token.revoked_at is None:
                conn.execute(t.update().where(t.c.id == token_id).values(revoked_by=actor, revoked_at=int(time.time())))
                record(actor, "token_revoked", account_id, token_id=token_id)

        await self._change(revoke)

    async def _issue(
        self,
        account_id: str,
        actor: str,
        *,
        role_id: str,
        data: dict,
        expires_in_days: Optional[int],
        token_id: Optional[str] = None,
    ) -> dict:
        """Rotate by revoking the old credential and inserting its replacement in one transaction."""
        a, t = self.accounts, self.tokens

        def issue(conn, record):
            now = int(time.time())
            account = conn.scalar(
                select(a.c.id)
                .where(
                    a.c.id == account_id,
                    a.c.deployment_id == self.deployment_id,
                    a.c.managed_by == ServiceAccountType.DECLARED.managed_by,
                    a.c.retired_at.is_(None),
                    a.c.role_id == role_id,
                    a.c.revoked_at.is_(None),
                    a.c.disabled_at.is_(None),
                    (a.c.expires_at.is_(None)) | (a.c.expires_at > now),
                )
                .with_for_update()
            )
            if account is None:
                raise CredentialConflict()
            lifetime = expires_in_days * 86400 if expires_in_days is not None else None
            if token_id:
                previous = conn.execute(
                    t.update()
                    .where(
                        t.c.service_account_id == account_id,
                        t.c.id == token_id,
                        t.c.revoked_at.is_(None),
                        t.c.expires_at > now,
                    )
                    .values(revoked_by=actor, revoked_at=now)
                    .returning(t.c.name, t.c.created_at, t.c.expires_at)
                ).first()
                if previous is None:
                    raise CredentialConflict()
                data["name"] = previous.name
                if lifetime is None:
                    lifetime = previous.expires_at - previous.created_at
            if lifetime is None:
                raise ValueError("A lifetime is required for new credentials")
            values = dict(
                data,
                id=str(uuid4()),
                service_account_id=account_id,
                created_at=now,
                created_by=actor,
                rotated_from_id=token_id,
                expires_at=now + lifetime,
            )
            conn.execute(t.insert().values(**values))
            record(
                actor,
                "token_rotated" if token_id else "token_created",
                account_id,
                token_id=values["id"],
                rotated_from_id=token_id,
                expires_at=values["expires_at"],
            )
            del values["token_hash"]
            return values

        return await self._change(issue)
