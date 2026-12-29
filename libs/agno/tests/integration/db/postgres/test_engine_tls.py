"""Use an isolated local TLS server with a private CA and a certificate for localhost.

Set AGNO_TEST_POSTGRES_TLS_URL to a plain PostgreSQL URL on localhost and
AGNO_TEST_POSTGRES_CA to the PEM root. Requires Psycopg with libpq 16+.
"""

import os

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from agno.db.postgres import AsyncPostgresDb, PostgresDb, create_async_postgres_engine, create_postgres_engine
from agno.db.postgres._bounded import bounded_engine


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_psycopg_verifies_trust_and_hostname(asynchronous, monkeypatch, tmp_path):
    ca = os.getenv("AGNO_TEST_POSTGRES_CA")
    if not ca or not os.getenv("AGNO_TEST_POSTGRES_TLS_URL"):
        pytest.skip("requires a local PostgreSQL TLS server and its CA")
    url = make_url(os.environ["AGNO_TEST_POSTGRES_TLS_URL"])
    assert url.host == "localhost"
    url = url.update_query_dict({"sslrootcert": "system", "hostaddr": "127.0.0.1"})
    query = text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")

    async def check(endpoint=url, **options):
        if asynchronous:
            engine = create_async_postgres_engine(endpoint, connect_args=options)
            try:
                async with AsyncPostgresDb(db_engine=engine).db_engine.connect() as conn:
                    assert await conn.scalar(query) is True
            finally:
                await engine.dispose()
        else:
            engine = create_postgres_engine(endpoint, connect_args=options)
            pages = bounded_engine(engine, capacity=1)
            try:
                with PostgresDb(db_engine=engine).db_engine.connect() as conn:
                    assert conn.scalar(query) is True
                with pages.connect() as conn:
                    assert conn.scalar(query) is True
            finally:
                pages.dispose()
                engine.dispose()

    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path))
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    with pytest.raises(OperationalError, match="certificate verify failed"):
        await check()
    await check(sslrootcert=ca, sslmode="verify-full")
    monkeypatch.setenv("SSL_CERT_FILE", ca)
    await check()
    with pytest.raises(OperationalError, match="does not match host name"):
        await check(url.set(host="wrong.invalid"))
    with pytest.raises(OperationalError, match="weak sslmode"):
        await check(sslmode="require")
    with pytest.raises(OperationalError, match="does not exist"):
        await check(sslrootcert=str(tmp_path / "missing.pem"), sslmode="verify-full")


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_url_database_verifies_system_roots(asynchronous, monkeypatch):
    ca = os.getenv("AGNO_TEST_POSTGRES_CA")
    if not ca or not os.getenv("AGNO_TEST_POSTGRES_TLS_URL"):
        pytest.skip("requires a local PostgreSQL TLS server and its CA")
    monkeypatch.setenv("SSL_CERT_FILE", ca)
    url = make_url(os.environ["AGNO_TEST_POSTGRES_TLS_URL"])
    assert url.host == "localhost"
    endpoint = url.set(drivername="postgres").update_query_dict({"sslrootcert": "system", "hostaddr": "127.0.0.1"})
    sql = text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
    if asynchronous:
        db = AsyncPostgresDb(db_url=endpoint)
        try:
            async with db.db_engine.connect() as conn:
                assert await conn.scalar(sql) is True
        finally:
            await db.db_engine.dispose()
    else:
        db = PostgresDb(db_url=endpoint)
        try:
            with db.db_engine.connect() as conn:
                assert conn.scalar(sql) is True
        finally:
            db.db_engine.dispose()
