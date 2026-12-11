"""Operator reconcile against the Daytona provider over a fake service and real PostgreSQL; no SDK or network."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "unit" / "sandbox"))

from daytona_fakes import DaytonaTimeoutError, FakeDaytona, FakeService  # noqa: E402
from test_create_recovery import delete_conversation  # noqa: E402
from test_create_tracking import load_attempt  # noqa: E402
from test_postgres import claim, seed  # noqa: E402

from agno.sandbox.base import SandboxError  # noqa: E402
from agno.sandbox.coordinator import SandboxCoordinator  # noqa: E402

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]


@pytest.fixture
async def lost_create(store):
    """A create whose reply was lost: the row is committed, the service holds the sandbox, the conversation is gone."""
    service = FakeService()
    daytona = FakeDaytona(service=service, target="us")
    await seed(store)
    state = await claim(store)
    attempt = {
        "agent_id": state.lease.agent_id,
        "generation": state.record["generation"],
        "epoch": state.lease.epoch,
        "token": "attempt-token",
        "scope": await daytona.ascope(),
        "found": None,
    }

    async def persist(record):
        record["create_attempt"] = attempt
        return record

    await store._aoperation(state.lease, persist)
    service.fail("create", DaytonaTimeoutError("lost reply"))
    with pytest.raises(SandboxError, match="outcome is unknown"):
        await daytona.acreate(
            "session", agent_id=attempt["agent_id"], generation=attempt["generation"], attempt_token=attempt["token"]
        )
    await delete_conversation(store)
    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store, coordinator.provider = store, daytona
    return coordinator, service, attempt


async def test_reconcile_removes_the_lost_sandbox_and_discharges_the_row(store, lost_create):
    coordinator, service, attempt = lost_create
    assert len(service.sandboxes) == 1
    result = await coordinator.areconcile_create("session")
    assert result["outcome"] == "resolved"
    assert not service.sandboxes
    assert await load_attempt(store) is None


async def test_reconcile_with_another_organizations_credentials_touches_nothing(store, lost_create):
    coordinator, service, attempt = lost_create
    service.organization_id = "org-2"
    result = await coordinator.areconcile_create("session")
    assert (result["outcome"], result["reason"]) == ("unresolved", "scope_mismatch")
    assert len(service.sandboxes) == 1 and service.count("delete") == 0
    assert await load_attempt(store) == attempt


async def test_a_sandbox_the_service_does_not_show_yet_leaves_the_row(store, lost_create):
    coordinator, service, attempt = lost_create
    service.invisible_lookups = 1
    result = await coordinator.areconcile_create("session")
    assert result["outcome"] == "unresolved"
    assert service.count("delete") == 0
    assert await load_attempt(store) == attempt
