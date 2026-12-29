"""Dedicated bounded pools retaining configured PostgreSQL connection behavior."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
from math import ceil
from threading import Lock
from time import monotonic
from weakref import WeakSet

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.pool import QueuePool
from sqlalchemy.util.queue import Queue

from agno.db.postgres.engine import _CONNECT_TIMEOUT
from agno.utils.bounded import WorkBudget

_connecting: ContextVar = ContextVar("agno_bounded_connect", default=None)
_configured: WeakSet = WeakSet()
_configuration_lock = Lock()
_checkout_budget: ContextVar = ContextVar("agno_checkout_budget", default=None)
_optional_checkout: ContextVar = ContextVar("agno_optional_checkout", default=None)


class ConnectionUnavailable(TimeoutError):
    """Optional work requires a new connection instead of a pooled connection."""


class _BudgetQueue(Queue):
    def get(self, block=True, timeout=None):
        budget = _checkout_budget.get()
        if block and budget is not None:
            remaining = budget.remaining()
            optional_deadline = _optional_checkout.get()
            if optional_deadline is not None:
                remaining = min(remaining, max(0, optional_deadline - monotonic()))
            timeout = remaining if timeout is None else min(timeout, remaining)
        return super().get(block, timeout)


class _BudgetPool(QueuePool):
    # Keep SQLAlchemy diagnostics independent of the application debug level.
    _sqla_logger_namespace = "sqlalchemy.pool.agno"
    _queue_class = _BudgetQueue


@contextmanager
def optional_connection(budget: WorkBudget):
    """Bound optional pool waits; connection establishment stays on the primary path.

    A new connection's transport handshake cannot honor a subsecond SQL deadline.
    Callers can instead execute optional work serially on their existing snapshot.
    """
    token = _optional_checkout.set(monotonic() + 0.025)
    try:
        with primary_connection(budget):
            yield
    except PoolTimeout as exc:
        raise ConnectionUnavailable("optional_connection_unavailable") from exc
    finally:
        _optional_checkout.reset(token)


@contextmanager
def primary_connection(budget: WorkBudget):
    """Limit pool checkout to this operation's deadline without changing shared state."""
    token = _checkout_budget.set(budget)
    try:
        budget.remaining()
        yield
    finally:
        _checkout_budget.reset(token)


def bounded_engine(source: Engine, *, capacity: int) -> Engine:
    """Copy pool capacity while preserving connect_args and existing credential hooks.

    SQLAlchemy's default creator retains its original connection configuration.
    Arbitrary custom creators must remain outside these deadline-controlled paths.
    """
    if source.dialect.name != "postgresql" or source.dialect.driver not in ("psycopg", "psycopg2"):
        raise ValueError("Bounded PostgreSQL operations require the psycopg or psycopg2 driver")
    creator = source.pool._creator
    if getattr(creator, "__module__", None) != "sqlalchemy.engine.create":
        raise ValueError("Bounded PostgreSQL pools require connect_args or do_connect hooks, not custom creators")
    mode = source.get_execution_options().get("agno_pooler_mode", "direct")
    with _configuration_lock:
        if source not in _configured:

            def connect(dialect, connection_record, args, params):
                active_mode = _connecting.get()
                if active_mode is not None:
                    bounded = dict(params)
                    # A nonpositive libpq timeout disables the limit. Keep shorter
                    # application limits without letting a stalled dial hold a worker.
                    # Round up so a subsecond limit does not become zero.
                    try:
                        timeout = ceil(float(bounded.get("connect_timeout") or 0))
                    except (TypeError, ValueError, OverflowError):
                        raise ValueError("Invalid PostgreSQL connect_timeout") from None
                    bounded["connect_timeout"] = timeout if 0 < timeout < _CONNECT_TIMEOUT else _CONNECT_TIMEOUT
                    # Transaction poolers can reject startup options and cannot
                    # retain session settings. The limiter sets local limits instead.
                    if active_mode == "direct":
                        options = bounded.get("options", "")
                        bounded["options"] = options + " -c statement_timeout=30000 -c lock_timeout=30000"
                    return dialect.connect(*args, **bounded)
                return None

            event.listen(source, "do_connect", connect)
            _configured.add(source)
    original_pool = source.pool

    def create(connection_record):
        if _optional_checkout.get() is not None:
            raise ConnectionUnavailable("optional_connection_unavailable")
        token = _connecting.set(mode)
        try:
            # The original creator includes connect_args and credential listeners.
            connection = original_pool._invoke_creator(connection_record)
            if mode == "session":
                # PgBouncer may reject or discard startup options. A session
                # pool keeps these settings for this connection's lifetime.
                try:
                    with closing(connection.cursor()) as cursor:
                        cursor.execute(
                            "SELECT set_config('statement_timeout', '30000', false), "
                            "set_config('lock_timeout', '30000', false)"
                        )
                    connection.commit()
                except BaseException:
                    connection.close()
                    raise
            return connection
        finally:
            _connecting.reset(token)

    pool = _BudgetPool(
        create,
        pool_size=capacity,
        max_overflow=0,
        timeout=3,
        pre_ping=True,
        echo=source.pool.echo,
        recycle=300,
        _dispatch=source.pool.dispatch,
        dialect=source.dialect,
    )

    @event.listens_for(pool, "checkout")
    def require_transactions(connection, record, proxy):
        # SQLAlchemy applies the source isolation level after the driver connects.
        # A page publication or quota update must roll back as a unit, even when
        # the application uses autocommit on its own connections.
        if connection.autocommit:
            connection.autocommit = False

    return create_engine(source.url, pool=pool)
