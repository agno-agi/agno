"""Shared PostgreSQL and SQLite schema for declared service account credentials."""

from typing import Any, Dict

from sqlalchemy import BigInteger, Column, ForeignKey, Index, MetaData, String, Table

from agno.db.schemas.authz import AUTHZ_AUDIT_TABLE_SCHEMA

# Older account tables can still serve legacy PATs and tokenless identities.
DECLARED_ACCOUNT_COLUMNS: Dict[str, Dict[str, Any]] = {
    "managed_by": {"type": String, "nullable": True},
    "role_id": {"type": String, "nullable": True},
    "retired_at": {"type": BigInteger, "nullable": True},
    "disabled_at": {"type": BigInteger, "nullable": True},
    "deployment_id": {"type": String, "nullable": True},
}


def credential_audit_table(accounts: Table, name: str) -> Table:
    schema: Dict[str, Any] = AUTHZ_AUDIT_TABLE_SCHEMA
    return Table(
        name,
        MetaData(),
        *(Column(key, spec["type"], **{k: v for k, v in spec.items() if k != "type"}) for key, spec in schema.items()),
        schema=accounts.schema,
    )


def credential_token_table(accounts: Table) -> Table:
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
