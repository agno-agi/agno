"""A holder whose lease lapsed or was taken over cannot touch the create attempt, on real PostgreSQL; no provider calls."""

import asyncio
import os

import pytest
from test_create_tracking import commit_intent, load_attempt
from test_postgres import claim, seed

from agno.sandbox.base import SandboxError
from agno.sandbox.postgres import SandboxLeaseLost, SandboxSessionBusy

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), reason="Set AGNO_TEST_SANDBOX_DB_URL"),
]


async def lapse(store, state, successor=True):
    """Expire the holder's lease, then optionally let another owner of the same run take the session."""
    await store.arelinquish(state.lease)
    if not successor:
        return None
    taken = await claim(store, owner="successor")
    assert taken.lease.epoch == state.lease.epoch + 1
    return taken


@pytest.mark.parametrize("successor", [False, True])
async def test_a_lapsed_holder_cannot_write_an_intent(store, successor):
    await seed(store)
    state = await claim(store)
    await lapse(store, state, successor)
    with pytest.raises(SandboxLeaseLost):
        await commit_intent(store, state)
    assert await load_attempt(store) is None


@pytest.mark.parametrize("change", ["unsent", "found"])
async def test_a_fenced_holder_cannot_resolve_or_record_the_current_attempt(store, change):
    await seed(store)
    state = await claim(store)
    taken = await lapse(store, state)
    attempt = await commit_intent(store, taken)

    async def stale(record):
        if change == "unsent":
            record["create_resolution"] = {"kind": "unsent", "token": attempt["token"]}
        else:
            record["create_attempt"] = {**attempt, "found": "ref"}
        return record

    with pytest.raises(SandboxLeaseLost):
        await store._aoperation(state.lease, stale)
    assert await load_attempt(store) == attempt


async def test_an_attempt_of_an_earlier_epoch_is_not_discharged_as_unsent_by_a_later_one(store):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    taken = await lapse(store, state)

    async def discharge(record):
        record["create_resolution"] = {"kind": "unsent", "token": attempt["token"]}
        return record

    with pytest.raises(SandboxError, match="required transition"):
        await store._aoperation(taken.lease, discharge)
    assert await load_attempt(store) == attempt


async def test_a_later_epoch_cannot_replace_the_earlier_attempt(store):
    await seed(store)
    state = await claim(store)
    attempt = await commit_intent(store, state)
    taken = await lapse(store, state)
    with pytest.raises(SandboxError, match="cannot be replaced"):
        await commit_intent(store, taken)
    assert await load_attempt(store) == attempt


async def test_two_claimants_for_a_lapsed_lease_leave_one_current_epoch(store):
    await seed(store)
    state = await claim(store)
    await store.arelinquish(state.lease)
    outcomes = await asyncio.gather(claim(store, owner="first"), claim(store, owner="second"), return_exceptions=True)
    winners = [item for item in outcomes if not isinstance(item, BaseException)]
    losers = [item for item in outcomes if isinstance(item, BaseException)]
    assert len(winners) == 1 and len(losers) == 1 and isinstance(losers[0], SandboxSessionBusy)
    assert winners[0].lease.epoch == state.lease.epoch + 1
    with pytest.raises(SandboxLeaseLost):
        await commit_intent(store, state)
    attempt = await commit_intent(store, winners[0])
    assert await load_attempt(store) == attempt
