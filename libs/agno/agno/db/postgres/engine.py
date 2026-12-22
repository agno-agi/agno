"""PostgreSQL engines with Agno's connection-pool and JSON defaults."""

from typing import Any, Dict, Literal, Optional, Union

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from agno.db.utils import json_serializer

_PoolMode = Literal["direct", "session", "transaction", "statement"]


def _engine_options(
    url: Optional[URL] = None, *, pool_mode: Optional[_PoolMode] = None, **kwargs: Any
) -> Dict[str, Any]:
    if pool_mode is not None:
        if pool_mode not in ("direct", "session", "transaction", "statement"):
            raise ValueError("pool_mode must be direct, session, transaction or statement")
        # Keep the endpoint declaration on the engine, out of the DSN and driver arguments.
        kwargs["execution_options"] = {**kwargs.get("execution_options", {}), "agno_pool_mode": pool_mode}
        # Prepared statements belong to one backend, which these poolers can change between transactions.
        if (
            pool_mode in ("transaction", "statement")
            and url is not None
            and url.get_driver_name() in ("psycopg", "psycopg_async")
            and "prepare_threshold" not in url.query
        ):
            kwargs["connect_args"] = {"prepare_threshold": None, **(kwargs.get("connect_args") or {})}
    return {"pool_pre_ping": True, "pool_recycle": 3600, "json_serializer": json_serializer, **kwargs}


def _postgres_url(db_url: Union[str, URL]) -> URL:
    url = make_url(db_url)
    if url.drivername in ("postgres", "postgresql"):
        return url.set(drivername="postgresql+psycopg")
    if url.get_backend_name() != "postgresql":
        raise ValueError("Expected a PostgreSQL URL")
    return url


def create_postgres_engine(db_url: Union[str, URL], *, pool_mode: Optional[_PoolMode] = None, **kwargs: Any) -> Engine:
    """Create a synchronous PostgreSQL engine without opening a connection.

    Defaults to pool_pre_ping=True, pool_recycle=3600 and Agno's JSON serializer.
    pool_mode declares the upstream endpoint for page storage. It does not
    configure SQLAlchemy's pool or change the server. Omit it for direct use.
    With Psycopg 3, transaction and statement modes disable automatic prepared
    statements unless you set prepare_threshold.
    Other keyword arguments go to SQLAlchemy and override these defaults;
    use connect_args for driver options such as connection timeouts or TLS.
    Plain postgres:// and postgresql:// URLs select Psycopg 3. Explicit drivers
    and TLS settings are preserved. URL objects accept unescaped credentials.

    Psycopg delegates sslrootcert=system to libpq. To explicitly trust a CA
    file instead, pass both sslrootcert and sslmode="verify-full" in connect_args.

    Each call creates a new engine. Reuse it with PostgresDb(db_engine=engine),
    PgVector(db=db) and DbFileSystem(db=db) to share one pool. This factory does
    not cache engines or read environment variables.
    """
    url = _postgres_url(db_url)
    return create_engine(url, **_engine_options(url, pool_mode=pool_mode, **kwargs))


def create_async_postgres_engine(
    db_url: Union[str, URL], *, pool_mode: Optional[_PoolMode] = None, **kwargs: Any
) -> AsyncEngine:
    """Create an asynchronous PostgreSQL engine with create_postgres_engine's defaults.

    Like SQLAlchemy's create_async_engine, this is a synchronous factory: no
    await or connection is needed until the engine is used. Pass it to
    AsyncPostgresDb(db_engine=engine). Explicit drivers must support asyncio.
    """
    url = _postgres_url(db_url)
    return create_async_engine(url, **_engine_options(url, pool_mode=pool_mode, **kwargs))
