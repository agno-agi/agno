"""Offline dispatch rules; database durability is tested separately."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from agno.sandbox.base import SandboxCreateNotSent, SandboxError, SandboxHandle
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.postgres import SandboxLease


class Provider:
    def __init__(self):
        self.calls = []
        self.current_scope = dict(namespace="provider", endpoint="digest", organization="test-org", target="us")
        self.existing = None
        self.error = None
        self.scope_error = None

    async def ascope(self):
        if self.scope_error:
            raise self.scope_error
        return dict(self.current_scope)

    async def afind_owned(self, session_id, **kwargs):
        self.calls.append(("find", session_id, kwargs))
        return self.existing

    async def acreate(self, session_id, **kwargs):
        self.calls.append(("create", session_id, kwargs))
        if self.error:
            raise self.error
        return SandboxHandle("ref", "name", kwargs["agent_id"], session_id, kwargs["generation"], "running", "digest")


@pytest.fixture
def case():
    runner = object.__new__(SandboxCoordinator)
    runner.provider = Provider()
    runner.store = SimpleNamespace(namespace="agno.sessions")
    lease = SandboxLease("agent", "session", None, "run", 1, "owner")
    record = {"generation": 7, "phase": "executing", "computer": None, "create_attempt": None}
    allocation = dict(agent_id="agent", generation=7, env={"MODEL_KEY": "fake-test-value"})
    return runner, lease, record, allocation, {}


@pytest.mark.asyncio
async def test_intent_precedes_dispatch_and_does_not_retain_environment(case):
    runner, lease, record, allocation, dispatch = case
    assert await runner._atracked_create(lease, record, allocation, dispatch) is None
    attempt = record["create_attempt"]
    assert attempt["token"] == dispatch["token"]
    assert attempt["agent_id"] == lease.agent_id
    assert attempt["generation"] == record["generation"]
    assert attempt["found"] is None
    assert "fake-test-value" not in repr(attempt)
    assert runner.provider.calls == []


@pytest.mark.asyncio
async def test_committed_intent_dispatches_once_with_the_saved_token(case):
    runner, lease, record, allocation, dispatch = case
    await runner._atracked_create(lease, record, allocation, dispatch)
    record = deepcopy(record)  # The second operation sees committed data, not an in-memory alias.
    handle = await runner._atracked_create(lease, record, allocation, dispatch)
    assert handle.provider_ref == "ref"
    assert runner.provider.calls[-1][2]["attempt_token"] == record["create_attempt"]["token"]
    assert await runner._atracked_create(lease, record, allocation, dispatch) is None
    assert [call[0] for call in runner.provider.calls].count("create") == 1
    assert record["phase"] == "stopping"
    assert record["stop_status"] == "ERROR"


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", ["restart", "generation", "agent", "epoch", "scope"])
async def test_inherited_or_changed_intent_blocks_without_creating(case, changed):
    runner, lease, record, allocation, dispatch = case
    await runner._atracked_create(lease, record, allocation, dispatch)
    if changed == "restart":
        dispatch = {}
    elif changed == "generation":
        record["generation"] += 1
        allocation["generation"] += 1
    elif changed == "agent":
        allocation["agent_id"] = "other-agent"
    elif changed == "epoch":
        record["create_attempt"]["epoch"] += 1
    else:
        runner.provider.current_scope["organization"] = "other-org"
    assert await runner._atracked_create(lease, record, allocation, dispatch) is None
    assert runner.provider.calls == []
    assert record["phase"] == "stopping"
    assert record["create_attempt"] is not None


@pytest.mark.asyncio
async def test_lost_create_response_is_never_redispatched(case):
    runner, lease, record, allocation, dispatch = case
    await runner._atracked_create(lease, record, allocation, dispatch)
    runner.provider.error = TimeoutError("synthetic lost reply")
    with pytest.raises(TimeoutError):
        await runner._atracked_create(lease, record, allocation, dispatch)
    runner.provider.error = None
    assert await runner._atracked_create(lease, record, allocation, dispatch) is None
    assert [call[0] for call in runner.provider.calls].count("create") == 1
    assert record["create_attempt"]["found"] is None


@pytest.mark.asyncio
async def test_existing_owned_resource_is_preserved_without_duplicate_or_destroy(case):
    runner, lease, record, allocation, dispatch = case
    await runner._atracked_create(lease, record, allocation, dispatch)
    runner.provider.existing = SandboxHandle("ref", "name", "agent", "session", 7, "running", "digest")
    assert await runner._atracked_create(lease, record, allocation, dispatch) is None
    assert record["create_attempt"]["found"] == "ref"
    assert [call[0] for call in runner.provider.calls] == ["find"]
    assert record["phase"] == "stopping"


@pytest.mark.asyncio
@pytest.mark.parametrize("scope_failure", ["missing", "unavailable"])
async def test_invalid_scope_stops_without_retry_or_intent(case, scope_failure):
    runner, lease, record, allocation, dispatch = case
    if scope_failure == "missing":
        runner.provider.current_scope.pop("organization")
    else:
        runner.provider.scope_error = SandboxError("private provider response")
    assert await runner._atracked_create(lease, record, allocation, dispatch) is None
    assert record["create_attempt"] is None
    assert runner.provider.calls == []
    assert record["phase"] == "stopping"
    assert record["stop_status"] == "ERROR"
    assert record["stop_retryable"] is False
    assert "private provider response" not in record["stop_reason"]


class FindlessProvider(Provider):
    """A provider like Daytona's: it parks computers idle and cannot look one up by session."""

    def __init__(self):
        super().__init__()
        self.destroyed = []

    async def afind(self, session_id, **kwargs):
        raise NotImplementedError

    async def adestroy(self, handle):
        self.destroyed.append(handle.provider_ref)


@pytest.mark.asyncio
async def test_a_kept_computer_of_a_provider_that_cannot_find_is_retired_not_raised(case):
    runner, _, _, allocation, _ = case
    runner.provider = FindlessProvider()
    kept = SandboxHandle("ref", "name", "agent", "session", 7, "running", "digest")
    record = {"computer": kept.__dict__, "warm_until": 2**62}
    assert await runner._aresume_warm(record, allocation, 60) is None
    assert runner.provider.destroyed == ["ref"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [SandboxCreateNotSent("synthetic"), ValueError("synthetic")])
async def test_a_create_that_failed_before_any_request_counts_as_not_dispatched(case, failure):
    runner, lease, record, allocation, dispatch = case
    await runner._atracked_create(lease, record, allocation, dispatch)
    runner.provider.error = failure
    with pytest.raises(type(failure)):
        await runner._atracked_create(lease, record, allocation, dispatch)
    assert not dispatch.get("dispatched")


@pytest.mark.asyncio
async def test_a_create_that_may_have_been_sent_still_counts_as_dispatched(case):
    runner, lease, record, allocation, dispatch = case
    await runner._atracked_create(lease, record, allocation, dispatch)
    runner.provider.error = SandboxError("synthetic outcome unknown")
    with pytest.raises(SandboxError):
        await runner._atracked_create(lease, record, allocation, dispatch)
    assert dispatch["dispatched"] is True
