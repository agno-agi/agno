"""Add nullable service account bindings and named credentials on SQLite and PostgreSQL."""

from typing import Any

from agno.db.base import AsyncBaseDb, BaseDb


def supports_credentials(db: Any) -> bool:
    engine = getattr(db, "db_engine", None)
    return getattr(getattr(engine, "dialect", None), "name", None) in ("sqlite", "postgresql")


def _upgrade(conn: Any, db: Any, table_name: str) -> bool:
    from sqlalchemy import Column, MetaData, String, Table, inspect
    from sqlalchemy.schema import CreateColumn

    from agno.db.schemas.service_account_tokens import (
        DECLARED_ACCOUNT_COLUMNS,
        credential_audit_table,
        credential_token_table,
    )
    from agno.db.sql.service_account_tokens import _prepare_tables

    schema = getattr(db, "db_schema", None)
    if not inspect(conn).has_table(table_name, schema=schema):
        return False

    # The FK only needs the parent key. Avoid reflecting the table before the provisioning lock.
    accounts = Table(table_name, MetaData(), Column("id", String, primary_key=True), schema=schema)
    audit = credential_audit_table(accounts, db.authz_audit_table_name)
    _prepare_tables(conn, credential_token_table(accounts), audit, create=True)
    # Reinspect under the provisioning lock in case another process just migrated.
    columns = {c["name"] for c in inspect(conn).get_columns(table_name, schema=schema)}
    name = conn.dialect.identifier_preparer.format_table(accounts)
    for key, spec in DECLARED_ACCOUNT_COLUMNS.items():
        if key not in columns:
            column = CreateColumn(Column(key, spec["type"], nullable=True)).compile(dialect=conn.dialect)
            conn.exec_driver_sql(f"ALTER TABLE {name} ADD COLUMN {column}")
    return True


def up(db: BaseDb, table_type: str, table_name: str) -> bool:
    if table_type != "service_accounts" or not supports_credentials(db):
        return False
    with db.db_engine.begin() as conn:  # type: ignore[attr-defined]
        return _upgrade(conn, db, table_name)


async def async_up(db: AsyncBaseDb, table_type: str, table_name: str) -> bool:
    if table_type != "service_accounts" or not supports_credentials(db):
        return False
    async with db.db_engine.begin() as conn:  # type: ignore[attr-defined]
        return await conn.run_sync(_upgrade, db, table_name)


def down(db: BaseDb, table_type: str, table_name: str) -> bool:
    # Older releases tolerate the additional columns. Never discard credentials or audit history.
    return False


async def async_down(db: AsyncBaseDb, table_type: str, table_name: str) -> bool:
    return False


async def credentials_pending(db: Any) -> bool:
    from agno.db.schemas.service_account_tokens import (
        DECLARED_ACCOUNT_COLUMNS,
        credential_audit_table,
        credential_token_table,
    )
    from agno.db.sql.service_account_tokens import _accounts, _prepare_tables, _transaction

    accounts = await _accounts(db)
    if accounts is None:
        return False
    if not DECLARED_ACCOUNT_COLUMNS.keys() <= set(accounts.c.keys()):
        return True
    audit = credential_audit_table(accounts, db.authz_audit_table_name)
    return not await _transaction(db, _prepare_tables, credential_token_table(accounts), audit, False)
