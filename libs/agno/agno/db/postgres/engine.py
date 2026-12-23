"""PostgreSQL engines with Agno's connection-pool and JSON defaults."""

from importlib.util import find_spec
from ipaddress import ip_address
from os import getenv
from typing import Any, Dict, Literal, Optional, Sequence, Union

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from agno.db.utils import json_serializer

_PoolerMode = Literal["direct", "session", "transaction", "statement"]
_CONNECT_TIMEOUT = 3


def _engine_options(url: URL, *, pooler_mode: Optional[_PoolerMode] = None, **kwargs: Any) -> Dict[str, Any]:
    if pooler_mode is not None:
        if pooler_mode not in ("direct", "session", "transaction", "statement"):
            raise ValueError("pooler_mode must be direct, session, transaction or statement")
        # Keep the endpoint declaration on the engine, out of the DSN and driver arguments.
        kwargs["execution_options"] = {**(kwargs.get("execution_options") or {}), "agno_pooler_mode": pooler_mode}
    if url.get_driver_name() in ("psycopg", "psycopg_async"):
        connect_args = kwargs.get("connect_args") or {}
        if "prepare_threshold" not in connect_args:
            if "prepare_threshold" in url.query:
                # URL values arrive as strings, but Psycopg compares this one with an integer.
                try:
                    threshold = int(url.query["prepare_threshold"])  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    raise ValueError("prepare_threshold in the database URL must be an integer") from None
                kwargs["connect_args"] = {**connect_args, "prepare_threshold": threshold}
            elif pooler_mode in ("transaction", "statement"):
                # Prepared statements belong to one backend, which these poolers can change between transactions.
                kwargs["connect_args"] = {**connect_args, "prepare_threshold": None}
    # SQLAlchemy merges connect_args over the query. A default must never
    # turn into an override, including when libpq reads a service definition.
    args = kwargs.get("connect_args") or {}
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


def is_local_postgres_url(db_url: Union[str, URL], *, allowed_hosts: Sequence[str] = ()) -> bool:
    """Check an explicit PostgreSQL target without connecting or resolving DNS.

    Callers must separately control driver overrides such as connect_args and
    tunnels. A loopback address does not prove where the server is hosted.
    """
    try:
        url = _postgres_url(db_url)
    except ValueError:
        return False
    host = (url.host or "").lower()
    if not host or "," in host or "/" in host or isinstance(allowed_hosts, str):
        return False
    if url.drivername not in (
        "postgresql+psycopg",
        "postgresql+psycopg2",
        "postgresql+asyncpg",
        "postgresql+psycopg_async",
    ):
        return False
    overrides = {"host", "hostaddr", "service", "dsn", "conninfo", "unix_sock"}
    if overrides.intersection(k.lower() for k in url.query) or getenv("PGHOSTADDR") or getenv("PGSERVICE"):
        return False
    if url.port is not None and not 0 < url.port <= 65535:
        return False
    if host == "localhost" or host in {h.lower() for h in allowed_hosts}:
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _serialized_url(db_url: Union[str, URL, None]) -> Union[str, URL, None]:
    """A password masked by SQLAlchemy cannot reconstruct a connection."""
    if db_url is not None:
        url = _postgres_url(db_url)
        if url.password == "***" or url.query.get("password") == "***":
            raise ValueError("A masked PostgreSQL URL cannot be restored. Register the database by id.")
    return db_url


def create_postgres_engine(
    db_url: Union[str, URL], *, pooler_mode: Optional[_PoolerMode] = None, **kwargs: Any
) -> Engine:
    """Create a synchronous PostgreSQL engine without opening a connection.

    Defaults to pool_pre_ping=True, pool_recycle=3600 and Agno's JSON serializer.
    pooler_mode declares the upstream endpoint for page storage. It does not
    configure SQLAlchemy's pool or change the server. None (the default) means
    undeclared and is treated as "direct".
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
    not cache engines. The default connection timeout is three seconds.
    Explicit settings, PGCONNECT_TIMEOUT and libpq services take precedence.
    """
    url = _postgres_url(db_url)
    options = _engine_options(url, pooler_mode=pooler_mode, **kwargs)
    try:
        return create_engine(url, **options)
    except (ArgumentError, ValueError) as exc:
        # Some dialects echo query arguments when validating connection options.
        if not url.query:
            raise
        raise type(exc)("Invalid PostgreSQL engine or URL options") from None


def create_async_postgres_engine(
    db_url: Union[str, URL], *, pooler_mode: Optional[_PoolerMode] = None, **kwargs: Any
) -> AsyncEngine:
    """Create an asynchronous PostgreSQL engine with create_postgres_engine's defaults.

    Like SQLAlchemy's create_async_engine, this is a synchronous factory: no
    await or connection is needed until the engine is used. Pass it to
    AsyncPostgresDb(db_engine=engine). Explicit drivers must support asyncio.
    """
    url = _postgres_url(db_url, asynchronous=True)
    options = _engine_options(url, pooler_mode=pooler_mode, **kwargs)
    try:
        return create_async_engine(url, **options)
    except (ArgumentError, ValueError) as exc:
        # Some dialects echo query arguments when validating connection options.
        if not url.query:
            raise
        raise type(exc)("Invalid PostgreSQL engine or URL options") from None
