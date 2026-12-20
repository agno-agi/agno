"""Provision named credentials using a schema owner before starting restricted workers."""

import argparse
import asyncio
import os

from sqlalchemy.engine import make_url

from agno.db.base import BaseDb
from agno.db.sql.service_account_tokens import CredentialStore


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", help="PostgreSQL schema (default: ai)")
    parser.add_argument("--table", help="Existing service account table (default: agno_service_accounts)")
    args = parser.parse_args()
    url = os.getenv("AGNO_DB_URL")
    if not url:
        parser.error("Set AGNO_DB_URL to a synchronous SQLAlchemy database URL")
    db: BaseDb
    backend = make_url(url).get_backend_name()
    if backend == "postgresql":
        from agno.db.postgres import PostgresDb

        db = PostgresDb(db_url=url, db_schema=args.schema, service_accounts_table=args.table)
    elif backend == "sqlite" and not args.schema:
        from agno.db.sqlite import SqliteDb

        db = SqliteDb(db_url=url, service_accounts_table=args.table)
    else:
        parser.error("Use PostgreSQL or SQLite. Only PostgreSQL accepts --schema")
    if asyncio.run(CredentialStore._prepare(db, "", migrate=True)) is None:
        raise RuntimeError("Could not provision service account credentials")


if __name__ == "__main__":
    _main()
