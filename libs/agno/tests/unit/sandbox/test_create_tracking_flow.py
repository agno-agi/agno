"""Coordinator wiring with a transaction-boundary double; no database or provider calls."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.sandbox.base import SandboxCreateNotSent, SandboxError
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.postgres import SandboxLease


class DispatchReached(OSError):
    pass


SCOPE = {"namespace": "test", "endpoint": "https://example.invalid", "organization": "org", "target": "us"}


class TransactionStore:
    def __init__(self, *, fail_first_commit=False, cancel_after_commit=False):
        self.record = {
            "phase": "executing",
            "generation": 1,
            "execution_id": "execution",
            "computer": None,
            "create_attempt": None,
        }
        self.fail_first_commit = fail_first_commit
        self.cancel_after_commit = cancel_after_commit
        self.cancelled = False
        self.events = []
        self.commits = 0

    async def aclaim(self, **kwargs):
        self.lease = SandboxLease(
            kwargs["agent_id"], kwargs["session_id"], kwargs["user_id"], kwargs["run_id"], 1, kwargs["owner"]
        )
        self.run = kwargs["prepared_run"]
        return SimpleNamespace(lease=self.lease, record=deepcopy(self.record))

    async def _aoperation(self, lease, operation):
        pending = await operation(deepcopy(self.record))
        if self.fail_first_commit and self.commits == 0:
            raise OSError("intent commit failed")
        resolution = pending.pop("create_resolution", None)
        if resolution is not None:
            assert resolution["token"] == pending["create_attempt"]["token"]
            assert pending.get("computer") is None or resolution["kind"] == "bound"
            if resolution["kind"] == "unsent":
                assert resolution == {"kind": "unsent", "token": pending["create_attempt"]["token"]}
            elif resolution["kind"] == "bound":
                assert resolution["found"] == pending["computer"]["provider_ref"]
            else:
                assert resolution["kind"] == "tied_removal"
                assert resolution["found"] == pending["create_attempt"]["found"]
            pending["create_attempt"] = None
            self.events.append(("resolution", resolution["kind"]))
        self.record = deepcopy(pending)
        self.commits += 1
        token = (self.record.get("create_attempt") or {}).get("token")
        self.events.append(("commit", token))
        if self.cancel_after_commit:
            self.cancelled = True
        return SimpleNamespace(lease=lease, record=deepcopy(self.record))

    async def abegin_stop(self, lease, *, status, reason, retryable=False, unsaved=False):
        assert unsaved is False
        self.record.update(phase="stopping", stop_status=status, stop_reason=reason, stop_retryable=retryable)
        return SimpleNamespace(lease=lease, record=deepcopy(self.record))

    async def aconfirm_stopped(self, lease, provider_ref, *, scope=None):
        computer = self.record["computer"]
        assert computer["provider_ref"] == provider_ref
        attempt = self.record["create_attempt"]
        if attempt is not None and attempt["found"] in (None, provider_ref):
            # The real store refuses to discharge from any scope but the allocation's own.
            assert scope == attempt["scope"]
        self.record.update(computer=None, computer_stopped=True, stopped_ref=provider_ref)
        if attempt is not None and attempt["found"] in (None, provider_ref):
            self.record["create_attempt"] = None
            self.events.append(("resolution", "stop_confirmed"))
        return SimpleNamespace(lease=lease, record=deepcopy(self.record))

    async def afinish_stop(self, lease):
        return {
            **self.run,
            "status": self.record["stop_status"],
            "content": self.record["stop_reason"],
            "metadata": {"retryable": self.record["stop_retryable"]},
        }

    async def arelinquish(self, lease):
        self.events.append(("release", None))

    async def aretired_checkpoints(self, session_id):
        return []


class Provider:
    def __init__(
        self, store, *, tracked=True, owned_error=None, scope_fails_after=None, owned_handle=None, create_error=None
    ):
        self.store = store
        self.create_error = create_error
        self.track_unconfirmed_create = tracked
        self.calls = []
        self.owned_error = owned_error
        self.scope_fails_after = scope_fails_after
        self.owned_handle = owned_handle
        self.remaining = None
        self.scope_value = SCOPE
        self.destroy_error = None
        self.destroyed = []

    async def ascope(self):
        assert self.track_unconfirmed_create
        self.calls.append("scope")
        if self.scope_fails_after is not None and self.calls.count("scope") > self.scope_fails_after:
            raise OSError("identity service unavailable")
        return dict(self.scope_value)

    async def aget(self, provider_ref):
        self.calls.append("get")
        return self.remaining

    async def adestroy(self, handle):
        self.calls.append("destroy")
        if self.destroy_error is not None:
            raise self.destroy_error
        self.destroyed.append(handle.provider_ref)

    async def afind_owned(self, session_id, **kwargs):
        assert self.track_unconfirmed_create
        self.calls.append("owned")
        if self.owned_error is not None:
            raise self.owned_error
        return self.owned_handle

    async def afind(self, session_id, **kwargs):
        assert not self.track_unconfirmed_create
        assert kwargs["for_create"] is True
        self.calls.append("find")
        return None

    async def acreate(self, session_id, **kwargs):
        self.calls.append("create")
        if self.track_unconfirmed_create:
            token = kwargs["attempt_token"]
            assert self.store.record["create_attempt"]["token"] == token
            assert ("commit", token) in self.store.events
        else:
            assert "attempt_token" not in kwargs
        raise self.create_error or DispatchReached("provider response lost")


def system(
    monkeypatch,
    *,
    tracked=True,
    owned_error=None,
    scope_fails_after=None,
    owned_handle=None,
    found=None,
    create_error=None,
    **options,
):
    store = TransactionStore(**options)
    if found is not None:
        store.record["create_attempt"] = {
            "agent_id": "agent",
            "generation": 1,
            "epoch": 0,
            "token": "inherited",
            "scope": SCOPE,
            "found": found,
        }
    provider = Provider(
        store,
        tracked=tracked,
        owned_error=owned_error,
        scope_fails_after=scope_fails_after,
        owned_handle=owned_handle,
        create_error=create_error,
    )
    coordinator = SandboxCoordinator.__new__(SandboxCoordinator)
    coordinator.store = store
    coordinator.provider = provider
    coordinator.lease_seconds = 600
    coordinator.logins = {}

    async def cancelled(run_id):
        return store.cancelled

    monkeypatch.setattr("agno.run.cancel.ais_cancelled", cancelled)
    return coordinator, store, provider


async def run(coordinator):
    return [
        item
        async for item in coordinator.astream(
            "session", agent_id="agent", run_id="run", input="hello", sdk="fixture", user_id="user"
        )
    ]


@pytest.mark.asyncio
async def test_failed_intent_commit_never_enters_dispatch_pass(monkeypatch):
    coordinator, store, provider = system(monkeypatch, fail_first_commit=True)
    with pytest.raises(OSError, match="intent commit failed"):
        await run(coordinator)
    assert provider.calls == ["scope"]
    assert store.record["create_attempt"] is None
    assert store.commits == 0


@pytest.mark.asyncio
async def test_committed_intent_precedes_create_and_lost_response_blocks_next_invocation(monkeypatch):
    coordinator, store, provider = system(monkeypatch)
    with pytest.raises(DispatchReached):
        await run(coordinator)
    assert provider.calls == ["scope", "scope", "owned", "create"]
    token = store.record["create_attempt"]["token"]
    assert store.commits == 1

    events = await run(coordinator)
    result = events[-1]
    assert isinstance(result, RunOutput)
    assert result.status == RunStatus.error
    assert result.metadata["retryable"] is False
    assert provider.calls.count("create") == 1
    assert provider.calls.count("owned") == 1
    assert store.record["create_attempt"]["token"] == token


@pytest.mark.asyncio
async def test_legacy_provider_still_dispatches_without_tracking_pass(monkeypatch):
    coordinator, store, provider = system(monkeypatch, tracked=False)
    with pytest.raises(DispatchReached):
        await run(coordinator)
    assert provider.calls == ["find", "create"]
    assert store.record["create_attempt"] is None
    assert store.commits == 0


@pytest.mark.asyncio
async def test_user_cancel_between_intent_commit_and_dispatch_never_creates(monkeypatch):
    coordinator, store, provider = system(monkeypatch, cancel_after_commit=True)
    events = await run(coordinator)
    assert events[-1].status == RunStatus.cancelled
    assert provider.calls == ["scope"]
    assert store.commits == 2
    assert store.record["create_attempt"] is None
    assert ("resolution", "unsent") in store.events


@pytest.mark.asyncio
@pytest.mark.parametrize("tracked", [True, False])
async def test_queue_terminal_cannot_bypass_tracking_table_failure(monkeypatch, tracked):
    from agno.sandbox import _harness

    async def unavailable():
        raise SandboxError("tracking table unavailable")

    persisted = []

    async def persist(*args, **kwargs):
        persisted.append(kwargs)
        return "persisted"

    runner = SimpleNamespace(
        provider=SimpleNamespace(track_unconfirmed_create=tracked), store=SimpleNamespace(_ensure_tables=unavailable)
    )
    monkeypatch.setattr(_harness, "coordinator", lambda agent: runner)
    monkeypatch.setattr("agno.run.status_persist.apersist_run_status", persist)
    job = {"id": "run", "session_id": "session", "attempt": 1}
    if tracked:
        with pytest.raises(SandboxError, match="tracking table unavailable"):
            await _harness.apersist_queue_terminal(object(), job, "failed", "error", None)
        assert persisted == []
    else:
        assert await _harness.apersist_queue_terminal(object(), job, "failed", "error", None) == "persisted"
        assert len(persisted) == 1


@pytest.mark.asyncio
async def test_failed_lookup_before_dispatch_clears_own_unsent_intent_and_propagates(monkeypatch):
    coordinator, store, provider = system(monkeypatch, owned_error=ConnectionError("lookup unavailable"))
    with pytest.raises(ConnectionError, match="lookup unavailable"):
        await run(coordinator)
    assert "create" not in provider.calls
    assert store.record["create_attempt"] is None
    assert ("resolution", "unsent") in store.events
    # The resolution is committed before the error leaves the pass.
    assert store.events.index(("resolution", "unsent")) < store.events.index(("release", None))


@pytest.mark.asyncio
async def test_identity_loss_before_dispatch_stops_without_retry_and_clears_own_unsent_intent(monkeypatch):
    coordinator, store, provider = system(monkeypatch, scope_fails_after=1)
    events = await run(coordinator)
    result = events[-1]
    assert result.status == RunStatus.error
    assert result.metadata["retryable"] is False
    assert "create" not in provider.calls and "owned" not in provider.calls
    assert store.record["create_attempt"] is None
    assert ("resolution", "unsent") in store.events


@pytest.mark.asyncio
async def test_inherited_intent_is_never_cleared_by_a_later_invocation(monkeypatch):
    coordinator, store, provider = system(monkeypatch)
    with pytest.raises(DispatchReached):
        await run(coordinator)
    token = store.record["create_attempt"]["token"]
    provider.scope_fails_after = 2
    events = await run(coordinator)
    assert events[-1].status == RunStatus.error
    assert store.record["create_attempt"]["token"] == token
    assert provider.calls.count("create") == 1


@pytest.mark.asyncio
async def test_resource_observed_before_dispatch_keeps_its_reference_and_is_not_cleared_as_unsent(monkeypatch):
    from agno.sandbox.base import SandboxHandle

    handle = SandboxHandle("remote-1", "name", "agent", "session", 1, "running", "digest")
    coordinator, store, provider = system(monkeypatch, owned_handle=handle)
    events = await run(coordinator)
    assert events[-1].status == RunStatus.error
    assert "create" not in provider.calls
    assert store.record["create_attempt"]["found"] == "remote-1"
    assert ("resolution", "unsent") not in store.events


def known_handle(ref="remote-1"):
    from agno.sandbox.base import SandboxHandle

    return SandboxHandle(ref, "name", "agent", "session", 1, "running", "digest")


@pytest.mark.asyncio
async def test_known_resource_removed_and_confirmed_discharges_row_before_a_fresh_attempt(monkeypatch):
    coordinator, store, provider = system(monkeypatch, found="remote-1", owned_handle=known_handle())

    async def lookup(session_id, **kwargs):
        provider.calls.append("owned")
        return None if provider.destroyed else known_handle()

    provider.afind_owned = lookup
    with pytest.raises(DispatchReached):
        await run(coordinator)
    assert provider.destroyed == ["remote-1"]
    assert ("resolution", "tied_removal") in store.events
    # The discharged row is replaced by a new intent that this invocation dispatches under its own token.
    assert provider.calls.index("destroy") < provider.calls.index("create")
    assert store.record["create_attempt"]["token"] != "inherited"


@pytest.mark.asyncio
async def test_known_resource_still_present_after_destroy_keeps_row_and_blocks(monkeypatch):
    coordinator, store, provider = system(monkeypatch, found="remote-1", owned_handle=known_handle())
    provider.remaining = known_handle()
    events = await run(coordinator)
    assert events[-1].status == RunStatus.error
    assert store.record["create_attempt"]["token"] == "inherited"
    assert "create" not in provider.calls


@pytest.mark.asyncio
async def test_known_resource_with_unverifiable_scope_is_neither_destroyed_nor_discharged(monkeypatch):
    coordinator, store, provider = system(monkeypatch, found="remote-1", owned_handle=known_handle())
    provider.scope_value = {**SCOPE, "organization": "other-org"}
    events = await run(coordinator)
    assert events[-1].status == RunStatus.error
    assert provider.destroyed == []
    assert store.record["create_attempt"]["token"] == "inherited"
    assert "create" not in provider.calls


@pytest.mark.asyncio
async def test_empty_ownership_lookup_with_visible_known_id_is_not_absence(monkeypatch):
    coordinator, store, provider = system(monkeypatch, found="remote-1")
    provider.remaining = known_handle()
    events = await run(coordinator)
    assert events[-1].status == RunStatus.error
    assert provider.destroyed == []
    assert store.record["create_attempt"]["token"] == "inherited"
    assert "create" not in provider.calls


@pytest.mark.asyncio
async def test_known_id_absent_under_verified_scope_is_confirmed_removal(monkeypatch):
    coordinator, store, provider = system(monkeypatch, found="remote-1")
    with pytest.raises(DispatchReached):
        await run(coordinator)
    assert ("resolution", "tied_removal") in store.events
    assert provider.destroyed == []


@pytest.mark.asyncio
async def test_created_handle_with_foreign_identity_is_recorded_and_never_bound(monkeypatch):
    from agno.sandbox.base import SandboxHandle

    coordinator, store, provider = system(monkeypatch)

    async def create(session_id, **kwargs):
        provider.calls.append("create")
        return SandboxHandle("remote-9", "name", "agent", "other-session", 1, "running", "digest")

    provider.acreate = create
    events = await run(coordinator)
    assert events[-1].status == RunStatus.error
    assert store.record.get("computer") is None
    assert store.record["create_attempt"]["found"] == "remote-9"
    assert provider.destroyed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("cleanup_fails", [False, True])
async def test_restore_failure_keeps_a_durable_reference_until_cleanup_succeeds(monkeypatch, cleanup_fails):
    coordinator, store, provider = system(monkeypatch)
    store.record["checkpoint"] = {"sha256": "a" * 64, "size": 1}
    if cleanup_fails:
        provider.destroy_error = OSError("cleanup unavailable")

    async def create(session_id, **kwargs):
        provider.calls.append("create")
        return known_handle("remote-3")

    async def restore(handle, ref):
        # Current main commits the binding before restoring outside the transaction.
        assert store.record["computer"]["provider_ref"] == handle.provider_ref
        assert store.record["restoring"] == store.record["checkpoint"]
        assert ("resolution", "bound") in store.events
        raise RuntimeError("restore failed")

    provider.acreate = create
    coordinator.transfer = SimpleNamespace(arestore=restore)
    with pytest.raises(RuntimeError, match="restore failed"):
        await run(coordinator)
    assert store.record["create_attempt"] is None
    if cleanup_fails:
        assert provider.destroyed == []
        assert store.record["computer"]["provider_ref"] == "remote-3"
        assert store.record["restoring"] == store.record["checkpoint"]
    else:
        assert provider.destroyed == ["remote-3"]
        assert store.record["computer"] is None
        assert store.record["restoring"] is None
        assert store.record["generation"] == 2


@pytest.mark.asyncio
async def test_a_create_rejected_before_any_request_clears_own_intent_as_unsent(monkeypatch):
    coordinator, store, provider = system(monkeypatch, create_error=SandboxCreateNotSent("rejected before sending"))
    with pytest.raises(SandboxCreateNotSent):
        await run(coordinator)
    assert provider.calls.count("create") == 1
    assert store.record["create_attempt"] is None
    assert ("resolution", "unsent") in store.events


@pytest.mark.asyncio
async def test_a_create_whose_outcome_is_unknown_keeps_the_intent(monkeypatch):
    coordinator, store, provider = system(monkeypatch, create_error=SandboxError("outcome is unknown"))
    with pytest.raises(SandboxError, match="outcome is unknown"):
        await run(coordinator)
    assert store.record["create_attempt"] is not None
    assert ("resolution", "unsent") not in store.events
