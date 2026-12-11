"""Persistent create intent transactions on real PostgreSQL; no provider or model calls."""

import asyncio
import os
from dataclasses import asdict
from uuid import uuid4

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from test_postgres import claim, computer, dispose, new_db, seed

from agno.db.postgres import AsyncPostgresDb
from agno.sandbox.base import SandboxError
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.postgres import SandboxSessionBusy, _SandboxStore

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]


SCOPE = {"namespace": "test", "endpoint": "digest", "organization": "org", "target": "us"}


async def commit_intent(store, state):
    attempt = {
        "agent_id": state.lease.agent_id,
        "generation": state.record["generation"],
        "epoch": state.lease.epoch,
        "token": uuid4().hex,
        "scope": SCOPE,
        "found": None,
    }

    async def persist(record):
        record["create_attempt"] = attempt
        return record

    await store._aoperation(state.lease, persist)
    return attempt


@pytest.mark.parametrize("agent_id", ["agent", "different-agent"])
async def test_intent_survives_restart_and_session_recreation(store, agent_id):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    other_db = new_db(type(store.db), store.db.session_table_name.removeprefix("sb_sessions_"))
    fresh = _SandboxStore(other_db, track_unconfirmed_create=True)
    try:
        assert await fresh._transaction(lambda connection: fresh._load_create_attempt(connection, "session")) == attempt
        if isinstance(store.db, AsyncPostgresDb):
            assert await store.db.delete_session("session")
        else:
            assert await asyncio.to_thread(store.db.delete_session, "session")
        assert await fresh._transaction(lambda connection: fresh._load_create_attempt(connection, "session")) == attempt
        assert await fresh._transaction(lambda connection: connection.execute(select(fresh.bindings)).first()) is None

        recreated = await fresh.aclaim(
            agent_id=agent_id,
            session_id="session",
            user_id="user",
            run_id="new-run",
            owner="new-owner",
            prepared_run={
                "agent_id": agent_id,
                "session_id": "session",
                "user_id": "user",
                "run_id": "new-run",
                "queue_attempt": None,
                "status": "RUNNING",
                "input": {"input_content": "hello"},
            },
        )
        assert recreated.lease.incarnation != state.lease.incarnation

        class Provider:
            async def ascope(self):
                return attempt["scope"]

            async def afind_owned(self, *args, **kwargs):
                raise AssertionError("Inherited intent must not dispatch or look up a replacement")

            async def acreate(self, *args, **kwargs):
                raise AssertionError("Unresolved intent must block recreation")

        coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
        coordinator.provider = Provider()

        async def provision(record):
            assert record["create_attempt"] == attempt
            await coordinator._atracked_create(recreated.lease, record, {}, {})
            return record

        blocked = await fresh._aoperation(recreated.lease, provision)
        assert blocked.record["phase"] == "stopping"
        assert blocked.record["stop_status"] == "ERROR"
        assert blocked.record["stop_retryable"] is False
        assert await fresh._transaction(lambda connection: fresh._load_create_attempt(connection, "session")) == attempt
    finally:
        await dispose(other_db)


async def test_binding_write_failure_rolls_back_early_reference_and_preserves_intent(store):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    engine = store.db.db_engine.sync_engine if isinstance(store.db, AsyncPostgresDb) else store.db.db_engine

    def fail_binding(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE ") and store.bindings.name in statement:
            raise RuntimeError("binding write failed")

    async def bind(record):
        record["computer"] = asdict(computer(state))
        return record

    event.listen(engine, "before_cursor_execute", fail_binding)
    try:
        with pytest.raises(RuntimeError, match="binding write failed"):
            await store._aoperation(state.lease, bind)
    finally:
        event.remove(engine, "before_cursor_execute", fail_binding)
    assert await store._transaction(lambda connection: store._load_create_attempt(connection, "session")) == attempt
    assert (await store.aget(state.lease)).record.get("computer") is None


async def test_concurrent_tracking_claims_have_one_owner(store):
    await seed(store)
    other_db = new_db(type(store.db), store.db.session_table_name.removeprefix("sb_sessions_"))
    other = _SandboxStore(other_db, track_unconfirmed_create=True)
    try:
        outcomes = await asyncio.gather(claim(store), claim(other, owner="other"), return_exceptions=True)
        assert sum(isinstance(outcome, SandboxSessionBusy) for outcome in outcomes) == 1
        winner = next(outcome for outcome in outcomes if not isinstance(outcome, Exception))
        await commit_intent(store, winner)
        attempts = await other._transaction(lambda connection: connection.execute(select(other.creates)).all())
        assert len(attempts) == 1
    finally:
        await dispose(other_db)


async def test_intent_and_binding_use_one_checked_out_connection(store):
    await seed(store)
    state = await claim(store)
    engine = store.db.db_engine.sync_engine if isinstance(store.db, AsyncPostgresDb) else store.db.db_engine
    checkouts = []
    connections = set()

    def checkout(connection, record, proxy):
        checkouts.append(connection)

    def statement(connection, cursor, sql, parameters, context, executemany):
        if store.creates.name in sql or store.bindings.name in sql:
            connections.add(id(connection))

    event.listen(engine, "checkout", checkout)
    event.listen(engine, "before_cursor_execute", statement)
    try:
        await commit_intent(store, state)
    finally:
        event.remove(engine, "checkout", checkout)
        event.remove(engine, "before_cursor_execute", statement)
    assert len(checkouts) == 1
    assert len(connections) == 1


@pytest.mark.parametrize("isolation,match", [("AUTOCOMMIT", "autocommit"), ("REPEATABLE READ", "READ COMMITTED")])
async def test_actual_driver_settings_are_refused_without_changing_them(store, isolation, match):
    store.db.db_engine.update_execution_options(isolation_level=isolation)
    calls = []
    with pytest.raises(SandboxError, match=match):
        await store._transaction(lambda connection: calls.append("operation"))
    assert calls == []
    assert store.db.db_engine.get_execution_options()["isolation_level"] == isolation


async def bind_for_stop(store, state):
    handle = computer(state)

    async def bind(record):
        record.update(
            phase="stopping",
            stop_status="ERROR",
            stop_reason="restore failed",
            stop_retryable=False,
            computer=asdict(handle),
            computer_stopped=False,
        )
        return record

    await store._aoperation(state.lease, bind)
    return handle


async def load_attempt(store, session_id="session"):
    return await store._transaction(lambda connection: store._load_create_attempt(connection, session_id))


async def test_confirmed_stop_discharges_the_row_that_holds_the_stopped_reference(store):
    await seed(store)
    state = await claim(store)
    await commit_intent(store, state)
    handle = await bind_for_stop(store, state)
    assert (await load_attempt(store))["found"] == handle.provider_ref
    stopped = await store.aconfirm_stopped(state.lease, handle.provider_ref, scope=SCOPE)
    assert stopped.record["computer"] is None
    assert await load_attempt(store) is None


async def test_confirmed_stop_discharges_when_the_early_reference_write_did_not_happen(store):
    await seed(store)
    state = await claim(store)
    await commit_intent(store, state)
    engine = store.db.db_engine.sync_engine if isinstance(store.db, AsyncPostgresDb) else store.db.db_engine

    def fail_found(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE ") and store.creates.name in statement:
            raise OperationalError(statement, parameters, RuntimeError("early write unavailable"))

    event.listen(engine, "before_cursor_execute", fail_found)
    try:
        handle = await bind_for_stop(store, state)
    finally:
        event.remove(engine, "before_cursor_execute", fail_found)
    assert (await load_attempt(store))["found"] is None
    await store.aconfirm_stopped(state.lease, handle.provider_ref, scope=SCOPE)
    assert await load_attempt(store) is None


@pytest.mark.parametrize("current", ["other-organization", "other-region", "unverified"])
async def test_a_stop_confirmed_from_another_account_or_region_is_refused_and_keeps_the_row(store, current):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    handle = await bind_for_stop(store, state)
    scope = {
        "other-organization": {**attempt["scope"], "organization": "elsewhere"},
        "other-region": {**attempt["scope"], "target": "eu"},
        "unverified": None,
    }[current]
    # A provider that looks in the wrong account finds nothing, which is not evidence the allocation is gone.
    with pytest.raises(SandboxError, match="account or region"):
        await store.aconfirm_stopped(state.lease, handle.provider_ref, scope=scope)
    assert (await load_attempt(store))["found"] == handle.provider_ref
    stopped = await store.aconfirm_stopped(state.lease, handle.provider_ref, scope=attempt["scope"])
    assert stopped.record["computer"] is None
    assert await load_attempt(store) is None


async def test_confirmed_stop_of_a_different_reference_keeps_the_row(store):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    other = {**attempt, "found": "other-reference"}

    async def observe(record):
        record["create_attempt"] = other
        return record

    await store._aoperation(state.lease, observe)
    handle = await bind_for_stop(store, state)
    stopped = await store.aconfirm_stopped(state.lease, handle.provider_ref, scope=SCOPE)
    assert stopped.record["computer"] is None
    assert (await load_attempt(store))["found"] == "other-reference"
