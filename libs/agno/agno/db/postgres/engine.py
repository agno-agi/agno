"""PostgreSQL engines with Agno's connection-pool and JSON defaults."""

from importlib.util import find_spec
from os import getenv
from typing import Any, Dict, Literal, Optional, Union

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from agno.db.utils import json_serializer

_PoolMode = Literal["direct", "session", "transaction", "statement"]
_CONNECT_TIMEOUT = 3


def _engine_options(url: URL, *, pool_mode: Optional[_PoolMode] = None, **kwargs: Any) -> Dict[str, Any]:
    if pool_mode is not None:
        if pool_mode not in ("direct", "session", "transaction", "statement"):
            raise ValueError("pool_mode must be direct, session, transaction or statement")
        # Keep the endpoint declaration on the engine, out of the DSN and driver arguments.
        kwargs["execution_options"] = {**kwargs.get("execution_options", {}), "agno_pool_mode": pool_mode}
    # SQLAlchemy merges connect_args over the query. A default must never
    # turn into an override, including when libpq reads a service definition.
    args = kwargs.get("connect_args", {})
    if url.drivername in ("postgresql+psycopg", "postgresql+psycopg2", "postgresql+psycopg_async"):
        if not (
            getenv("PGCONNECT_TIMEOUT")
            or getenv("PGSERVICE")
            or any(key in args or key in url.query for key in ("connect_timeout", "service", "dsn", "conninfo"))
        ):
            kwargs["connect_args"] = {**args, "connect_timeout": _CONNECT_TIMEOUT}
    elif url.drivername == "postgresql+asyncpg" and "timeout" not in args:
        # asyncpg takes a numeric timeout, whereas URL query values are strings.
        try:
            value = url.query.get("timeout", str(_CONNECT_TIMEOUT))
            if not isinstance(value, str):
                raise ValueError
            timeout = float(value)
        except (TypeError, ValueError):
            raise ValueError("Expected a numeric asyncpg timeout") from None
        kwargs["connect_args"] = {**args, "timeout": timeout}
    return {"pool_pre_ping": True, "pool_recycle": 3600, "json_serializer": json_serializer, **kwargs}


def _postgres_url(db_url: Union[str, URL], *, asynchronous: bool = False) -> URL:
    try:
        url = make_url(db_url)
    except (ArgumentError, ValueError, TypeError):
        raise ValueError("Invalid PostgreSQL URL") from None
    if url.drivername in ("postgres", "postgresql"):
        # Support deployments with only the older driver or async-postgres extra installed.
        if find_spec("psycopg") is None:
            fallback = "asyncpg" if asynchronous else "psycopg2"
            if find_spec(fallback) is not None:
                return url.set(drivername=f"postgresql+{fallback}")
        return url.set(drivername="postgresql+psycopg")
    if url.get_backend_name() != "postgresql":
        raise ValueError("Expected a PostgreSQL URL")
    return url


def _serialized_url(db_url: Union[str, URL, None]) -> Union[str, URL, None]:
    """A password masked by SQLAlchemy cannot reconstruct a connection."""
    if db_url is not None:
        url = _postgres_url(db_url)
        if url.password == "***" or url.query.get("password") == "***":
            raise ValueError("A masked PostgreSQL URL cannot be restored. Register the database by id.")
    return db_url


def create_postgres_engine(db_url: Union[str, URL], *, pool_mode: Optional[_PoolMode] = None, **kwargs: Any) -> Engine:
    """Create a synchronous PostgreSQL engine without opening a connection.

    Defaults to pool_pre_ping=True, pool_recycle=3600 and Agno's JSON serializer.
    pool_mode declares the upstream endpoint for page storage. It does not
    configure SQLAlchemy's pool or change the server. Omit it for direct use.
    Other keyword arguments go to SQLAlchemy and override these defaults;
    use connect_args for driver options such as connection timeouts or TLS.
    Plain postgres:// and postgresql:// URLs select Psycopg 3. Explicit drivers
    and TLS settings are preserved. URL objects accept unescaped credentials.

    Psycopg delegates sslrootcert=system to libpq. To explicitly trust a CA
    file instead, pass both sslrootcert and sslmode="verify-full" in connect_args.

    Each call creates a new engine. Reuse it with PostgresDb(db_engine=engine),
    PgVector(db=db) and DbFileSystem(db=db) to share one pool. This factory does
    not cache engines. The default connection timeout is three seconds.
    Explicit settings, PGCONNECT_TIMEOUT and libpq services take precedence.
    """
    url = _postgres_url(db_url)
    options = _engine_options(url, pool_mode=pool_mode, **kwargs)
    try:
        return create_engine(url, **options)
    except (ArgumentError, ValueError) as exc:
        # Some dialects echo query arguments when validating connection options.
        if not url.query:
            raise
        raise type(exc)("Invalid PostgreSQL engine or URL options") from None


def create_async_postgres_engine(
    db_url: Union[str, URL], *, pool_mode: Optional[_PoolMode] = None, **kwargs: Any
) -> AsyncEngine:
    """Create an asynchronous PostgreSQL engine with create_postgres_engine's defaults.

    Like SQLAlchemy's create_async_engine, this is a synchronous factory: no
    await or connection is needed until the engine is used. Pass it to
    AsyncPostgresDb(db_engine=engine). Explicit drivers must support asyncio.
    """
    url = _postgres_url(db_url, asynchronous=True)
    options = _engine_options(url, pool_mode=pool_mode, **kwargs)
    try:
        return create_async_engine(url, **options)
    except (ArgumentError, ValueError) as exc:
        # Some dialects echo query arguments when validating connection options.
        if not url.query:
            raise
        raise type(exc)("Invalid PostgreSQL engine or URL options") from None
