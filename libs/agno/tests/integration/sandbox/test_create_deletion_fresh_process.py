"""Deleting a session from a separate process that has a new database adapter and no coordinator in memory."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from test_create_deletion import bound, found_of, session_exists, set_found
from test_postgres import seed

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]

# The child knows nothing but the database: a new adapter on the same tables, and no sandbox coordinator.
CHILD = """
import asyncio, inspect, json, os, sys
from agno.db.postgres import AsyncPostgresDb, PostgresDb

adapter, sessions, runs, bindings, call, *ids = sys.argv[1:]

async def main():
    url = os.environ["AGNO_TEST_SANDBOX_DB_URL"]
    if adapter == "AsyncPostgresDb":
        url = os.environ.get("AGNO_TEST_SANDBOX_ASYNC_DB_URL") or url
    cls = {"PostgresDb": PostgresDb, "AsyncPostgresDb": AsyncPostgresDb}[adapter]
    db = cls(db_url=url, session_table=sessions, runs_table=runs, sandbox_table=bindings)
    assert not getattr(db, "sandbox_coordinators", None)
    try:
        result = db.delete_session(ids[0]) if call == "one" else db.delete_sessions(ids)
        if inspect.isawaitable(result):
            result = await result
        print(json.dumps({"ok": True}))
    except Exception as error:
        print(json.dumps({"ok": False, "error": type(error).__name__, "reason": getattr(error, "reason", None)}))

asyncio.run(main())
"""


async def delete_in_fresh_process(store, *session_ids):
    db = store.db
    here = Path(__file__).resolve().parent
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(here), *sys.path])}
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        CHILD,
        type(db).__name__,
        db.session_table_name,
        db.runs_table_name,
        db.sandbox_table_name,
        "one" if len(session_ids) == 1 else "many",
        *session_ids,
        env=env,
        cwd=str(here),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=120)
    assert process.returncode == 0, stderr.decode()[-2000:]
    return json.loads(stdout.decode().strip().splitlines()[-1])


async def test_the_new_process_keeps_the_reference_of_a_bound_unconfirmed_create(store):
    _, _, handle = await bound(store)
    assert await delete_in_fresh_process(store, "session") == {"ok": True}
    assert not await session_exists(store)
    assert await found_of(store) == handle.provider_ref


async def test_the_new_process_refuses_a_conflicting_reference_and_rolls_the_deletion_back(store):
    await bound(store, found="other-ref")
    outcome = await delete_in_fresh_process(store, "session")
    assert outcome["ok"] is False and outcome["error"] == "SandboxDeletionRefused"
    assert outcome["reason"] == "reference_conflict"
    assert await session_exists(store) and await found_of(store) == "other-ref"


async def test_the_new_process_deletes_nothing_in_a_bulk_delete_with_one_refusal(store):
    await bound(store, session_id="fine")
    await bound(store, session_id="conflicting", found="other-ref")
    outcome = await delete_in_fresh_process(store, "fine", "conflicting")
    assert outcome["ok"] is False and outcome["error"] == "SandboxDeletionRefused"
    assert await session_exists(store, "fine") and await session_exists(store, "conflicting")
    assert await found_of(store, "fine") is None


async def test_the_new_process_preserves_every_reference_in_a_bulk_delete(store):
    _, _, first = await bound(store, session_id="one")
    _, _, second = await bound(store, session_id="two")
    assert await delete_in_fresh_process(store, "one", "two") == {"ok": True}
    assert await found_of(store, "one") == first.provider_ref
    assert await found_of(store, "two") == second.provider_ref
    assert not await session_exists(store, "one") and not await session_exists(store, "two")


async def test_the_user_can_retry_from_the_new_process_once_the_conflict_is_resolved(store):
    _, _, handle = await bound(store, found="other-ref")
    assert (await delete_in_fresh_process(store, "session"))["ok"] is False
    await set_found(store, handle.provider_ref)
    assert await delete_in_fresh_process(store, "session") == {"ok": True}
    assert not await session_exists(store)
    assert await found_of(store) == handle.provider_ref


async def test_an_unresolved_attempt_outlives_the_deletion_and_stays_discoverable(store):
    _, attempt, _ = await bound(store)
    assert await delete_in_fresh_process(store, "session") == {"ok": True}
    remaining = await store.aget_create("session")
    assert remaining is not None and remaining["token"] == attempt["token"]


async def test_a_session_without_a_bound_computer_deletes_as_before(store):
    await seed(store)
    assert await delete_in_fresh_process(store, "session") == {"ok": True}
    assert not await session_exists(store)


async def test_a_new_process_can_delete_an_untracked_bound_session_without_a_tracking_table(store):
    from dataclasses import asdict

    from test_postgres import claim, computer

    store.track_unconfirmed_create = False
    await seed(store)
    state = await claim(store)

    async def bind(record):
        record["computer"] = asdict(computer(state))
        return record

    await store._aoperation(state.lease, bind)
    await store._transaction(lambda connection: store.creates.drop(connection))
    try:
        assert await delete_in_fresh_process(store, "session") == {"ok": True}
        assert not await session_exists(store)
    finally:
        await store._transaction(lambda connection: store.creates.create(connection))
        store.track_unconfirmed_create = True


async def test_a_new_process_refuses_a_tracked_deletion_if_the_tracking_table_is_missing(store):
    await bound(store)
    await store._transaction(lambda connection: store.creates.drop(connection))
    try:
        result = await delete_in_fresh_process(store, "session")
        assert result["ok"] is False and result["error"] == "SandboxDeletionRefused"
        assert await session_exists(store)
    finally:
        await store._transaction(lambda connection: store.creates.create(connection))
