"""Create tracking and deletion on a one-connection pool, on real PostgreSQL; no provider calls."""

import asyncio

import pytest
import pytest_asyncio
from sqlalchemy import create_engine, select
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.ext.asyncio import create_async_engine
from test_create_deletion import bound, delete_one, found_of, register, session_exists
from test_create_tracking import commit_intent, load_attempt
from test_postgres import ASYNC_URL, URL, claim, seed

from agno.db.postgres import AsyncPostgresDb
from agno.exceptions import SandboxDeletionRefused
from agno.sandbox.postgres import _SandboxStore

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not URL, reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]

POOL_TIMEOUT = 2


@pytest_asyncio.fixture
async def tight(store):
    """The same tables as ``store`` through an engine that can hold one connection at a time."""
    asynchronous = isinstance(store.db, AsyncPostgresDb)
    options = dict(pool_size=1, max_overflow=0, pool_timeout=POOL_TIMEOUT)
    engine = create_async_engine(ASYNC_URL or URL, **options) if asynchronous else create_engine(URL, **options)
    db = type(store.db)(
        db_engine=engine,
        session_table=store.db.session_table_name,
        runs_table=store.db.runs_table_name,
        sandbox_table=store.db.sandbox_table_name,
    )
    narrow = _SandboxStore(db, track_unconfirmed_create=True)
    await narrow._ensure_tables()
    yield narrow
    if asynchronous:
        await engine.dispose()
    else:
        engine.dispose()


def in_use(narrow):
    return narrow.db.db_engine.pool.checkedout()


async def test_an_exhausted_pool_fails_the_next_operation_within_the_timeout_and_leaves_no_trace(store, tight):
    await seed(store, session_id="held", run_id="run-held")
    await seed(store, session_id="waiting", run_id="run-waiting")
    holder = await claim(tight, session_id="held", run_id="run-held")
    waiter = await claim(tight, session_id="waiting", run_id="run-waiting")
    inside, release = asyncio.Event(), asyncio.Event()

    async def hold(record):
        inside.set()
        await release.wait()
        return record

    operation = asyncio.create_task(tight._aoperation(holder.lease, hold))
    await asyncio.wait_for(inside.wait(), timeout=10)
    assert in_use(tight) == 1
    with pytest.raises(PoolTimeout):
        await asyncio.wait_for(commit_intent(tight, waiter), timeout=POOL_TIMEOUT + 10)
    assert await load_attempt(store, "waiting") is None
    release.set()
    await operation
    assert in_use(tight) == 0
    # Nothing was left half-done: the same operation succeeds once the connection is free.
    attempt = await commit_intent(tight, waiter)
    assert await load_attempt(store, "waiting") == attempt
    assert in_use(tight) == 0


async def test_a_deletion_that_preserves_a_reference_needs_no_second_connection(store, tight):
    _, _, handle = await bound(tight)
    register(tight)
    assert await asyncio.wait_for(delete_one(tight.db), timeout=POOL_TIMEOUT + 10)
    assert not await session_exists(store)
    assert await found_of(store) == handle.provider_ref
    assert in_use(tight) == 0


async def test_a_refused_deletion_returns_its_connection_to_the_pool(store, tight):
    await bound(tight, found="other-ref")
    register(tight)
    with pytest.raises(SandboxDeletionRefused):
        await asyncio.wait_for(delete_one(tight.db), timeout=POOL_TIMEOUT + 10)
    assert in_use(tight) == 0
    assert await session_exists(store)
    # The pool still serves the next caller.
    assert await tight._transaction(lambda c: c.execute(select(tight.creates)).first()) is not None
    assert in_use(tight) == 0


async def test_a_cancelled_caller_waits_for_the_operation_then_returns_its_connection(store, tight):
    await seed(store)
    state = await claim(tight)
    inside, finish = asyncio.Event(), asyncio.Event()

    async def hold(record):
        inside.set()
        await finish.wait()
        return record

    operation = asyncio.create_task(tight._aoperation(state.lease, hold))
    await asyncio.wait_for(inside.wait(), timeout=10)
    operation.cancel()
    await asyncio.sleep(0.5)
    # The next owner must not run while the provider operation still does, so the connection stays held.
    assert not operation.done() and in_use(tight) == 1
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(operation, timeout=10)
    assert in_use(tight) == 0
    assert await load_attempt(store, "session") is None
    attempt = await commit_intent(tight, state)
    assert await load_attempt(store, "session") == attempt
