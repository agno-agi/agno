"""Named credentials on the existing service account table, shared by SQLite and PostgreSQL."""

import asyncio
import json
import time
from typing import Any, Callable, Dict, Optional
from uuid import uuid4

from sqlalchemy import BigInteger, Column, ForeignKey, Index, MetaData, String, Table, func, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from agno.db.schemas.authz import AUTHZ_AUDIT_TABLE_SCHEMA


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


def _migrate(conn: Any, accounts: Table, audit: Table) -> None:
    """Add optional deployment metadata in place. Old clients can still insert legacy accounts."""
    if conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": audit.fullname})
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
    # The audit table can be shared by several custom account tables.
    audit.create(conn, checkfirst=True)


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


async def _accounts(db: Any, create: bool = False) -> Any:
    if isinstance(db.db_engine, AsyncEngine):
        return await db._get_table("service_accounts", create_table_if_not_found=create)
    return await asyncio.to_thread(db._get_table, "service_accounts", create_table_if_not_found=create)


class CredentialStore:
    """The account database commits each change and a local audit record together."""

    def __init__(self, db: Any, accounts: Table, audit: Table, deployment_id: str, sink: Any):
        self.db, self.accounts, self.audit = db, accounts, audit
        self.tokens = _token_table(accounts)
        self.deployment_id = deployment_id
        self.sink = sink

    @classmethod
    async def _prepare(
        cls, db: Any, deployment_id: str, *, migrate: bool, sink: Any = None
    ) -> Optional["CredentialStore"]:
        accounts = await _accounts(db, create=migrate)
        if accounts is None:
            return None
        schema: Dict[str, Any] = AUTHZ_AUDIT_TABLE_SCHEMA
        audit = Table(
            db.authz_audit_table_name,
            MetaData(),
            *(
                Column(name, spec["type"], **{k: v for k, v in spec.items() if k != "type"})
                for name, spec in schema.items()
            ),
            schema=accounts.schema,
        )
        if migrate:
            await _transaction(db, _migrate, accounts, audit)
            if "managed_by" not in accounts.c:
                db._invalidate_table_cache(accounts.name)
                accounts = await _accounts(db)
        elif "managed_by" not in accounts.c:
            return None
        return cls(db, accounts, audit, deployment_id, sink)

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

    async def _bind(self, declared: Dict[str, Any], scheduler: Any, *, explicit_id: bool) -> None:
        """Apply this deployment's declarations once at startup. Requests never rewrite them."""
        a = self.accounts

        def bind(conn, record):
            if conn.dialect.name == "postgresql":
                conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": a.fullname})
            # A first ID must match every live binding in the unnamed installation.
            # Revoked and unprovisioned declarations have no live binding to match.
            bindings = {
                row.id: row
                for row in conn.execute(
                    select(a.c.id, a.c.deployment_id, a.c.managed_by, a.c.role_id).where(
                        a.c.deployment_id.is_not(None), a.c.revoked_at.is_(None)
                    )
                )
            }
            expected = {
                account._id: ("scheduler" if account == scheduler else "deployment", account.role.id)
                for account in declared.values()
            }
            adopt = (
                explicit_id
                and all(row.deployment_id == "" for row in bindings.values())
                and all(
                    expected.get(key) == (row.managed_by, row.role_id)
                    for key, row in bindings.items()
                    if row.managed_by != "retired" and not (row.managed_by == "scheduler" and key not in expected)
                )
            )
            if adopt:
                # Move revoked history and inactive reservations without changing their status.
                # The loop below binds the remaining declared accounts.
                conn.execute(
                    a.update()
                    .where(a.c.deployment_id == "", a.c.revoked_at.is_not(None) | a.c.id.not_in(list(expected)))
                    .values(deployment_id=self.deployment_id)
                )
            for account in declared.values():
                owner, role_id = expected[account._id]
                previous = bindings.get(account._id)
                if previous and previous.deployment_id == self.deployment_id:
                    if (previous.managed_by, previous.role_id) == (owner, role_id):
                        continue
                elif previous and not adopt:
                    raise ValueError(
                        f"Service account {account.name!r} belongs to AgentOS {previous.deployment_id or '(unnamed)'!r}. "
                        "Restore the original AgentOS ID or use a separate service account table. "
                        "To give an unnamed deployment its first ID, keep its accounts and roles unchanged."
                    )
                target = a.update().where(
                    a.c.id == account._id,
                    a.c.name == account.name,
                    a.c.token_hash == "internal:" + account._id,
                    a.c.revoked_at.is_(None),
                    a.c.deployment_id == (previous.deployment_id if previous else None),
                )
                # Scheduler identities remain reserved even after a rename or rollback.
                if owner != "scheduler":
                    target = target.where(a.c.created_by == "deployment", a.c.managed_by.is_distinct_from("scheduler"))
                changed = conn.execute(
                    target.values(managed_by=owner, role_id=role_id, deployment_id=self.deployment_id)
                )
                if not changed.rowcount:
                    continue
                if previous and previous.role_id != role_id:
                    record("deployment", "role_changed", account._id, before=[{"role": previous.role_id}], role=role_id)
                if owner == "scheduler":
                    self._revoke_all(conn, record, account._id, "deployment")
            missing = (
                a.update()
                .where(
                    a.c.managed_by == "deployment",
                    a.c.deployment_id == self.deployment_id,
                    a.c.id.not_in(list(expected)),
                )
                .values(managed_by="retired")
                .returning(a.c.id)
            )
            for account_id in conn.execute(missing).scalars().all():
                self._revoke_all(conn, record, account_id, "deployment")
                record("deployment", "retired", account_id)

        await self._change(bind)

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
                    a.c.managed_by == "deployment",
                    a.c.deployment_id == self.deployment_id,
                    a.c.revoked_at.is_(None),
                )
                .values(disabled_at=int(time.time()) if disabled else None)
            )
            if not result.rowcount:
                raise CredentialConflict()
            record(actor, "disabled" if disabled else "enabled", account_id)

        await self._change(change)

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
        self, account_id: str, actor: str, *, role_id: str, data: dict, token_id: Optional[str] = None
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
                    a.c.managed_by == "deployment",
                    a.c.role_id == role_id,
                    a.c.revoked_at.is_(None),
                    a.c.disabled_at.is_(None),
                    (a.c.expires_at.is_(None)) | (a.c.expires_at > now),
                )
                .with_for_update()
            )
            if account is None:
                raise CredentialConflict()
            if token_id:
                name = conn.scalar(
                    t.update()
                    .where(
                        t.c.service_account_id == account_id,
                        t.c.id == token_id,
                        t.c.revoked_at.is_(None),
                        t.c.expires_at > now,
                    )
                    .values(revoked_by=actor, revoked_at=now)
                    .returning(t.c.name)
                )
                if name is None:
                    raise CredentialConflict()
                data["name"] = name
            values = dict(
                data,
                id=str(uuid4()),
                service_account_id=account_id,
                created_at=now,
                created_by=actor,
                rotated_from_id=token_id,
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
