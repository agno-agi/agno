"""Named credentials on the existing service account table, shared by SQLite and PostgreSQL."""

import asyncio
import json
import time
from typing import Any, Callable, Dict, Optional
from uuid import uuid4

from sqlalchemy import BigInteger, Column, ForeignKey, Index, MetaData, String, Table, func, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from agno.db.schemas.authz import AUTHZ_AUDIT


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


def _migrate(conn: Any, accounts: Table) -> None:
    """Add optional deployment metadata in place. Old clients can still insert legacy accounts."""
    if conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": accounts.fullname})
    else:
        _lock_sqlite_writer(conn)
    columns = {c["name"] for c in inspect(conn).get_columns(accounts.name, schema=accounts.schema)}
    table = conn.dialect.identifier_preparer.format_table(accounts)
    for name, sql_type in (
        ("managed_by", "VARCHAR"),
        ("role_id", "VARCHAR"),
        ("disabled_at", "BIGINT"),
        ("deployment_id", "VARCHAR"),
    ):
        if name not in columns:
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
    _token_table(accounts).create(conn, checkfirst=True)


def _token_table(accounts: Table) -> Table:
    name = "agno_service_account_tokens" if accounts.name == "agno_service_accounts" else accounts.name + "_tokens"
    table = Table(
        name,
        MetaData(),
        Column("id", String, primary_key=True),
        Column("service_account_id", String, ForeignKey(accounts.c.id, ondelete="CASCADE"), nullable=False, index=True),
        Column("name", String, nullable=False),
        Column("token_hash", String, nullable=False, unique=True),
        Column("token_prefix", String, nullable=False),
        Column("created_at", BigInteger, nullable=False),
        Column("created_by", String, nullable=False),
        Column("expires_at", BigInteger, nullable=False),
        Column("last_used_at", BigInteger),
        Column("revoked_at", BigInteger),
        Column("revoked_by", String),
        Column("rotated_from_id", String),
        schema=accounts.schema,
    )
    active = table.c.revoked_at.is_(None)
    Index(
        "uq_" + name + "_active_name",
        table.c.service_account_id,
        table.c.name,
        unique=True,
        sqlite_where=active,
        postgresql_where=active,
    )
    return table


async def _table(db: Any, kind: str) -> Table:
    if isinstance(db.db_engine, AsyncEngine):
        return await db._get_table(kind, create_table_if_not_found=True)
    return await asyncio.to_thread(db._get_table, kind, create_table_if_not_found=True)


class CredentialStore:
    """All credential mutations and their change-audit records commit together."""

    def __init__(self, db: Any, accounts: Table, audit: Table, deployment_id: str):
        self.db, self.accounts, self.audit = db, accounts, audit
        self.tokens = _token_table(accounts)
        self.deployment_id = deployment_id

    @classmethod
    async def _prepare(cls, db: Any, deployment_id: str) -> "CredentialStore":
        accounts = await _table(db, "service_accounts")
        await _transaction(db, _migrate, accounts)
        if "managed_by" not in accounts.c:
            db._invalidate_table_cache(accounts.name)
            accounts = await _table(db, "service_accounts")
        return cls(db, accounts, await _table(db, AUTHZ_AUDIT), deployment_id)

    def _event(self, conn: Any, actor: str, action: str, account_id: str, **details: Any) -> None:
        conn.execute(
            self.audit.insert().values(
                event_id=uuid4().hex,
                created_at=int(time.time()),
                actor=actor,
                action="service_account." + action,
                target=account_id,
                after=json.dumps([details]),
            )
        )

    async def _bind(self, declared: Dict[str, Any], scheduler: Any, *, reconcile_by: Optional[str] = None) -> None:
        """Workers initialize new bindings. Only an explicit deployment reconciliation retires missing ones."""
        a = self.accounts

        def bind(conn):
            for account in declared.values():
                is_scheduler = account == scheduler
                target = a.update().where(
                    a.c.id == account._id,
                    a.c.name == account.name,
                    a.c.token_hash == "internal:" + account._id,
                    a.c.deployment_id.is_(None) | (a.c.deployment_id == self.deployment_id),
                    a.c.revoked_at.is_(None),
                )
                # The built-in scheduler can predate the credential schema. Its original
                # creator marker still reserves it if a later deployment reuses the name.
                if not is_scheduler:
                    target = target.where(a.c.created_by == "deployment")
                if is_scheduler:
                    # Once used for dispatch an identity cannot later become a bearer identity.
                    target = target.where((a.c.managed_by.is_(None)) | (a.c.managed_by != "scheduler"))
                elif reconcile_by:
                    target = target.where(a.c.deployment_id == self.deployment_id, a.c.managed_by != "scheduler")
                else:
                    target = target.where(a.c.managed_by.is_(None))
                changed = conn.execute(
                    target.values(
                        managed_by="scheduler" if is_scheduler else "deployment",
                        role_id=account.role.id,
                        deployment_id=self.deployment_id,
                    )
                )
                if is_scheduler and changed.rowcount:
                    self._revoke_all(conn, account._id, "deployment")
            if reconcile_by:
                ids = [x._id for x in declared.values()]
                missing = (
                    a.update()
                    .where(a.c.managed_by == "deployment", a.c.deployment_id == self.deployment_id, a.c.id.not_in(ids))
                    .values(managed_by="retired")
                    .returning(a.c.id)
                )
                for account_id in conn.execute(missing).scalars().all():
                    self._revoke_all(conn, account_id, reconcile_by)
                    self._event(conn, reconcile_by, "retired", account_id)

        await _transaction(self.db, bind)

    def _revoke_all(self, conn: Any, account_id: str, actor: str) -> None:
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
            self._event(conn, actor, "token_revoked", account_id, token_id=token_id)

    async def _revoke_account(self, account_id: str, actor: str) -> None:
        a = self.accounts

        def revoke(conn):
            _lock_sqlite_writer(conn)
            row = conn.execute(
                select(a.c.id, a.c.revoked_at)
                .where(a.c.id == account_id, a.c.deployment_id == self.deployment_id)
                .with_for_update()
            ).first()
            if row is None:
                raise LookupError()
            if row.revoked_at is None:
                conn.execute(a.update().where(a.c.id == account_id).values(revoked_at=int(time.time())))
                self._revoke_all(conn, account_id, actor)
                self._event(conn, actor, "revoked", account_id)

        await _transaction(self.db, revoke)

    async def _set_disabled(self, account_id: str, actor: str, disabled: bool) -> None:
        a = self.accounts

        def change(conn):
            result = conn.execute(
                a.update()
                .where(
                    a.c.id == account_id,
                    a.c.managed_by == "deployment",
                    a.c.deployment_id == self.deployment_id,
                    a.c.revoked_at.is_(None),
                )
                .values(disabled_at=int(time.time()) if disabled else None)
            )
            if not result.rowcount:
                raise CredentialConflict()
            self._event(conn, actor, "disabled" if disabled else "enabled", account_id)

        await _transaction(self.db, change)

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
                    a.c.managed_by == "deployment",
                    a.c.deployment_id == self.deployment_id,
                    a.c.disabled_at.is_(None),
                    a.c.revoked_at.is_(None),
                    (a.c.expires_at.is_(None)) | (a.c.expires_at > now),
                )
            )
            row = conn.execute(query).mappings().first()
            if row is None:
                return None
            if digest and (row["used"] or 0) < now - 60:
                conn.execute(
                    t.update().where(t.c.id == row["credential_id"], t.c.revoked_at.is_(None)).values(last_used_at=now)
                )
            return dict(row)

        return await _transaction(self.db, lookup)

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

    async def _write(
        self,
        account_id: str,
        actor: str,
        *,
        data: Optional[dict] = None,
        token_id: Optional[str] = None,
        role_id: Optional[str] = None,
    ) -> dict:
        """Rotate by revoking the old credential and inserting its replacement in one transaction."""
        a, t = self.accounts, self.tokens

        def write(conn):
            _lock_sqlite_writer(conn)
            now = int(time.time())
            if data is None and not conn.scalar(
                select(a.c.id).where(a.c.id == account_id, a.c.deployment_id == self.deployment_id)
            ):
                raise LookupError()
            if data is not None:
                account = conn.execute(
                    select(a)
                    .where(
                        a.c.id == account_id,
                        a.c.deployment_id == self.deployment_id,
                        a.c.managed_by == "deployment",
                        a.c.role_id == role_id,
                        a.c.revoked_at.is_(None),
                        a.c.disabled_at.is_(None),
                        (a.c.expires_at.is_(None)) | (a.c.expires_at > now),
                    )
                    .with_for_update()
                ).first()
                if account is None:
                    raise CredentialConflict()
            if token_id:
                target = t.update().where(
                    t.c.service_account_id == account_id, t.c.id == token_id, t.c.revoked_at.is_(None)
                )
                if data is not None:
                    target = target.where(t.c.expires_at > now)
                name = conn.execute(
                    target.values(revoked_by=actor, revoked_at=now).returning(t.c.name)
                ).scalar_one_or_none()
                if name is None:
                    if data is not None:
                        raise CredentialConflict()
                    if not conn.execute(
                        select(t.c.id).where(t.c.id == token_id, t.c.service_account_id == account_id)
                    ).first():
                        raise LookupError()
                    return {}
                if data is None:
                    self._event(conn, actor, "token_revoked", account_id, token_id=token_id)
                    return {}
                data["name"] = name
            assert data is not None
            values = dict(
                data,
                id=str(uuid4()),
                service_account_id=account_id,
                created_at=now,
                created_by=actor,
                rotated_from_id=token_id,
            )
            conn.execute(t.insert().values(**values))
            self._event(
                conn,
                actor,
                "token_rotated" if token_id else "token_created",
                account_id,
                token_id=values["id"],
                rotated_from_id=token_id,
                expires_at=values["expires_at"],
            )
            del values["token_hash"]
            return values

        return await _transaction(self.db, write)
