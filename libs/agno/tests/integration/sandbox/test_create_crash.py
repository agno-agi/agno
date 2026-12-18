"""A process that dies abruptly around the intent commit, run as a real separate process against PostgreSQL."""

import asyncio
import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, update
from test_create_tracking import load_attempt
from test_postgres import claim

from agno.sandbox.base import SandboxError

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]

# The child claims a session and writes the intent, then is killed without any cleanup: before the
# transaction reaches the database, or immediately after the database acknowledged the commit. It runs
# either adapter, and each adapter's own driver commit is what the kill waits for.
CHILD = """
import asyncio, inspect, os, sys
from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.sandbox.postgres import _SandboxStore
from test_create_tracking import commit_intent
from test_postgres import claim, seed

mode, adapter, sessions, runs, bindings = sys.argv[1:6]

def die_after(commit_owner, name, armed):
    original = getattr(commit_owner, name)
    def acknowledged(self):
        result = original(self)
        if not inspect.isawaitable(result):
            if armed:
                os._exit(9)
            return result
        # asyncpg and psycopg's async connection return an awaitable; the exit follows its completion.
        async def finish():
            await result
            if armed:
                os._exit(9)
        return finish()
    setattr(commit_owner, name, acknowledged)

async def main():
    url = os.environ["AGNO_TEST_SANDBOX_DB_URL"]
    if adapter == "AsyncPostgresDb":
        url = os.environ.get("AGNO_TEST_SANDBOX_ASYNC_DB_URL") or url
    cls = {"PostgresDb": PostgresDb, "AsyncPostgresDb": AsyncPostgresDb}[adapter]
    db = cls(db_url=url, session_table=sessions, runs_table=runs, sandbox_table=bindings)
    store = _SandboxStore(db, track_unconfirmed_create=True)
    await store._ensure_tables()
    await seed(store)
    state = await claim(store)
    original = store._write_create_attempt
    armed = []
    def written(*args, **kwargs):
        original(*args, **kwargs)
        if mode == "before_commit":
            os._exit(9)
        armed.append(True)
    store._write_create_attempt = written
    # Dies once the database has acknowledged the commit that carries the intent. The flag list is
    # shared, so the hook stays disarmed until the intent has been written.
    if "asyncpg" in url.split("://")[0]:
        from asyncpg.transaction import Transaction
        commit_owner = Transaction
    elif adapter == "AsyncPostgresDb":
        import psycopg
        commit_owner = psycopg.AsyncConnection
    else:
        import psycopg
        commit_owner = psycopg.Connection
    die_after(commit_owner, "commit", armed)
    await commit_intent(store, state)

asyncio.run(main())
"""


async def run_child(store, mode, adapter):
    db = store.db
    here = Path(__file__).resolve().parent
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(here), *sys.path])}
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        CHILD,
        mode,
        adapter,
        db.session_table_name,
        db.runs_table_name,
        db.sandbox_table_name,
        env=env,
        cwd=str(here),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await asyncio.wait_for(process.communicate(), timeout=60)
    assert process.returncode == 9, stderr.decode()[-2000:]


CHILD_ADAPTERS = pytest.mark.parametrize("child", ["PostgresDb", "AsyncPostgresDb"])


@CHILD_ADAPTERS
async def test_a_process_killed_before_the_intent_commits_leaves_no_row(store, child):
    await run_child(store, "before_commit", child)
    assert await load_attempt(store) is None


@CHILD_ADAPTERS
async def test_a_process_killed_right_after_the_intent_commit_leaves_the_row(store, child):
    await run_child(store, "after_commit", child)
    attempt = await load_attempt(store)
    assert attempt is not None and attempt["found"] is None and attempt["token"]


@CHILD_ADAPTERS
async def test_a_successor_after_the_crash_finds_the_row_and_cannot_discharge_it_as_unsent(store, child):
    await run_child(store, "after_commit", child)
    attempt = await load_attempt(store)
    # The dead process still holds its lease; let it lapse as it would after its duration.
    await store._transaction(lambda c: c.execute(update(store.bindings).values(expires_at=func.clock_timestamp())))
    successor = await claim(store, owner="successor")
    assert await load_attempt(store) == attempt

    async def discharge(record):
        record["create_resolution"] = {"kind": "unsent", "token": attempt["token"]}
        return record

    # Unsent holds only for the epoch that wrote the intent; the successor has a newer one.
    with pytest.raises(SandboxError, match="required transition"):
        await store._aoperation(successor.lease, discharge)
    assert await load_attempt(store) == attempt
