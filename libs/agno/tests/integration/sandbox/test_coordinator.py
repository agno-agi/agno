"""Full Docker + Postgres recovery boundary, using a credential-free runtime."""

import asyncio
import json
import os
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError

from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.exceptions import RunCancelledException
from agno.run.agent import RunCompletedEvent, RunInput, RunOutput
from agno.run.base import RunStatus
from agno.sandbox import SandboxError
from agno.sandbox import coordinator as coordinator_module
from agno.sandbox.checkpoint import CheckpointObjectNotFound, CheckpointRef
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.docker import DockerCheckpointTransfer, DockerSandbox
from agno.sandbox.postgres import SandboxSessionBusy

URL, IMAGE = os.environ.get("AGNO_TEST_SANDBOX_DB_URL"), os.environ.get("AGNO_TEST_RUNTIME_IMAGE")
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not URL or not IMAGE, reason="Enable real Postgres and runtime image"),
]


@dataclass(frozen=True)
class Target:
    agent_id: str
    session_id: str
    env: Dict[str, str] = field(default_factory=dict)


@pytest_asyncio.fixture(params=[PostgresDb, AsyncPostgresDb])
async def system(request, tmp_path, checkpoint_store):
    suffix = uuid4().hex[:12]
    db = request.param(
        db_url=URL,
        session_table="co_sessions_" + suffix,
        runs_table="co_runs_" + suffix,
        sandbox_table="co_bindings_" + suffix,
    )
    provider = DockerSandbox(IMAGE, namespace="coordinator-" + suffix, memory_mb=512, workspace_mb=32)
    transfer = DockerCheckpointTransfer(provider, checkpoint_store)
    # Cold replacement every turn, which most of these tests rely on; warm reuse has its own tests.
    coordinator = SandboxCoordinator(db, provider, transfer, poll_wait=1, warm_computer_seconds=0)
    spec = Target("agent", "session", env={"AGNO_SANDBOX_TEST_RUNTIME": "1"})
    handles = []
    original = provider.acreate

    async def create(session_id, **kwargs):
        handle = await original(session_id, **kwargs)
        handles.append(handle)
        return handle

    provider.acreate = create
    coordinator._test_handles = handles  # type: ignore[attr-defined]
    yield coordinator, spec, tmp_path
    for handle in handles:
        await provider.adestroy(handle)
    store = coordinator.store
    await store._transaction(lambda c: [t.drop(c) for t in (store.bindings, store.runs, store.sessions)])
    if isinstance(db, AsyncPostgresDb):
        await db.db_engine.dispose()
    else:
        db.db_engine.dispose()


def handles_of(coordinator):
    """Every computer the provider created for this coordinator, in order."""
    return coordinator._test_handles


async def run(coordinator, spec, run_id="first", **kwargs):
    return await coordinator.arun(
        spec.session_id,
        agent_id=spec.agent_id,
        env=spec.env,
        run_id=run_id,
        input=run_id,
        sdk="fixture",
        user_id="user",
        **kwargs,
    )


async def binding(coordinator):
    return await coordinator.store._transaction(
        lambda c: dict(c.execute(select(coordinator.store.bindings)).mappings().one())
    )


async def recovered_effects(coordinator, tmp_path):
    record = (await binding(coordinator))["record"]
    target = tmp_path / uuid4().hex
    state = await coordinator.transfer.store.arestore(CheckpointRef(**record["checkpoint"]), target)
    assert state["binding"] == record["checkpoint_identity"]
    return (target / "workspace/fixture-effects.txt").read_text().splitlines()


async def test_two_turns_replace_compute_and_restore_files_with_conversation(system):
    coordinator, spec, root = system
    first = await run(coordinator, spec)
    assert first.status == RunStatus.completed
    previous = (await binding(coordinator))["record"]
    assert previous["computer"] is None and previous["phase"] == "idle"
    second = await run(coordinator, spec, "second")
    assert second.status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first", "second"]
    assert (await binding(coordinator))["record"]["generation"] > previous["generation"]
    again = await run(coordinator, spec, "second")
    assert again.to_dict() == second.to_dict()


async def test_checkpoint_failure_retries_finalization_without_repeating_tools(system, monkeypatch):
    coordinator, spec, root = system
    capture = coordinator.transfer.acapture

    async def unavailable(*args, **kwargs):
        raise OSError("checkpoint store unavailable")

    monkeypatch.setattr(coordinator.transfer, "acapture", unavailable)
    with pytest.raises(OSError, match="unavailable"):
        await run(coordinator, spec)
    record = (await binding(coordinator))["record"]
    assert record["phase"] == "finalizing" and record["result"]["run"]["status"] == "COMPLETED"
    monkeypatch.setattr(coordinator.transfer, "acapture", capture)
    fresh = SandboxCoordinator(
        coordinator.store.db, coordinator.provider, coordinator.transfer, poll_wait=1, warm_computer_seconds=0
    )
    assert (await run(fresh, spec)).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_lost_start_ack_reconnects_to_same_execution(system, monkeypatch):
    coordinator, spec, root = system
    start = coordinator.client.astart

    async def lost_ack(*args, **kwargs):
        await start(*args, **kwargs)
        raise SandboxError("lost start acknowledgement")

    monkeypatch.setattr(coordinator.client, "astart", lost_ack)
    with pytest.raises(SandboxError, match="lost start"):
        await run(coordinator, spec)
    monkeypatch.setattr(coordinator.client, "astart", start)
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_lost_commit_ack_returns_stored_output_without_compute(system, monkeypatch):
    coordinator, spec, root = system
    commit = coordinator.store.acommit

    async def lost_ack(*args, **kwargs):
        await commit(*args, **kwargs)
        raise OSError("lost commit acknowledgement")

    monkeypatch.setattr(coordinator.store, "acommit", lost_ack)
    with pytest.raises(OSError, match="lost commit"):
        await run(coordinator, spec)
    monkeypatch.setattr(coordinator.store, "acommit", commit)
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_terminal_event_follows_atomic_database_commit(system):
    coordinator, spec, _ = system
    terminal_seen = False
    async for value in coordinator.astream(
        spec.session_id,
        agent_id=spec.agent_id,
        env=spec.env,
        run_id="first",
        input="first",
        sdk="fixture",
        user_id="user",
    ):
        if not isinstance(value, RunOutput) and value.event == "RunCompleted":
            terminal_seen = True
            state = await binding(coordinator)
            assert state["record"]["phase"] == "idle" and state["record"]["checkpoint"]
            row = await coordinator.store._transaction(
                lambda c: c.execute(select(coordinator.store.runs)).mappings().one()
            )
            assert row["status"] == "COMPLETED"
    assert terminal_seen


async def test_same_session_contention_and_independent_sessions(system):
    coordinator, spec, _ = system
    capture = coordinator.transfer.acapture
    entered, release = asyncio.Event(), asyncio.Event()

    async def pause_capture(*args, **kwargs):
        entered.set()
        await release.wait()
        return await capture(*args, **kwargs)

    coordinator.transfer.acapture = pause_capture
    first = asyncio.create_task(run(coordinator, spec))
    await asyncio.wait_for(entered.wait(), 20)
    # Capture holds no row locks, so a contending turn is refused at once instead of waiting behind it.
    with pytest.raises(SandboxSessionBusy):
        await asyncio.wait_for(run(coordinator, spec, "second"), 20)
    assert not first.done()
    release.set()
    assert (await first).status == RunStatus.completed
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    other = replace(spec, session_id="independent")
    assert (await run(coordinator, other, "independent")).status == RunStatus.completed


async def test_lost_destroy_ack_finalizes_without_restore_or_execution(system, monkeypatch):
    coordinator, spec, root = system
    destroy = coordinator.provider.adestroy

    async def lost_ack(handle):
        await destroy(handle)
        raise OSError("lost destroy acknowledgement")

    monkeypatch.setattr(coordinator.provider, "adestroy", lost_ack)
    with pytest.raises(OSError, match="lost destroy"):
        await run(coordinator, spec)
    assert (await binding(coordinator))["record"]["staged_checkpoint"]
    monkeypatch.setattr(coordinator.provider, "adestroy", destroy)
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_lost_compute_before_checkpoint_fails_without_model_replay(system, monkeypatch):
    coordinator, spec, _ = system
    capture = coordinator.transfer.acapture

    async def lose_computer(handle, **kwargs):
        await coordinator.provider.adestroy(handle)
        raise OSError("host lost before checkpoint")

    monkeypatch.setattr(coordinator.transfer, "acapture", lose_computer)
    with pytest.raises(OSError, match="host lost"):
        await run(coordinator, spec)
    monkeypatch.setattr(coordinator.transfer, "acapture", capture)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.error and "will not be repeated" in output.content
    assert output.metadata["retryable"] is False
    assert (await binding(coordinator))["record"]["checkpoint"] is None


def before_result(coordinator, monkeypatch, command):
    """Run ``command`` in the turn's computer once it has finished, before its result is staged."""
    poll = coordinator.client.apoll
    outputs = []

    async def finish(execution, **kwargs):
        page = await poll(execution, **kwargs)
        if page.result is not None and not outputs:
            outputs.append(await coordinator.provider.aexec(execution.computer, command))
        return page

    monkeypatch.setattr(coordinator.client, "apoll", finish)
    return outputs


async def test_a_virtualenv_in_the_workspace_checkpoints_and_runs_on_new_compute(system, monkeypatch):
    coordinator, spec, root = system
    made = before_result(coordinator, monkeypatch, ["python", "-m", "venv", "--without-pip", "/workspace/.venv"])
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert made[0].exit_code == 0
    used = before_result(
        coordinator, monkeypatch, ["/workspace/.venv/bin/python", "-c", "import sys; print(sys.prefix)"]
    )
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert used[0].exit_code == 0 and used[0].stdout.strip() == "/workspace/.venv"
    first, second = handles_of(coordinator)
    assert second.generation > first.generation
    # The host-side extraction leaves the interpreter link out rather than pointing it at this host.
    workspace = await restored_workspace(coordinator, root)
    assert (workspace / ".venv/pyvenv.cfg").is_file()
    links = [Path(parent, name) for parent, dirs, files in os.walk(workspace) for name in dirs + files]
    links = [path for path in links if path.is_symlink()]
    assert links and not any(os.readlink(path).startswith("/") for path in links)


async def test_a_turn_whose_files_cannot_be_saved_keeps_its_answer_and_says_what_was_not_saved(system, monkeypatch):
    coordinator, spec, root = system
    assert (await run(coordinator, spec)).status == RunStatus.completed
    before = (await binding(coordinator))["record"]
    before_result(coordinator, monkeypatch, ["mkfifo", "/workspace/pipe"])
    unsaved = await run(coordinator, spec, "second")
    # The turn completed: its own answer is the run's content, and the note under it names what happened.
    assert unsaved.status == RunStatus.completed
    assert unsaved.content.startswith("second\n\nThis turn's files were not saved: ")
    assert "workspace/pipe" in unsaved.content
    assert "starts from the files, and the agent's memory of the work, as they were before this turn" in unsaved.content
    assert unsaved.metadata["sandbox"]["workspace_rolled_back"] is True
    assert unsaved.metadata["sandbox"]["unsaved"] in unsaved.content and "checkpoint" not in unsaved.metadata["sandbox"]
    after = (await binding(coordinator))["record"]
    assert after["phase"] == "idle" and after["computer"] is None
    assert after["checkpoint"] == before["checkpoint"]
    monkeypatch.undo()
    # The stored outcome stands, and the session goes on from the save before that turn.
    assert (await run(coordinator, spec, "second")).content == unsaved.content
    assert (await run(coordinator, spec, "third")).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first", "third"]


async def test_a_first_turn_too_big_to_save_keeps_its_answer_and_names_the_limit(system, monkeypatch):
    from agno.sandbox.checkpoint import CheckpointArchive, CheckpointLimits

    coordinator, spec, root = system
    monkeypatch.setattr(coordinator.transfer, "archive", CheckpointArchive(CheckpointLimits(max_bytes=1024 * 1024)))
    before_result(coordinator, monkeypatch, ["dd", "if=/dev/urandom", "of=/workspace/big.bin", "bs=1M", "count=3"])
    unsaved = await run(coordinator, spec)
    assert unsaved.status == RunStatus.completed
    assert unsaved.content == (
        "first\n\nThis turn's files were not saved: the sandbox's files are over the limit of 1 MiB that can be "
        "saved. The next message in this conversation starts from a new sandbox: this was the conversation's "
        "first turn. Anything already pushed or sent elsewhere is unaffected."
    )
    record = (await binding(coordinator))["record"]
    assert record["phase"] == "idle" and record["checkpoint"] is None
    monkeypatch.undo()
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["second"]


async def test_restore_manifest_mismatch_is_rejected_before_execution(system, monkeypatch):
    coordinator, spec, root = system
    await run(coordinator, spec)
    restore = coordinator.transfer.arestore

    async def wrong_identity(*args, **kwargs):
        state = await restore(*args, **kwargs)
        state["binding"]["session_id"] = "other"
        return state

    monkeypatch.setattr(coordinator.transfer, "arestore", wrong_identity)
    with pytest.raises(SandboxError, match="manifest"):
        await run(coordinator, spec, "second")
    assert await recovered_effects(coordinator, root) == ["first"]
    monkeypatch.setattr(coordinator.transfer, "arestore", restore)
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_cancellation_discards_current_files_and_keeps_previous_boundary(system, monkeypatch):
    from agno.run import cancel

    coordinator, spec, root = system
    await run(coordinator, spec)

    async def cancelled(run_id):
        return run_id == "second"

    monkeypatch.setattr(cancel, "ais_cancelled", cancelled)

    async def must_not_allocate(*args, **kwargs):
        pytest.fail("Cancelled turn allocated compute")

    monkeypatch.setattr(coordinator.provider, "acreate", must_not_allocate)
    result = await run(coordinator, spec, "second", config={"delay": 2})
    assert result.status == RunStatus.cancelled
    assert await recovered_effects(coordinator, root) == ["first"]
    assert (await binding(coordinator))["record"]["phase"] == "idle"


async def test_changed_input_and_configuration_cannot_reuse_active_execution(system, monkeypatch):
    coordinator, spec, _ = system
    start = coordinator.client.astart

    async def lost_ack(*args, **kwargs):
        await start(*args, **kwargs)
        raise OSError("detach")

    monkeypatch.setattr(coordinator.client, "astart", lost_ack)
    with pytest.raises(OSError):
        await run(coordinator, spec)
    monkeypatch.setattr(coordinator.client, "astart", start)
    with pytest.raises(SandboxError, match="different input"):
        await coordinator.arun(
            spec.session_id,
            agent_id=spec.agent_id,
            env=spec.env,
            run_id="first",
            input="changed",
            sdk="fixture",
            user_id="user",
        )
    with pytest.raises(SandboxError, match="configuration changed"):
        await run(coordinator, spec, config={"delay": 1})
    assert (await run(coordinator, spec)).status == RunStatus.completed


async def test_cancelled_admission_does_not_strand_its_lease(system, monkeypatch):
    coordinator, spec, root = system
    claim = coordinator.store.aclaim
    entered, release = asyncio.Event(), asyncio.Event()

    async def delayed_ack(**kwargs):
        state = await claim(**kwargs)
        entered.set()
        await release.wait()
        return state

    monkeypatch.setattr(coordinator.store, "aclaim", delayed_ack)
    task = asyncio.create_task(run(coordinator, spec))
    await entered.wait()
    task.cancel()
    await asyncio.sleep(0.05)
    assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    monkeypatch.setattr(coordinator.store, "aclaim", claim)
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_crash_after_provision_replaces_unbound_computer_before_execution(system, monkeypatch):
    coordinator, spec, root = system
    write = coordinator.store._write_record
    failed = []

    def fail_binding(connection, lease, record, **kwargs):
        if record.get("computer") and not failed:
            failed.append(True)
            raise OSError("lost provisioning commit")
        return write(connection, lease, record, **kwargs)

    monkeypatch.setattr(coordinator.store, "_write_record", fail_binding)
    with pytest.raises(OSError, match="provisioning"):
        await run(coordinator, spec)
    state = await binding(coordinator)
    orphan = await coordinator.provider.afind(
        spec.session_id, agent_id=spec.agent_id, generation=state["record"]["generation"], env=spec.env
    )
    assert orphan is not None and state["record"]["computer"] is None
    monkeypatch.setattr(coordinator.store, "_write_record", write)
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert await coordinator.provider.aget(orphan.provider_ref) is None
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_native_mirror_failure_cannot_publish_success(system, monkeypatch):
    coordinator, spec, _ = system
    poll = coordinator.client.apoll

    async def warning(*args, **kwargs):
        page = await poll(*args, **kwargs)
        if page.result is not None and page.result["type"] == "execution_finished":
            page.result["run"]["metadata"] = {"warnings": [{"type": "transcript_persistence_failed"}]}
            page.result["run"]["tools"] = [{"tool_name": "fixture", "tool_call_id": "effect", "result": "already ran"}]
        return page

    monkeypatch.setattr(coordinator.client, "apoll", warning)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.error and "transcript persistence" in output.content
    assert output.tools[0].result == "already ran"
    assert output.metadata["retryable"] is False
    assert (await binding(coordinator))["record"]["checkpoint"] is None


async def test_a_native_pause_from_the_runtime_is_recorded_on_the_host_run(system, monkeypatch):
    """The coordinator recognizes the runtime's paused and continued events by their native request."""
    coordinator, spec, _ = system
    poll = coordinator.client.apoll
    injected = []
    recorded = []

    async def paused(*args, **kwargs):
        page = await poll(*args, **kwargs)
        if not injected:
            request = {"tool_call_id": "tool", "owner": "owner", "digest": "digest", "native": {}, "expires_at": 0}
            page.events[:0] = [
                {"event": "RunPaused", "run_id": "first", "external_agent_request": request},
                {"event": "RunContinued", "run_id": "first", "external_agent_request_id": "tool"},
            ]
            injected.append(True)
        return page

    async def record(lease, event):
        recorded.append(event["event"])

    monkeypatch.setattr(coordinator.client, "apoll", paused)
    monkeypatch.setattr(coordinator.store, "_anative_hitl_event", record)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.completed
    assert recorded == ["RunPaused", "RunContinued"]


async def test_next_turn_requires_the_committed_native_conversation(system, monkeypatch):
    coordinator, spec, _ = system
    await run(coordinator, spec)
    native = (await binding(coordinator))["record"]["native"]
    assert native["fixture_session_id"]
    sent = []
    start = coordinator.client.astart

    async def recording(*args, **kwargs):
        sent.append(kwargs.get("native_session_id"))
        return await start(*args, **kwargs)

    monkeypatch.setattr(coordinator.client, "astart", recording)
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert sent == [native["fixture_session_id"]]
    assert (await binding(coordinator))["record"]["native"] == native


async def test_restore_missing_native_state_fails_before_the_turn_runs(system, monkeypatch):
    coordinator, spec, root = system
    await run(coordinator, spec)
    restore = coordinator.transfer.arestore

    async def lose_native(handle, reference):
        state = await restore(handle, reference)
        removed = await coordinator.provider.aexec(handle, ["rm", "-f", "/runtime/native/fixture-session"])
        assert removed.exit_code == 0
        return state

    monkeypatch.setattr(coordinator.transfer, "arestore", lose_native)
    second = await run(coordinator, spec, "second")
    assert second.status == RunStatus.error
    # The model never ran, so this one is safe to retry.
    assert second.metadata["retryable"] is True
    record = (await binding(coordinator))["record"]
    assert record["phase"] == "idle" and record["native"]["fixture_session_id"]
    # The model never ran: the recovery point still holds only the first turn.
    assert await recovered_effects(coordinator, root) == ["first"]


async def unlocked(coordinator, run_id):
    """Whether another connection can lock the turn's run and binding rows right now."""
    store = coordinator.store

    def probe(connection):
        connection.execute(
            select(store.runs.c.run_id).where(store.runs.c.run_id == run_id).with_for_update(nowait=True)
        )
        connection.execute(select(store.bindings.c.session_id).with_for_update(nowait=True))

    try:
        await store._transaction(probe)
    except OperationalError:
        return False
    return True


async def stamp_attempt(coordinator, run_id, attempt):
    """Stamp the attempt on the run row, as the durable queue does before it re-drives the same run id."""
    store = coordinator.store

    def stamp(connection):
        data = connection.execute(select(store.runs.c.run_data).where(store.runs.c.run_id == run_id)).scalar_one()
        connection.execute(
            store.runs.update().where(store.runs.c.run_id == run_id).values(run_data={**data, "queue_attempt": attempt})
        )

    await store._transaction(stamp)


async def test_restore_and_capture_hold_no_row_locks(system, monkeypatch):
    coordinator, spec, root = system
    await run(coordinator, spec)
    restore, capture = coordinator.transfer.arestore, coordinator.transfer.acapture
    probes = []

    async def probing_restore(handle, reference):
        probes.append(("restore", await unlocked(coordinator, "second")))
        return await restore(handle, reference)

    async def probing_capture(handle, **kwargs):
        probes.append(("capture", await unlocked(coordinator, "second")))
        return await capture(handle, **kwargs)

    monkeypatch.setattr(coordinator.transfer, "arestore", probing_restore)
    monkeypatch.setattr(coordinator.transfer, "acapture", probing_capture)
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert probes == [("restore", True), ("capture", True)]
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_a_newer_attempt_replaces_a_computer_whose_restore_is_unconfirmed(system, monkeypatch):
    coordinator, spec, root = system
    await run(coordinator, spec)
    restore = coordinator.transfer.arestore
    entered, release = asyncio.Event(), asyncio.Event()

    async def stalled(handle, reference):
        entered.set()
        await release.wait()
        return await restore(handle, reference)

    monkeypatch.setattr(coordinator.transfer, "arestore", stalled)
    stale = asyncio.create_task(run(coordinator, spec, "second", queue_attempt=1))
    await asyncio.wait_for(entered.wait(), 20)
    stalled_generation = (await binding(coordinator))["record"]["generation"]
    monkeypatch.setattr(coordinator.transfer, "arestore", restore)
    await stamp_attempt(coordinator, "second", 2)
    retried = await asyncio.wait_for(run(coordinator, spec, "second", queue_attempt=2), 120)
    assert retried.status == RunStatus.completed
    assert retried.metadata["sandbox"]["generation"] == stalled_generation + 1
    release.set()
    with pytest.raises(SandboxError):
        await stale
    # The stalled attempt never executed: the turn ran once, on the replacement computer.
    assert await recovered_effects(coordinator, root) == ["first", "second"]
    assert await coordinator.provider.aget(handles_of(coordinator)[1].provider_ref) is None


async def test_a_cancelled_restore_is_retried_on_a_fresh_generation(system, monkeypatch):
    coordinator, spec, root = system
    await run(coordinator, spec)
    restore = coordinator.transfer.arestore
    entered = asyncio.Event()

    async def stalled(handle, reference):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(coordinator.transfer, "arestore", stalled)
    cancelled = asyncio.create_task(run(coordinator, spec, "second"))
    await asyncio.wait_for(entered.wait(), 20)
    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled
    monkeypatch.setattr(coordinator.transfer, "arestore", restore)
    retried = await run(coordinator, spec, "second")
    assert retried.status == RunStatus.completed
    assert retried.metadata["sandbox"]["generation"] == handles_of(coordinator)[1].generation + 1
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_a_takeover_during_a_capture_waits_for_its_pause_instead_of_retiring_the_computer(system, monkeypatch):
    coordinator, spec, root = system
    copy = coordinator.transfer._copy
    entered, release = asyncio.Event(), asyncio.Event()

    async def held(*args, **kwargs):
        # The first capture stalls while it holds the computer paused.
        if not entered.is_set():
            entered.set()
            await release.wait()
        return await copy(*args, **kwargs)

    monkeypatch.setattr(coordinator.transfer, "_copy", held)
    stale = asyncio.create_task(run(coordinator, spec, queue_attempt=1))
    await asyncio.wait_for(entered.wait(), 60)
    await stamp_attempt(coordinator, "first", 2)
    retried = asyncio.create_task(run(coordinator, spec, queue_attempt=2))
    await asyncio.sleep(3)
    assert not retried.done()
    release.set()
    assert (await asyncio.wait_for(retried, 120)).status == RunStatus.completed
    with pytest.raises(SandboxError):
        await stale
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_a_fenced_owner_never_resumes_the_computer_a_newer_owner_parked(system, monkeypatch):
    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 300
    monkeypatch.setattr(coordinator_module, "_CAPTURE_PAUSE_SECONDS", 0)
    stage_result, aget = coordinator.store.astage_result, coordinator.provider.aget
    staged, entered, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def staging(lease, result):
        state = await stage_result(lease, result)
        staged.set()
        return state

    async def held(provider_ref):
        # The first look after the result is staged stalls until the newer attempt has parked the computer.
        if staged.is_set() and not entered.is_set():
            entered.set()
            await release.wait()
        return await aget(provider_ref)

    monkeypatch.setattr(coordinator.store, "astage_result", staging)
    monkeypatch.setattr(coordinator.provider, "aget", held)
    stale = asyncio.create_task(run(coordinator, spec, queue_attempt=1))
    await asyncio.wait_for(entered.wait(), 60)
    await stamp_attempt(coordinator, "first", 2)
    assert (await asyncio.wait_for(run(coordinator, spec, queue_attempt=2), 120)).status == RunStatus.completed
    parked = handles_of(coordinator)[0]
    assert (await aget(parked.provider_ref)).state == "paused"
    release.set()
    with pytest.raises(SandboxError):
        await stale
    assert (await aget(parked.provider_ref)).state == "paused"
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_a_computer_left_paused_by_a_failed_capture_is_resumed(system, monkeypatch):
    coordinator, spec, root = system
    monkeypatch.setattr(coordinator_module, "_CAPTURE_PAUSE_SECONDS", 0)
    unpause = coordinator.transfer._unpause

    async def died_holding_the_pause(handle):
        raise OSError("worker died during capture")

    monkeypatch.setattr(coordinator.transfer, "_unpause", died_holding_the_pause)
    with pytest.raises(OSError, match="died"):
        await run(coordinator, spec)
    assert (await coordinator.provider.aget(handles_of(coordinator)[0].provider_ref)).state == "paused"
    monkeypatch.setattr(coordinator.transfer, "_unpause", unpause)
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_missing_checkpoint_object_ends_the_turn_without_a_retry(system):
    coordinator, spec, _ = system
    await run(coordinator, spec)
    committed = (await binding(coordinator))["record"]["checkpoint"]
    await coordinator.transfer.store.adelete(CheckpointRef(**committed))
    second = await run(coordinator, spec, "second")
    assert second.status == RunStatus.error and "checkpoint is missing" in second.content
    assert second.metadata["retryable"] is False
    record = (await binding(coordinator))["record"]
    assert record["phase"] == "idle" and record["checkpoint"] == committed
    # The computer created for the restore is retired with the turn.
    assert len(handles_of(coordinator)) == 2
    assert await coordinator.provider.aget(handles_of(coordinator)[1].provider_ref) is None


async def stored(coordinator, reference):
    try:
        await coordinator.transfer.store.averify(CheckpointRef(**reference))
    except CheckpointObjectNotFound:
        return False
    return True


async def test_retention_keeps_the_newest_checkpoints_and_deletes_the_rest(system):
    coordinator, spec, root = system
    coordinator.retain_checkpoints = 2
    committed = []
    for run_id in ("first", "second", "third"):
        await run(coordinator, spec, run_id)
        committed.append((await binding(coordinator))["record"]["checkpoint"])
    record = (await binding(coordinator))["record"]
    assert record["retained_checkpoints"] == committed[1:] and record["retired_checkpoints"] == []
    assert [await stored(coordinator, reference) for reference in committed] == [False, True, True]
    assert await recovered_effects(coordinator, root) == ["first", "second", "third"]


async def test_without_retention_every_checkpoint_is_kept(system):
    coordinator, spec, _ = system
    coordinator.retain_checkpoints = None
    committed = []
    for run_id in ("first", "second", "third"):
        await run(coordinator, spec, run_id)
        committed.append((await binding(coordinator))["record"]["checkpoint"])
    assert [await stored(coordinator, reference) for reference in committed] == [True, True, True]


async def test_a_failed_checkpoint_delete_is_retried_by_the_next_turn(system, monkeypatch):
    coordinator, spec, _ = system
    coordinator.retain_checkpoints = 1
    await run(coordinator, spec)
    first = (await binding(coordinator))["record"]["checkpoint"]
    delete = coordinator.transfer.store.adelete

    async def unavailable(reference):
        raise OSError("checkpoint store unavailable")

    monkeypatch.setattr(coordinator.transfer.store, "adelete", unavailable)
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert (await binding(coordinator))["record"]["retired_checkpoints"] == [first]
    assert await stored(coordinator, first)
    monkeypatch.setattr(coordinator.transfer.store, "adelete", delete)
    await run(coordinator, spec, "third")
    record = (await binding(coordinator))["record"]
    assert record["retired_checkpoints"] == [] and not await stored(coordinator, first)


async def test_an_unpublished_staged_checkpoint_is_deleted(system, monkeypatch):
    coordinator, spec, _ = system
    commit = coordinator.store.acommit
    staged = []

    async def finished_elsewhere(lease, **kwargs):
        staged.append((await coordinator.store.aget(lease)).record["staged_checkpoint"])

        def complete(connection):
            runs = coordinator.store.runs
            run_data = connection.execute(select(runs.c.run_data).where(runs.c.run_id == lease.run_id)).scalar_one()
            connection.execute(
                runs.update()
                .where(runs.c.run_id == lease.run_id)
                .values(status="COMPLETED", run_data={**run_data, "status": "COMPLETED", "content": "elsewhere"})
            )

        await coordinator.store._transaction(complete)
        return await commit(lease, **kwargs)

    monkeypatch.setattr(coordinator.store, "acommit", finished_elsewhere)
    assert (await run(coordinator, spec)).content == "elsewhere"
    assert staged[0] is not None and not await stored(coordinator, staged[0])
    assert (await binding(coordinator))["record"]["retired_checkpoints"] == []


async def delete_sessions(db, session_ids, user_id=None):
    if isinstance(db, AsyncPostgresDb):
        return await db.delete_sessions(session_ids, user_id=user_id)
    return await asyncio.to_thread(db.delete_sessions, session_ids, user_id)


async def delete_session(db, session_id, user_id=None):
    if isinstance(db, AsyncPostgresDb):
        return await db.delete_session(session_id, user_id=user_id)
    return await asyncio.to_thread(db.delete_session, session_id, user_id)


def register_cleanup(coordinator, spec):
    coordinator.agent_ids.add(spec.agent_id)
    coordinator.store.db.sandbox_coordinators = [coordinator]


@pytest.mark.parametrize("bulk", [False, True])
async def test_deleting_a_session_removes_its_warm_computer_and_every_checkpoint(system, bulk):
    coordinator, spec, _ = system
    coordinator.warm_computer_seconds = 300
    register_cleanup(coordinator, spec)
    await run(coordinator, spec)
    await run(coordinator, spec, "second")
    record = (await binding(coordinator))["record"]
    computer, references = record["computer"], record["retained_checkpoints"]
    assert computer is not None and len(references) == 2
    db = coordinator.store.db
    if bulk:
        await delete_sessions(db, [spec.session_id])
    else:
        assert await delete_session(db, spec.session_id)
    assert await coordinator.provider.aget(computer["provider_ref"]) is None
    assert [await stored(coordinator, reference) for reference in references] == [False, False]


async def test_a_delete_scoped_to_another_user_leaves_the_sandbox_alone(system):
    coordinator, spec, _ = system
    coordinator.warm_computer_seconds = 300
    register_cleanup(coordinator, spec)
    await run(coordinator, spec)
    record = (await binding(coordinator))["record"]
    assert not await delete_session(coordinator.store.db, spec.session_id, user_id="someone-else")
    await delete_sessions(coordinator.store.db, [spec.session_id], user_id="someone-else")
    assert await coordinator.provider.aget(record["computer"]["provider_ref"]) is not None
    assert await stored(coordinator, record["checkpoint"])


async def test_without_a_registered_coordinator_a_delete_leaves_the_sandbox_alone(system):
    coordinator, spec, _ = system
    coordinator.warm_computer_seconds = 300
    await run(coordinator, spec)
    record = (await binding(coordinator))["record"]
    assert await delete_session(coordinator.store.db, spec.session_id)
    assert await coordinator.provider.aget(record["computer"]["provider_ref"]) is not None
    assert await stored(coordinator, record["checkpoint"])


async def test_completion_without_native_conversation_cannot_publish(system, monkeypatch):
    coordinator, spec, _ = system
    poll = coordinator.client.apoll

    async def lost_native_id(*args, **kwargs):
        page = await poll(*args, **kwargs)
        if page.result is not None and page.result["type"] == "execution_finished":
            page.result["session"]["session_data"].pop("fixture_session_id")
        return page

    monkeypatch.setattr(coordinator.client, "apoll", lost_native_id)
    output = await run(coordinator, spec)
    # Publishing it would leave the next turn with no conversation to require.
    assert output.status == RunStatus.error and "native conversation" in output.content
    assert output.metadata["retryable"] is False
    record = (await binding(coordinator))["record"]
    assert record["checkpoint"] is None and not record.get("native")


async def test_completion_by_another_writer_releases_the_session(system, monkeypatch):
    coordinator, spec, _ = system
    commit = coordinator.store.acommit

    async def finished_elsewhere(lease, **kwargs):
        def complete(connection):
            runs = coordinator.store.runs
            run_data = connection.execute(select(runs.c.run_data).where(runs.c.run_id == lease.run_id)).scalar_one()
            connection.execute(
                runs.update()
                .where(runs.c.run_id == lease.run_id)
                .values(status="COMPLETED", run_data={**run_data, "status": "COMPLETED", "content": "elsewhere"})
            )

        await coordinator.store._transaction(complete)
        return await commit(lease)

    monkeypatch.setattr(coordinator.store, "acommit", finished_elsewhere)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.completed and output.content == "elsewhere"
    record = (await binding(coordinator))["record"]
    assert record["phase"] == "idle" and record["checkpoint"] is None
    monkeypatch.setattr(coordinator.store, "acommit", commit)
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed


@pytest.mark.parametrize("note", ["The sandbox reached its 512 MB memory limit during this turn.", None])
async def test_errored_run_carries_the_runtimes_memory_note(system, monkeypatch, note):
    coordinator, spec, _ = system
    poll = coordinator.client.apoll

    async def killed(*args, **kwargs):
        page = await poll(*args, **kwargs)
        if page.result is not None and page.result["type"] == "execution_finished":
            page.result["run"].update(status="ERROR", content="Command failed with exit code -9")
            if note:
                page.result["memory_note"] = note
        return page

    monkeypatch.setattr(coordinator.client, "apoll", killed)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.error
    assert output.content == "Command failed with exit code -9" + (". " + note if note else "")


async def test_runtime_failure_is_not_retried(system, monkeypatch):
    coordinator, spec, _ = system
    poll = coordinator.client.apoll

    async def crashed(*args, **kwargs):
        page = await poll(*args, **kwargs)
        if page.result is not None:
            page.result.clear()
            page.result.update(type="execution_error", error="harness crashed after its tools ran")
        return page

    monkeypatch.setattr(coordinator.client, "apoll", crashed)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.error and output.metadata["retryable"] is False


async def test_retry_during_finalization_must_match_the_original_request(system, monkeypatch):
    coordinator, spec, _ = system
    capture = coordinator.transfer.acapture

    async def unavailable(*args, **kwargs):
        raise OSError("checkpoint store unavailable")

    monkeypatch.setattr(coordinator.transfer, "acapture", unavailable)
    with pytest.raises(OSError):
        await run(coordinator, spec)
    monkeypatch.setattr(coordinator.transfer, "acapture", capture)
    with pytest.raises(SandboxError, match="configuration changed"):
        await coordinator.arun(
            spec.session_id,
            agent_id=spec.agent_id,
            env=spec.env,
            run_id="first",
            input="first",
            sdk="claude",
            user_id="user",
        )
    assert (await binding(coordinator))["record"]["phase"] == "finalizing"


async def test_repeated_cancellation_during_admission_does_not_strand_its_lease(system, monkeypatch):
    coordinator, spec, root = system
    claim = coordinator.store.aclaim
    entered, release = asyncio.Event(), asyncio.Event()

    async def delayed_ack(**kwargs):
        state = await claim(**kwargs)
        entered.set()
        await release.wait()
        return state

    monkeypatch.setattr(coordinator.store, "aclaim", delayed_ack)
    task = asyncio.create_task(run(coordinator, spec))
    await entered.wait()
    # A timeout followed by shutdown: the second cancel must not reach the committed claim.
    task.cancel()
    await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.sleep(0.05)
    assert not task.done()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    monkeypatch.setattr(coordinator.store, "aclaim", claim)
    # An unreleased lease would refuse this re-claim as busy for the whole lease.
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_large_structured_result_still_checkpoints(system, monkeypatch):
    coordinator, spec, root = system
    poll = coordinator.client.apoll

    async def large(*args, **kwargs):
        page = await poll(*args, **kwargs)
        if page.result is not None and page.result["type"] == "execution_finished":
            # Structure-heavy, like messages and tool calls: under the runtime's 1 MiB limit as compact
            # JSON, but about a quarter larger with the default separators the manifest is written with.
            page.result["run"]["metadata"] = {"items": [{"k": 1}] * 110_000}
            assert len(json.dumps(page.result, separators=(",", ":")).encode()) < 1024 * 1024
        return page

    monkeypatch.setattr(coordinator.client, "apoll", large)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.completed
    record = (await binding(coordinator))["record"]
    target = root / uuid4().hex
    state = await coordinator.transfer.store.arestore(CheckpointRef(**record["checkpoint"]), target)
    assert "result" not in state and len(state["result_sha256"]) == 64


async def test_switching_sdk_mid_session_is_refused_before_compute(system, monkeypatch):
    coordinator, spec, root = system
    await run(coordinator, spec)
    created = []
    create = coordinator.provider.acreate

    async def counting(*args, **kwargs):
        created.append(True)
        return await create(*args, **kwargs)

    monkeypatch.setattr(coordinator.provider, "acreate", counting)
    output = await coordinator.arun(
        spec.session_id,
        agent_id=spec.agent_id,
        env=spec.env,
        run_id="second",
        input="second",
        sdk="claude",
        user_id="user",
    )
    assert output.status == RunStatus.error and "belongs to fixture" in output.content
    assert output.metadata["retryable"] is False and created == []
    record = (await binding(coordinator))["record"]
    assert record["phase"] == "idle" and await recovered_effects(coordinator, root) == ["first"]


async def test_invalid_start_request_retires_the_turn_and_releases_the_session(system, monkeypatch):
    coordinator, spec, root = system
    start = coordinator.client.astart

    async def rejected(*args, **kwargs):
        raise ValueError("Runtime request exceeds 1 MiB")

    monkeypatch.setattr(coordinator.client, "astart", rejected)
    first = await run(coordinator, spec)
    assert first.status == RunStatus.error and "exceeds 1 MiB" in str(first.content)
    row = await binding(coordinator)
    # Nothing executed: the session is released and the provisioned computer is gone.
    assert row["run_id"] is None and row["record"]["phase"] == "idle" and row["record"].get("computer") is None
    assert (
        await coordinator.provider.afind(
            spec.session_id, agent_id=spec.agent_id, generation=row["record"]["generation"], env=spec.env
        )
        is None
    )
    monkeypatch.setattr(coordinator.client, "astart", start)
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["second"]


async def test_request_near_the_limit_is_refused_before_the_claim(system):
    coordinator, spec, root = system
    # Sized so the fingerprint form of the request is exactly 1 MiB; the real start request is larger.
    shape = dict(
        version=1,
        execution_id="validate",
        run_id="first",
        agent_id=spec.agent_id,
        session_id=spec.session_id,
        user_id="user",
        input="",
        sdk="fixture",
        config={},
        execution_timeout=900,
    )
    text = "x" * (1024 * 1024 - len(json.dumps(shape).encode()))
    with pytest.raises(ValueError, match="exceeds"):
        await coordinator.arun(
            spec.session_id,
            agent_id=spec.agent_id,
            env=spec.env,
            run_id="first",
            input=text,
            sdk="fixture",
            user_id="user",
        )
    assert await coordinator.store._transaction(lambda c: c.execute(select(coordinator.store.bindings)).first()) is None


async def test_finished_turn_does_not_relinquish_a_released_lease(system, monkeypatch):
    coordinator, spec, root = system
    relinquish, calls = coordinator.store.arelinquish, []

    async def counted(lease):
        calls.append(lease)
        await relinquish(lease)

    monkeypatch.setattr(coordinator.store, "arelinquish", counted)
    assert (await run(coordinator, spec)).status == RunStatus.completed
    assert calls == []
    # A caller that leaves mid-turn still detaches.
    task = asyncio.create_task(run(coordinator, spec, "second", config={"delay": 5}))
    await asyncio.sleep(1.5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(calls) == 1


async def test_repeated_cancellation_still_releases_the_lease(system, monkeypatch):
    coordinator, spec, _ = system
    relinquish, released, entered = coordinator.store.arelinquish, [], asyncio.Event()

    async def slow(lease):
        entered.set()
        await asyncio.sleep(0.5)
        await relinquish(lease)
        released.append(lease)

    monkeypatch.setattr(coordinator.store, "arelinquish", slow)
    task = asyncio.create_task(run(coordinator, spec, config={"delay": 20, "steps": 20}))
    await asyncio.sleep(6)
    task.cancel()
    await asyncio.wait_for(entered.wait(), 10)
    # A second cancel, say shutdown after a timeout, lands while the release is in flight.
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert released


async def test_cancellation_does_not_overwrite_a_recorded_stop(system, monkeypatch):
    coordinator, spec, _ = system
    store = coordinator.store
    prepared = RunOutput(
        run_id="first",
        agent_id=spec.agent_id,
        session_id=spec.session_id,
        user_id="user",
        input=RunInput(input_content="first"),
        status=RunStatus.running,
    ).to_dict()
    prepared["queue_attempt"] = None
    state = await store.aclaim(
        agent_id=spec.agent_id,
        session_id=spec.session_id,
        user_id="user",
        run_id="first",
        owner="crashed",
        prepared_run=prepared,
    )
    # An earlier attempt recorded an error stop and then died before cleanup finished.
    await store.abegin_stop(state.lease, status="ERROR", reason="original failure")
    await store._transaction(lambda c: c.execute(store.bindings.update().values(expires_at=None)))

    async def cancelled(run_id):
        return True

    monkeypatch.setattr("agno.run.cancel.ais_cancelled", cancelled)
    output = await run(coordinator, spec)
    assert output.status == RunStatus.error and output.content == "original failure"


async def executing(coordinator):
    """The binding once a turn's computer is bound and its execution has had time to start."""
    store = coordinator.store

    async def bound():
        while True:
            row = await store._transaction(lambda c: c.execute(select(store.bindings)).mappings().one_or_none())
            if row is not None and row["record"]["phase"] == "executing" and row["record"].get("computer"):
                return dict(row)
            await asyncio.sleep(0.05)

    row = await asyncio.wait_for(bound(), 30)
    await asyncio.sleep(1)
    return row


async def test_a_cancel_from_another_replica_ends_the_turn_cancelled(system):

    coordinator, spec, root = system
    await run(coordinator, spec)
    task = asyncio.create_task(run(coordinator, spec, "second", config={"delay": 20, "steps": 20}))
    row = await executing(coordinator)
    # Another replica's cancel endpoint: it fences the lease and removes the computer, but its
    # cancel intent never reaches this process.
    other = SandboxCoordinator(coordinator.store.db, coordinator.provider, coordinator.transfer, poll_wait=1)
    await other._aterminate(
        spec.session_id,
        agent_id=spec.agent_id,
        run_id="second",
        user_id="user",
        queue_attempt=row["queue_attempt"],
        status="CANCELLED",
        reason="Run cancelled",
        env=spec.env,
    )
    with pytest.raises(RunCancelledException):
        await asyncio.wait_for(task, 30)
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_a_stop_claimed_elsewhere_reads_as_cancelled_before_the_computer_is_removed(system):

    coordinator, spec, _ = system
    store = coordinator.store
    task = asyncio.create_task(run(coordinator, spec, config={"delay": 20, "steps": 20}))
    row = await executing(coordinator)
    assert await store.acancelled_elsewhere(spec.session_id, "first") is False
    state = await store._aclaim_stop(
        agent_id=spec.agent_id,
        session_id=spec.session_id,
        user_id="user",
        run_id="first",
        queue_attempt=row["queue_attempt"],
        status="CANCELLED",
        reason="Run cancelled",
    )
    with pytest.raises(RunCancelledException):
        await asyncio.wait_for(task, 30)
    # Only the binding says so yet: the row turns CANCELLED once the other replica removes the computer.
    status = await store._transaction(
        lambda c: c.execute(select(store.runs.c.status).where(store.runs.c.run_id == "first")).scalar_one()
    )
    assert status == "RUNNING"
    assert (await coordinator._stop(state.lease, status="CANCELLED", reason="Run cancelled"))["status"] == "CANCELLED"
    assert await store.acancelled_elsewhere(spec.session_id, "first") is True


async def test_the_attempt_that_finds_its_computer_lost_restores_and_completes(system):
    coordinator, spec, root = system
    await run(coordinator, spec)
    before = (await binding(coordinator))["record"]
    # The process running the turn dies, then its host: the binding still names the lost computer.
    task = asyncio.create_task(run(coordinator, spec, "second", config={"delay": 20, "steps": 20}))
    await executing(coordinator)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await coordinator.provider.adestroy(handles_of(coordinator)[-1])
    retried = await run(coordinator, spec, "second", config={"delay": 20, "steps": 20})
    assert retried.status == RunStatus.completed, retried.content
    after = (await binding(coordinator))["record"]
    assert after["generation"] == before["generation"] + 2
    assert len(handles_of(coordinator)) == 3
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_a_native_approval_turn_whose_computer_is_lost_is_not_replayed(system):
    coordinator, spec, _ = system
    await run(coordinator, spec)
    config = {"delay": 20, "steps": 20, "_native_hitl": True}
    task = asyncio.create_task(run(coordinator, spec, "second", config=config))
    await executing(coordinator)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await coordinator.provider.adestroy(handles_of(coordinator)[-1])
    # Its pending approvals belong to the lost execution, so a fresh one must not stand in for it.
    failed = await run(coordinator, spec, "second", config=config)
    assert failed.status == RunStatus.error and failed.metadata["retryable"] is False
    assert "computer was lost" in failed.content
    assert len(handles_of(coordinator)) == 2


async def test_a_replacement_lost_again_ends_the_attempt_retryable(system, monkeypatch):
    coordinator, spec, _ = system
    await run(coordinator, spec)
    task = asyncio.create_task(run(coordinator, spec, "second", config={"delay": 20, "steps": 20}))
    await executing(coordinator)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await coordinator.provider.adestroy(handles_of(coordinator)[-1])
    restore = coordinator.transfer.arestore

    async def restore_then_lose(handle, reference):
        state = await restore(handle, reference)
        await coordinator.provider.adestroy(handle)
        return state

    # The replacement is lost as well: one replacement per attempt, then the queue decides.
    monkeypatch.setattr(coordinator.transfer, "arestore", restore_then_lose)
    failed = await run(coordinator, spec, "second", config={"delay": 20, "steps": 20})
    assert failed.status == RunStatus.error and failed.metadata["retryable"] is True
    assert "computer was lost" in failed.content
    assert len(handles_of(coordinator)) == 3


async def test_retryable_restore_failure_runs_again_on_the_next_queue_attempt(system, monkeypatch):
    coordinator, spec, root = system
    store = coordinator.store
    await run(coordinator, spec)
    restore = coordinator.transfer.arestore

    async def lose_native(handle, reference):
        state = await restore(handle, reference)
        await coordinator.provider.aexec(handle, ["rm", "-f", "/runtime/native/fixture-session"])
        return state

    monkeypatch.setattr(coordinator.transfer, "arestore", lose_native)
    failed = await run(coordinator, spec, "second", queue_attempt=1)
    assert failed.status == RunStatus.error and failed.metadata["retryable"] is True
    monkeypatch.setattr(coordinator.transfer, "arestore", restore)

    # The durable queue stamps attempt 2 on the run row, then re-drives the same run id.
    def stamp(connection):
        data = connection.execute(select(store.runs.c.run_data).where(store.runs.c.run_id == "second")).scalar_one()
        connection.execute(
            store.runs.update().where(store.runs.c.run_id == "second").values(run_data={**data, "queue_attempt": 2})
        )

    await store._transaction(stamp)
    retried = await run(coordinator, spec, "second", queue_attempt=2)
    assert retried.status == RunStatus.completed
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_sync_stream_yields_events_then_the_committed_output(system):
    coordinator, spec, root = system
    if isinstance(coordinator.store.db, AsyncPostgresDb):
        pytest.skip("stream() is the synchronous variant; AsyncPostgresDb uses astream")
    values = await asyncio.to_thread(
        lambda: list(
            coordinator.stream(
                spec.session_id,
                agent_id=spec.agent_id,
                env=spec.env,
                run_id="first",
                input="first",
                sdk="fixture",
                user_id="user",
                config={"steps": 2},
            )
        )
    )
    assert isinstance(values[-1], RunOutput) and values[-1].status == RunStatus.completed
    assert any(isinstance(value, RunCompletedEvent) for value in values[:-1])
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_next_turn_resumes_the_warm_computer(system, monkeypatch):
    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 300
    restores = []
    restore = coordinator.transfer.arestore

    async def counted(*args, **kwargs):
        restores.append(args)
        return await restore(*args, **kwargs)

    monkeypatch.setattr(coordinator.transfer, "arestore", counted)
    await run(coordinator, spec)
    first = (await binding(coordinator))["record"]
    assert first["warm_until"] and first["computer"] and not first["computer_stopped"]
    assert (await coordinator.provider.aget(handles_of(coordinator)[0].provider_ref)).state == "paused"
    # The checkpoint is still the recovery point, captured after the turn.
    assert await recovered_effects(coordinator, root) == ["first"]

    result = await run(coordinator, spec, "second")
    assert result.status == RunStatus.completed and result.metadata["sandbox"]["resumed"] is True
    second = (await binding(coordinator))["record"]
    assert second["generation"] == first["generation"] and restores == []
    assert len(handles_of(coordinator)) == 1
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_a_lost_warm_computer_is_replaced_from_the_checkpoint(system):
    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 300
    assert (await run(coordinator, spec)).metadata["sandbox"]["resumed"] is False
    first = (await binding(coordinator))["record"]
    await coordinator.provider.adestroy(handles_of(coordinator)[0])
    replaced = await run(coordinator, spec, "second")
    assert replaced.status == RunStatus.completed and replaced.metadata["sandbox"]["resumed"] is False
    second = (await binding(coordinator))["record"]
    assert second["generation"] == first["generation"] + 1
    assert len(handles_of(coordinator)) == 2
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_an_expired_warm_window_retires_the_computer(system):
    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 1
    await run(coordinator, spec)
    kept = handles_of(coordinator)[0]
    await asyncio.sleep(1.5)
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert len(handles_of(coordinator)) == 2
    assert await coordinator.provider.aget(kept.provider_ref) is None
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_a_cancelled_warm_turn_retires_the_computer_and_keeps_the_boundary(system, monkeypatch):
    from agno.run import cancel

    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 300
    await run(coordinator, spec)
    kept = handles_of(coordinator)[0]

    async def cancelled(run_id):
        return run_id == "second"

    monkeypatch.setattr(cancel, "ais_cancelled", cancelled)
    assert (await run(coordinator, spec, "second", config={"delay": 2})).status == RunStatus.cancelled
    assert await coordinator.provider.aget(kept.provider_ref) is None
    assert await recovered_effects(coordinator, root) == ["first"]
    assert (await binding(coordinator))["record"].get("warm_until") is None


async def test_retire_computer_removes_the_warm_computer_and_keeps_the_checkpoint(system):
    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 300
    await run(coordinator, spec)
    kept = handles_of(coordinator)[0]
    assert await coordinator.aretire_computer(spec.session_id, agent_id=spec.agent_id, user_id="user") is True
    assert await coordinator.provider.aget(kept.provider_ref) is None
    assert await coordinator.aretire_computer(spec.session_id, agent_id=spec.agent_id, user_id="user") is False
    record = (await binding(coordinator))["record"]
    assert record["phase"] == "idle" and record["computer"] is None and record.get("warm_until") is None
    # The next turn restores from the checkpoint on a fresh generation.
    assert (await run(coordinator, spec, "second")).status == RunStatus.completed
    assert len(handles_of(coordinator)) == 2
    assert await recovered_effects(coordinator, root) == ["first", "second"]


async def test_sweep_retires_only_expired_warm_computers(system):
    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 300
    await run(coordinator, spec)
    kept = handles_of(coordinator)[0]
    assert await coordinator.asweep_warm() == 0
    assert (await coordinator.provider.aget(kept.provider_ref)).state == "paused"
    # Move the window into the past, as time would.
    await coordinator.store._transaction(
        lambda c: c.execute(
            update(coordinator.store.bindings).values(
                record=coordinator.store.bindings.c.record.op("||")({"warm_until": time.time() - 1})
            )
        )
    )
    assert await coordinator.asweep_warm() == 1
    assert await coordinator.provider.aget(kept.provider_ref) is None
    assert await coordinator.asweep_warm() == 0


async def test_a_cancelled_sweep_still_removes_the_computer_it_released(system, monkeypatch):
    coordinator, spec, root = system
    coordinator.warm_computer_seconds = 300
    await run(coordinator, spec)
    kept = handles_of(coordinator)[0]
    await coordinator.store._transaction(
        lambda c: c.execute(
            update(coordinator.store.bindings).values(
                record=coordinator.store.bindings.c.record.op("||")({"warm_until": time.time() - 1})
            )
        )
    )
    destroy, started = coordinator.provider.adestroy, asyncio.Event()

    async def slow_destroy(handle):
        started.set()
        await asyncio.sleep(1)
        await destroy(handle)

    monkeypatch.setattr(coordinator.provider, "adestroy", slow_destroy)
    sweep = asyncio.create_task(coordinator.asweep_warm())
    await started.wait()
    sweep.cancel()
    with pytest.raises(asyncio.CancelledError):
        await sweep
    assert await coordinator.provider.aget(kept.provider_ref) is None


async def test_a_sweep_leaves_other_agents_warm_computers_to_their_own_coordinator(system):
    coordinator, spec, _ = system
    coordinator.warm_computer_seconds = 300
    coordinator.agent_ids.add(spec.agent_id)
    # Another agent on the same session tables, served by a provider in another Docker namespace.
    provider = DockerSandbox(IMAGE, namespace=coordinator.provider.namespace + "-b", memory_mb=512, workspace_mb=32)
    created = []
    original = provider.acreate

    async def create(session_id, **kwargs):
        handle = await original(session_id, **kwargs)
        created.append(handle)
        return handle

    provider.acreate = create
    other = SandboxCoordinator(
        coordinator.store.db, provider, DockerCheckpointTransfer(provider, coordinator.transfer.store), poll_wait=1
    )
    other.agent_ids.add("other")
    store = coordinator.store
    try:
        await run(coordinator, spec)
        await run(other, replace(spec, agent_id="other", session_id="other-session"), "other-first")
        await store._transaction(
            lambda c: c.execute(
                update(store.bindings).values(record=store.bindings.c.record.op("||")({"warm_until": time.time() - 1}))
            )
        )
        assert await coordinator.asweep_warm() == 1
        assert await coordinator.provider.aget(handles_of(coordinator)[0].provider_ref) is None
        # Still named by its binding and still there, so its own coordinator can remove it.
        record = await store._transaction(
            lambda c: c.execute(
                select(store.bindings.c.record).where(store.bindings.c.session_id == "other-session")
            ).scalar_one()
        )
        assert record["computer"]["provider_ref"] == created[0].provider_ref
        assert (await provider.aget(created[0].provider_ref)).state == "paused"
        assert await other.asweep_warm() == 1
        assert await provider.aget(created[0].provider_ref) is None
    finally:
        for handle in created:
            await provider.adestroy(handle)


async def restored_workspace(coordinator, tmp_path):
    record = (await binding(coordinator))["record"]
    target = tmp_path / uuid4().hex
    await coordinator.transfer.store.arestore(CheckpointRef(**record["checkpoint"]), target)
    return target / "workspace"


async def test_attachments_are_staged_checkpointed_and_restored_on_new_compute(system):
    from agno.media import File, Image

    coordinator, spec, root = system
    first_bytes, second_bytes = b"first attachment\n", b"second attachment, different bytes\n"
    first = await run(
        coordinator,
        spec,
        files=[File(content=first_bytes, filename="same.txt")],
        images=[Image(content=b"\x89PNG-fixture", format="png")],
    )
    assert first.status == RunStatus.completed
    assert [file.get_content_bytes() for file in first.input.files] == [first_bytes]
    workspace = await restored_workspace(coordinator, root)
    assert (workspace / ".agno/uploads/first/same.txt").read_bytes() == first_bytes
    # Files keep their sanitised name; the harness adapter numbers images from 1 as image-<n>.<format>.
    assert sorted(path.name for path in (workspace / ".agno/uploads/first").iterdir()) == ["image-1.png", "same.txt"]
    assert (workspace / ".agno/uploads/first/image-1.png").read_bytes() == b"\x89PNG-fixture"
    previous = (await binding(coordinator))["record"]
    second = await run(coordinator, spec, "second", files=[File(content=second_bytes, filename="same.txt")])
    assert second.status == RunStatus.completed
    assert (await binding(coordinator))["record"]["generation"] > previous["generation"]
    third = await run(coordinator, spec, "third")
    assert third.status == RunStatus.completed
    workspace = await restored_workspace(coordinator, root)
    assert (workspace / ".agno/uploads/first/same.txt").read_bytes() == first_bytes
    assert (workspace / ".agno/uploads/second/same.txt").read_bytes() == second_bytes
    assert not (workspace / ".agno/uploads/third").exists()
    assert await recovered_effects(coordinator, root) == ["first", "second", "third"]
    again = await run(coordinator, spec, "second", files=[File(content=second_bytes, filename="same.txt")])
    assert again.to_dict() == second.to_dict()
    assert (await restored_workspace(coordinator, root) / ".agno/uploads/second/same.txt").read_bytes() == second_bytes


async def test_rejected_attachments_allocate_no_compute_and_keep_the_last_checkpoint(system):
    from agno.media import File

    coordinator, spec, root = system
    assert (await run(coordinator, spec)).status == RunStatus.completed
    before = (await binding(coordinator))["record"]
    with pytest.raises(ValueError):
        await run(coordinator, spec, "second", files=[File(url="https://example.com/a.txt")])
    assert (await binding(coordinator))["record"] == before
    assert await recovered_effects(coordinator, root) == ["first"]


async def test_failed_staging_ends_the_turn_in_error_and_keeps_the_previous_checkpoint(system):
    from agno.media import File

    coordinator, spec, root = system
    assert (await run(coordinator, spec)).status == RunStatus.completed
    before = (await binding(coordinator))["record"]
    # A run id the upload folder cannot be named after: the runtime refuses to stage it.
    failed = await run(coordinator, spec, "bad:id", files=[File(content=b"abc", filename="a.txt")])
    assert failed.status == RunStatus.error
    after = (await binding(coordinator))["record"]
    assert after["checkpoint"] == before["checkpoint"] and after["checkpoint_identity"] == before["checkpoint_identity"]
    assert await recovered_effects(coordinator, root) == ["first"]
    assert not list((await restored_workspace(coordinator, root)).glob(".agno/uploads/*"))


async def test_sync_stream_carries_attachments_into_the_checkpoint(system):
    from agno.media import File

    coordinator, spec, root = system
    if isinstance(coordinator.store.db, AsyncPostgresDb):
        pytest.skip("stream() is the synchronous variant; AsyncPostgresDb uses astream")
    values = await asyncio.to_thread(
        lambda: list(
            coordinator.stream(
                spec.session_id,
                agent_id=spec.agent_id,
                env=spec.env,
                run_id="first",
                input="first",
                sdk="fixture",
                user_id="user",
                files=[File(content=b"streamed bytes", filename="s.txt")],
            )
        )
    )
    assert isinstance(values[-1], RunOutput) and values[-1].status == RunStatus.completed
    assert (await restored_workspace(coordinator, root) / ".agno/uploads/first/s.txt").read_bytes() == b"streamed bytes"


async def test_cancelling_a_running_attachment_turn_discards_its_files_and_keeps_the_previous_checkpoint(
    system, monkeypatch
):
    from agno.media import File
    from agno.run import cancel

    coordinator, spec, root = system
    await run(coordinator, spec)
    before = (await binding(coordinator))["record"]
    started = asyncio.Event()
    start = coordinator.client.astart

    async def astart(*args, **kwargs):
        result = await start(*args, **kwargs)
        started.set()
        return result

    async def cancelled(run_id):
        return run_id == "second" and started.is_set()

    monkeypatch.setattr(coordinator.client, "astart", astart)
    monkeypatch.setattr(cancel, "ais_cancelled", cancelled)
    result = await run(
        coordinator, spec, "second", files=[File(content=b"abc", filename="a.txt")], config={"delay": 30}
    )
    assert started.is_set(), "the turn was cancelled before it reached the runtime"
    assert result.status == RunStatus.cancelled
    after = (await binding(coordinator))["record"]
    assert after["checkpoint"] == before["checkpoint"] and after["phase"] == "idle"
    assert await recovered_effects(coordinator, root) == ["first"]
    assert not list((await restored_workspace(coordinator, root)).glob(".agno/uploads/*"))


async def test_a_listed_repository_that_cannot_be_cloned_does_not_fail_the_turn(system):
    coordinator, spec, _ = system
    # This computer has no network, so the clone fails. The turn runs all the same.
    listed = {"url": "https://github.com/example/application", "branch": "main"}
    output = await run(coordinator, spec, config={"repository": listed})
    assert output.status == RunStatus.completed, output.content
    assert [item["url"] for item in output.metadata["sandbox"]["repositories_not_cloned"]] == [listed["url"]]
    assert "repository" not in output.metadata["sandbox"] and "repositories" not in output.metadata["sandbox"]
    record = (await binding(coordinator))["record"]
    assert record.get("checkpoint")


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("AGNO_TEST_LIVE_REPOSITORY") != "1", reason="Set AGNO_TEST_LIVE_REPOSITORY=1")
async def test_live_ready_repository_warm_resume_and_replacement(system):
    coordinator, spec, tmp_path = system
    coordinator.provider.network = "isolated"
    coordinator.warm_computer_seconds = 300
    config = {"repository": {"url": "https://github.com/octocat/Hello-World", "branch": "master"}}
    first = await run(coordinator, spec, config=config)
    assert first.status == RunStatus.completed, first.content
    pin = first.metadata["sandbox"]["repository"]
    assert [item["path"] for item in first.metadata["sandbox"]["repositories"]] == ["/workspace/Hello-World"]
    handle = handles_of(coordinator)[-1]
    await coordinator.provider.aresume(handle)
    edited = await coordinator.provider.aexec(
        handle, ["sh", "-c", "printf 'agent edit' > /workspace/Hello-World/extra.txt"]
    )
    assert edited.exit_code == 0
    second = await run(coordinator, spec, "second", config=config)
    assert second.status == RunStatus.completed, second.content
    assert second.metadata["sandbox"]["resumed"] is True
    assert second.metadata["sandbox"]["repository"] == pin
    await coordinator.provider.adestroy(handle)
    third = await run(coordinator, spec, "third", config=config)
    assert third.status == RunStatus.completed, third.content
    assert third.metadata["sandbox"]["resumed"] is False
    assert third.metadata["sandbox"]["repository"] == pin
    restored = tmp_path / "repository-checkpoint"
    await coordinator.transfer.store.arestore(CheckpointRef(**third.metadata["sandbox"]["checkpoint"]), restored)
    (entry,) = json.loads((restored / "native/repositories.json").read_text())["repositories"]
    assert {key: entry[key] for key in ("url", "branch", "commit")} == pin
    assert (restored / "workspace/Hello-World/extra.txt").read_text() == "agent edit"
    # The session keeps what it was given: another branch, or no repository at all, changes nothing in it.
    other = await run(coordinator, spec, "other", config={"repository": {**config["repository"], "branch": "other"}})
    assert other.status == RunStatus.completed, other.content
    assert other.metadata["sandbox"]["repository"] == pin
    none = await run(coordinator, spec, "none", config={})
    assert none.status == RunStatus.completed, none.content
    assert [item["path"] for item in none.metadata["sandbox"]["repositories"]] == ["/workspace/Hello-World"]


async def test_inbound_metadata_persists_without_overriding_runtime_status(system):
    coordinator, spec, _ = system
    spec = replace(spec, env={**spec.env, "GITHUB_TOKEN": "non-repository-token"})
    metadata = {"trace_id": "request-trace", "sandbox": {"repository": "forged"}, "retryable": True}
    first = await run(coordinator, spec, metadata=metadata)
    assert first.status == RunStatus.completed, first.content
    assert first.metadata["trace_id"] == "request-trace"
    assert "repository" not in first.metadata["sandbox"]
    assert "retryable" not in first.metadata
    again = await run(coordinator, spec, metadata=metadata)
    assert again.to_dict() == first.to_dict()
    later = await run(coordinator, spec, "later")
    assert later.status == RunStatus.completed, later.content
    assert "trace_id" not in later.metadata
    failed = await run(coordinator, spec, "timeout", metadata=metadata, config={"delay": 10}, execution_timeout=0.2)
    assert failed.status == RunStatus.error
    assert failed.metadata["trace_id"] == "request-trace"
    assert failed.metadata["retryable"] is False
    assert "repository" not in failed.metadata["sandbox"]


async def test_cancel_recovers_scoped_orphan_without_credentials(system, monkeypatch):
    from dataclasses import replace

    from agno.sandbox import SandboxEnv

    coordinator, spec, _ = system
    scoped = replace(spec, env=SandboxEnv("review", lambda: {"GH_TOKEN": "fixture-reader"})._resolve(spec.env))
    write = coordinator.store._write_record

    def lose_provision_commit(connection, lease, record, **kwargs):
        if record.get("computer"):
            raise OSError("lost provisioning commit")
        return write(connection, lease, record, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(coordinator.store, "_write_record", lose_provision_commit)
        with pytest.raises(OSError, match="provisioning"):
            await run(coordinator, scoped)
    record = (await binding(coordinator))["record"]
    assert record["computer"] is None
    orphan = handles_of(coordinator)[0]
    await coordinator._aterminate(
        spec.session_id,
        agent_id=spec.agent_id,
        run_id="first",
        user_id="user",
        queue_attempt=None,
        status="CANCELLED",
        reason="cancelled",
        env=spec.env,
    )
    assert await coordinator.provider.aget(orphan.provider_ref) is None
    assert (await binding(coordinator))["record"]["phase"] == "idle"
    assert (await run(coordinator, scoped, "next")).status == RunStatus.completed
