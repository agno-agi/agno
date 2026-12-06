"""Session deletion must preserve or refuse for an unconfirmed create, on real PostgreSQL; no provider calls."""

import asyncio
import os
from dataclasses import asdict

import pytest
from sqlalchemy import event, text
from test_create_recovery import holding_row_lock
from test_create_tracking import commit_intent
from test_postgres import claim, computer, seed

from agno.db.postgres import AsyncPostgresDb
from agno.exceptions import SandboxDeletionRefused
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.postgres import _SandboxStore

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]


class Recorder:
    """Stands in for the release step so a test can see whether cleanup was dispatched."""

    def __init__(self):
        self.released = []

    def __call__(self, leftovers):
        self.released.append(leftovers)

    async def acall(self, leftovers):
        self.released.append(leftovers)


def register(store, *, agent_ids=("agent",)):
    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store, coordinator.agent_ids = store, set(agent_ids)
    coordinator.release_deleted_sessions = recorder = Recorder()
    coordinator.arelease_deleted_sessions = recorder.acall
    store.db.sandbox_coordinators = [coordinator]
    return coordinator


async def delete_one(db, session_id="session", user_id=None):
    if isinstance(db, AsyncPostgresDb):
        return await db.delete_session(session_id, user_id=user_id)
    return await asyncio.to_thread(db.delete_session, session_id, user_id)


async def delete_many(db, session_ids, user_id=None):
    if isinstance(db, AsyncPostgresDb):
        return await db.delete_sessions(session_ids, user_id=user_id)
    return await asyncio.to_thread(db.delete_sessions, session_ids, user_id)


async def bound(store, found=None, session_id="session"):
    """A claimed session with an intent and a bound computer of the same identity."""
    await seed(store, session_id=session_id, run_id="run-" + session_id)
    state = await claim(store, session_id=session_id, run_id="run-" + session_id)
    attempt = await commit_intent(store, state)
    handle = computer(state)
    handle = type(handle)(**{**asdict(handle), "session_id": session_id})

    async def bind(record):
        record.update(computer=asdict(handle), computer_stopped=False)
        return record

    await store._aoperation(state.lease, bind)
    await set_found(store, found, session_id)
    return state, attempt, handle


async def set_found(store, value, session_id="session"):
    await store._transaction(
        lambda c: c.execute(
            text(
                f'UPDATE "{store.db.db_schema}"."{store.db.sandbox_create_table_name}" SET found = :v WHERE session_id = :s'
            ),
            {"v": value, "s": session_id},
        )
    )


async def found_of(store, session_id="session"):
    def read(c):
        return c.execute(
            text(
                f'SELECT found FROM "{store.db.db_schema}"."{store.db.sandbox_create_table_name}" WHERE session_id = :s'
            ),
            {"s": session_id},
        ).scalar_one_or_none()

    return await store._transaction(read)


async def session_exists(store, session_id="session"):
    def read(c):
        return c.execute(
            text(f'SELECT 1 FROM "{store.db.db_schema}"."{store.db.session_table_name}" WHERE session_id = :s'),
            {"s": session_id},
        ).first()

    return await store._transaction(read) is not None


async def test_unrecorded_reference_is_written_into_the_row_when_the_session_is_deleted(store):
    _, attempt, handle = await bound(store)
    coordinator = register(store)
    assert await delete_one(store.db)
    assert not await session_exists(store)
    assert await found_of(store) == handle.provider_ref
    assert len(coordinator.release_deleted_sessions.released) == 1


async def test_an_already_recorded_reference_is_left_alone(store):
    _, _, handle = await bound(store, found="ref")
    register(store)
    assert await delete_one(store.db)
    assert await found_of(store) == "ref"


async def test_a_different_recorded_reference_refuses_and_rolls_everything_back(store):
    await bound(store, found="other-ref")
    coordinator = register(store)
    with pytest.raises(SandboxDeletionRefused) as refused:
        await delete_one(store.db)
    assert refused.value.reason == "reference_conflict"
    assert refused.value.session_ids == ["session"]
    assert refused.value.status_code == 409
    assert "other-ref" not in str(refused.value)
    assert await session_exists(store)
    assert await found_of(store) == "other-ref"
    assert coordinator.release_deleted_sessions.released == []


async def test_a_malformed_binding_refuses(store):
    state, _, _ = await bound(store)

    async def corrupt(record):
        record["computer"] = {"unexpected": True}
        return record

    await store._aoperation(state.lease, corrupt)
    register(store)
    with pytest.raises(SandboxDeletionRefused) as refused:
        await delete_one(store.db)
    assert refused.value.reason == "record_malformed"
    assert await session_exists(store)


@pytest.mark.parametrize("record", ['"text"', "[1]"])
async def test_a_binding_record_that_is_not_an_object_refuses(store, record):
    await bound(store)
    schema, table = store.db.db_schema, store.db.sandbox_table_name
    await store._transaction(
        lambda c: c.execute(
            text(f'UPDATE "{schema}"."{table}" SET record = CAST(:record AS jsonb)'), {"record": record}
        )
    )
    register(store)
    with pytest.raises(SandboxDeletionRefused) as refused:
        await delete_one(store.db)
    assert refused.value.reason == "record_malformed"
    assert await session_exists(store)


async def test_no_row_for_this_identity_lets_the_deletion_and_cleanup_proceed(store):
    state, attempt, _ = await bound(store)
    await store._transaction(
        lambda c: c.execute(text(f'DELETE FROM "{store.db.db_schema}"."{store.db.sandbox_create_table_name}"'))
    )
    coordinator = register(store)
    assert await delete_one(store.db)
    assert len(coordinator.release_deleted_sessions.released) == 1


async def test_a_row_of_another_generation_is_not_this_computers_and_does_not_block(store):
    _, attempt, _ = await bound(store)
    await store._transaction(
        lambda c: c.execute(
            text(
                f'UPDATE "{store.db.db_schema}"."{store.db.sandbox_create_table_name}" SET generation = generation + 1'
            )
        )
    )
    register(store)
    assert await delete_one(store.db)
    assert await found_of(store) is None


async def test_a_stopped_or_missing_computer_needs_no_preservation(store):
    state, _, _ = await bound(store)

    async def stopped(record):
        record.update(computer=None, computer_stopped=True)
        return record

    await store._aoperation(state.lease, stopped)
    register(store)
    assert await delete_one(store.db)
    assert await found_of(store) is None


async def test_a_missing_tracking_table_refuses_when_a_computer_is_bound(store):
    await bound(store)
    register(store)
    name = store.db.sandbox_create_table_name
    schema = store.db.db_schema
    await store._transaction(lambda c: c.execute(text(f'ALTER TABLE "{schema}"."{name}" RENAME TO "{name}_away"')))
    try:
        with pytest.raises(SandboxDeletionRefused) as refused:
            await delete_one(store.db)
        assert refused.value.reason == "preservation_unavailable"
        assert await session_exists(store)
    finally:
        await store._transaction(lambda c: c.execute(text(f'ALTER TABLE "{schema}"."{name}_away" RENAME TO "{name}"')))


async def test_a_non_default_isolation_level_refuses(store):
    await bound(store)
    register(store)
    store.db.db_engine.update_execution_options(isolation_level="SERIALIZABLE")
    try:
        with pytest.raises(SandboxDeletionRefused) as refused:
            await delete_one(store.db)
    finally:
        store.db.db_engine.update_execution_options(isolation_level="READ COMMITTED")
    assert refused.value.reason == "unsupported_connection"
    assert await session_exists(store)


async def test_a_fresh_process_that_has_not_prepared_its_tables_still_preserves(store):
    _, _, handle = await bound(store)
    fresh = _SandboxStore(store.db, track_unconfirmed_create=True)
    assert not fresh._tables_ready
    register(fresh)
    assert await delete_one(store.db)
    assert await found_of(store) == handle.provider_ref


async def test_a_delete_scoped_to_another_user_neither_writes_nor_reveals(store):
    await bound(store)
    coordinator = register(store)
    await set_found(store, "other-ref")
    assert not await delete_one(store.db, user_id="someone-else")
    await delete_many(store.db, ["session"], user_id="someone-else")
    assert await session_exists(store)
    assert await found_of(store) == "other-ref"
    assert coordinator.release_deleted_sessions.released == []


async def test_a_bulk_delete_with_one_refusal_deletes_nothing(store):
    await bound(store, session_id="fine")
    await bound(store, session_id="conflicting", found="other-ref")
    coordinator = register(store)
    with pytest.raises(SandboxDeletionRefused) as refused:
        await delete_many(store.db, ["fine", "conflicting"])
    assert refused.value.session_ids == ["conflicting"]
    assert await session_exists(store, "fine") and await session_exists(store, "conflicting")
    assert await found_of(store, "fine") is None
    assert coordinator.release_deleted_sessions.released == []


async def test_a_bulk_delete_without_conflict_preserves_every_reference(store):
    await bound(store, session_id="one")
    await bound(store, session_id="two")
    register(store)
    await delete_many(store.db, ["one", "two"])
    assert await found_of(store, "one") == "ref" and await found_of(store, "two") == "ref"
    assert not await session_exists(store, "one") and not await session_exists(store, "two")


async def test_the_user_can_retry_a_refused_deletion(store):
    await bound(store, found="other-ref")
    coordinator = register(store)
    with pytest.raises(SandboxDeletionRefused):
        await delete_one(store.db)
    await set_found(store, "ref")
    assert await delete_one(store.db)
    assert not await session_exists(store)
    assert len(coordinator.release_deleted_sessions.released) == 1


async def test_a_coordinator_that_did_not_opt_in_does_not_touch_the_table(store):
    store.track_unconfirmed_create = False
    _, attempt, _ = await bound(store)
    await store._transaction(
        lambda connection: connection.execute(
            store.creates.insert().values(
                namespace=store.namespace, session_id="session", **{**attempt, "found": "other-ref"}
            )
        )
    )
    assert await found_of(store) == "other-ref"
    register(store)
    assert await delete_one(store.db)
    assert await found_of(store) == "other-ref"


async def test_other_collection_failures_still_fail_open(store):
    await bound(store)
    coordinator = register(store)

    def broken(*args, **kwargs):
        raise RuntimeError("read failed")

    coordinator.collect_deleted_sessions = broken
    assert await delete_one(store.db)
    assert not await session_exists(store)


async def test_a_lock_timeout_on_the_tracking_row_refuses(store):
    await bound(store)
    register(store)
    engine = store.db.db_engine.sync_engine if isinstance(store.db, AsyncPostgresDb) else store.db.db_engine

    def short_timeout(dbapi_connection, record, proxy):
        cursor = dbapi_connection.cursor()
        cursor.execute("SET lock_timeout = '300ms'")
        cursor.close()
        dbapi_connection.commit()

    event.listen(engine, "checkout", short_timeout)
    try:
        async with holding_row_lock(store):
            with pytest.raises(SandboxDeletionRefused) as refused:
                await asyncio.wait_for(delete_one(store.db), timeout=20)
    finally:
        event.remove(engine, "checkout", short_timeout)
    assert refused.value.reason == "preservation_unavailable"
    assert await session_exists(store)
    assert await found_of(store) is None


async def test_a_deletion_that_arrives_during_a_binding_operation_waits_and_preserves_what_it_binds(store):
    await seed(store)
    state = await claim(store)
    await commit_intent(store, state)
    register(store)
    inside, release = asyncio.Event(), asyncio.Event()
    handle = computer(state)

    async def bind(record):
        inside.set()
        await release.wait()
        record.update(computer=asdict(handle), computer_stopped=False)
        return record

    operation = asyncio.create_task(store._aoperation(state.lease, bind))
    await asyncio.wait_for(inside.wait(), timeout=10)
    deletion = asyncio.create_task(delete_one(store.db))
    await asyncio.sleep(0.5)
    assert not deletion.done()
    release.set()
    await operation
    assert await asyncio.wait_for(deletion, timeout=20)
    assert await found_of(store) == handle.provider_ref


async def test_an_unrelated_registered_agent_cannot_bypass_the_deletion_guard(store):
    await bound(store, found="other-ref")
    coordinator = register(store, agent_ids=("another-agent",))
    with pytest.raises(SandboxDeletionRefused) as refused:
        await delete_one(store.db)
    assert refused.value.reason == "reference_conflict"
    assert await session_exists(store)
    assert await found_of(store) == "other-ref"
    assert coordinator.release_deleted_sessions.released == []


@pytest.mark.parametrize("unsupported", ["driver", "sqlalchemy"])
@pytest.mark.parametrize("tracked", [True, False])
async def test_an_unsupported_deleting_process_refuses_only_tracked_bindings(store, monkeypatch, unsupported, tracked):
    from sqlalchemy.engine.interfaces import Dialect

    store.track_unconfirmed_create = tracked
    await bound(store)
    with monkeypatch.context() as patch:
        if unsupported == "driver":
            patch.setattr(store.db.db_engine.dialect, "driver", "psycopg2")
        else:
            patch.delattr(Dialect, "detect_autocommit_setting")
        if tracked:
            with pytest.raises(SandboxDeletionRefused):
                await delete_one(store.db)
        else:
            assert await delete_one(store.db)
    store.track_unconfirmed_create = True
    assert await session_exists(store) is tracked
    if tracked:
        assert await found_of(store) is None
