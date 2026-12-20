"""Operator listing and reconciliation of unresolved creates on real PostgreSQL; no provider or model calls."""

import asyncio
import os
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import select, text
from test_create_tracking import commit_intent, load_attempt
from test_postgres import claim, seed

from agno.db.postgres import AsyncPostgresDb
from agno.sandbox.base import SandboxError, SandboxHandle
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.postgres import _SandboxStore

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]

SCOPE = {"namespace": "test", "endpoint": "digest", "organization": "org", "target": "us"}


class RecoveryProvider:
    track_unconfirmed_create = True

    def __init__(self):
        self.scope = dict(SCOPE)
        self.resource = None
        self.calls = []
        self.lookup_error = None
        self.destroy_leaves_resource = False

    async def ascope(self):
        return dict(self.scope)

    async def afind_owned(self, session_id, **kwargs):
        self.calls.append(("owned", kwargs["attempt_token"]))
        if self.lookup_error is not None:
            raise self.lookup_error
        return self.resource

    async def aget(self, provider_ref):
        return self.resource if self.resource is not None and self.resource.provider_ref == provider_ref else None

    async def adestroy(self, handle):
        self.calls.append(("destroy", handle.provider_ref))
        if not self.destroy_leaves_resource:
            self.resource = None


def handle(attempt, ref="remote-1", **changes):
    values = dict(
        provider_ref=ref,
        name="name",
        agent_id=attempt["agent_id"],
        session_id="session",
        generation=attempt["generation"],
        state="running",
        config_digest="digest",
    )
    return SandboxHandle(**{**values, **changes})


async def delete_conversation(store):
    if isinstance(store.db, AsyncPostgresDb):
        assert await store.db.delete_session("session")
    else:
        assert await asyncio.to_thread(store.db.delete_session, "session")


@pytest.fixture
async def recovery(store):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    await delete_conversation(store)
    provider = RecoveryProvider()
    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store, coordinator.provider = store, provider
    return coordinator, provider, attempt


async def test_listing_shows_retained_identifiers_only(store, recovery):
    coordinator, provider, attempt = recovery
    (entry,) = await coordinator.alist_unresolved_creates()
    assert entry == {
        "session_id": "session",
        "agent_id": attempt["agent_id"],
        "generation": attempt["generation"],
        "token": attempt["token"],
        "scope": attempt["scope"],
        "found": None,
    }


async def test_empty_lookup_is_not_evidence_and_leaves_the_row(store, recovery):
    coordinator, provider, attempt = recovery
    result = await coordinator.areconcile_create("session")
    assert result["outcome"] == "unresolved"
    assert await load_attempt(store) == attempt
    assert [call[0] for call in provider.calls] == ["owned"]


async def test_scope_mismatch_stops_before_any_provider_lookup(store, recovery):
    coordinator, provider, attempt = recovery
    provider.scope["organization"] = "other-org"
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "scope_mismatch")
    assert provider.calls == []
    assert await load_attempt(store) == attempt


async def test_unavailable_scope_stops_before_any_provider_lookup(store, recovery):
    coordinator, provider, attempt = recovery

    async def unavailable():
        raise OSError("identity unavailable")

    provider.ascope = unavailable
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "scope_unavailable")
    assert provider.calls == []
    assert await load_attempt(store) == attempt


async def test_late_resource_after_an_empty_lookup_is_recorded_removed_and_discharged(store, recovery):
    coordinator, provider, attempt = recovery
    assert (await coordinator.areconcile_create("session"))["outcome"] == "unresolved"
    provider.resource = handle(attempt)
    result = await coordinator.areconcile_create("session")
    assert result["outcome"] == "resolved"
    assert ("destroy", "remote-1") in provider.calls
    assert await load_attempt(store) is None


async def test_removal_not_confirmed_keeps_the_observed_reference(store, recovery):
    coordinator, provider, attempt = recovery
    provider.resource = handle(attempt)
    provider.destroy_leaves_resource = True
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("observed", "removal_not_confirmed")
    assert (await load_attempt(store))["found"] == "remote-1"


@pytest.mark.parametrize("changes", [{"session_id": "other"}, {"agent_id": "other-agent"}, {"generation": 1}])
async def test_foreign_match_is_neither_destroyed_nor_recorded(store, recovery, changes):
    coordinator, provider, attempt = recovery
    provider.resource = handle(attempt, **changes)
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "identity_mismatch")
    assert [call[0] for call in provider.calls] == ["owned"]
    assert await load_attempt(store) == attempt


async def test_ambiguous_or_failed_lookup_leaves_the_row(store, recovery):
    coordinator, provider, attempt = recovery
    provider.lookup_error = SandboxError("two matches")
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "lookup_failed")
    assert await load_attempt(store) == attempt


async def test_known_reference_gone_under_verified_scope_discharges(store, recovery):
    coordinator, provider, attempt = recovery
    provider.resource = handle(attempt)
    provider.destroy_leaves_resource = True
    await coordinator.areconcile_create("session")
    provider.destroy_leaves_resource = False
    provider.resource = None
    result = await coordinator.areconcile_create("session")
    assert result["outcome"] == "resolved"
    assert await load_attempt(store) is None


async def test_known_reference_still_visible_with_empty_ownership_lookup_is_not_absence(store, recovery):
    coordinator, provider, attempt = recovery
    provider.resource = handle(attempt)
    provider.destroy_leaves_resource = True
    await coordinator.areconcile_create("session")

    async def empty(session_id, **kwargs):
        return None

    provider.afind_owned = empty
    result = await coordinator.areconcile_create("session")
    assert result["outcome"] == "unresolved"
    assert (await load_attempt(store))["found"] == "remote-1"


async def test_reference_conflict_is_unresolved(store, recovery):
    coordinator, provider, attempt = recovery
    provider.resource = handle(attempt)
    provider.destroy_leaves_resource = True
    await coordinator.areconcile_create("session")
    provider.resource = handle(attempt, ref="remote-2")
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "reference_conflict")
    assert (await load_attempt(store))["found"] == "remote-1"


async def test_live_binding_of_the_same_generation_is_left_to_its_run(store):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    provider = RecoveryProvider()
    provider.resource = handle(attempt)
    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store, coordinator.provider = store, provider
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "session_active")
    assert provider.calls == []
    assert await load_attempt(store) == attempt


@pytest.mark.parametrize("record", ["{}", "null", '{"generation": "not-a-number"}'])
async def test_a_binding_whose_generation_cannot_be_read_is_treated_as_live(store, record):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    schema, table = store.db.db_schema, store.db.sandbox_table_name
    await store._transaction(
        lambda c: c.execute(
            text(f'UPDATE "{schema}"."{table}" SET record = CAST(:record AS jsonb) WHERE session_id = :session'),
            {"record": record, "session": "session"},
        )
    )
    provider = RecoveryProvider()
    provider.resource = handle(attempt)
    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store, coordinator.provider = store, provider
    assert (await store.aget_create("session"))["active"] is True
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "session_active")
    assert provider.calls == []
    assert await load_attempt(store) == attempt


async def test_unknown_session_has_nothing_to_reconcile(store):
    await seed(store)
    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store, coordinator.provider = store, RecoveryProvider()
    assert (await coordinator.areconcile_create("missing"))["outcome"] == "none"


async def test_concurrent_reconcile_converges_without_double_discharge_errors(store, recovery):
    coordinator, provider, attempt = recovery
    release, entered = asyncio.Event(), asyncio.Event()
    provider.resource = handle(attempt)
    original = provider.adestroy

    async def destroy(found):
        first = not entered.is_set()
        entered.set()
        if first:
            await release.wait()
        await original(found)

    provider.adestroy = destroy
    first = asyncio.create_task(coordinator.areconcile_create("session"))
    await entered.wait()
    # The first caller holds no database lock while it talks to the provider.
    second = await coordinator.areconcile_create("session")
    release.set()
    assert {(await first)["outcome"], second["outcome"]} == {"resolved"}
    assert await load_attempt(store) is None


@asynccontextmanager
async def holding_row_lock(store):
    def lock(connection):
        connection.execute(select(store.creates).with_for_update())

    engine = store.db.db_engine
    if isinstance(store.db, AsyncPostgresDb):
        async with engine.connect() as connection:
            await connection.run_sync(lock)
            yield
        return
    connection = await asyncio.to_thread(engine.connect)
    try:
        await asyncio.to_thread(lock, connection)
        yield
    finally:
        await asyncio.to_thread(connection.close)


async def test_busy_row_is_reported_not_waited_for(store, recovery):
    coordinator, provider, attempt = recovery
    provider.resource = handle(attempt)
    async with holding_row_lock(store):
        result = await asyncio.wait_for(coordinator.areconcile_create("session"), timeout=10)
    assert (result["outcome"], result["reason"]) == ("unresolved", "busy")
    assert await load_attempt(store) == attempt
    assert provider.resource is not None


async def test_no_surface_clears_a_row_without_evidence():
    names = {name for name in dir(SandboxCoordinator) + dir(_SandboxStore) if not name.startswith("__")}
    allowed = {"aexpired_warm"}
    assert not {
        name for name in names - allowed if any(word in name for word in ("force", "expire", "override", "waive"))
    }


async def test_sync_operator_surface_matches_async_for_the_sync_adapter(store, recovery):
    coordinator, provider, attempt = recovery
    if isinstance(store.db, AsyncPostgresDb):
        with pytest.raises(TypeError, match="async sandbox store methods"):
            await asyncio.to_thread(coordinator.list_unresolved_creates)
        return
    (entry,) = await asyncio.to_thread(coordinator.list_unresolved_creates)
    assert entry["token"] == attempt["token"]
    provider.resource = handle(attempt)
    assert (await asyncio.to_thread(coordinator.reconcile_create, "session"))["outcome"] == "resolved"
    assert await load_attempt(store) is None
