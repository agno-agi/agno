"""Durable cold-replacement session execution. Service credentials stay on this side."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import threading
import time
from contextlib import suppress
from copy import deepcopy
from dataclasses import asdict
from queue import Queue
from typing import Any, AsyncGenerator, Dict, Iterator, List, Mapping, Optional, Sequence, Set, Union
from uuid import uuid4

from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.exceptions import SandboxDeletionRefused
from agno.media import File, Image
from agno.models.message import Message
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunErrorEvent,
    RunInput,
    RunOutput,
    run_output_event_from_dict,
)
from agno.run.base import RunStatus
from agno.sandbox.base import Sandbox, SandboxCreateNotSent, SandboxError, SandboxHandle, _retention, _sync
from agno.sandbox.checkpoint import CheckpointContentError, CheckpointObjectNotFound, CheckpointRef
from agno.sandbox.client import RuntimeExecution, SandboxRuntimeClient
from agno.sandbox.media import decode_media, encode_media
from agno.sandbox.postgres import (
    SandboxCreateBusy,
    SandboxLease,
    SandboxLeaseLost,
    SandboxRunFinished,
    SandboxState,
    _drain,
    _SandboxStore,
    _settled,
)
from agno.sandbox.protocol import NATIVE_SESSION_KEYS
from agno.sandbox.transfer import CheckpointTransfer
from agno.utils.log import log_warning

# How long finalization waits for another owner's capture to release a paused computer; Docker
# pauses it for two copies of at most 120 seconds each.
_CAPTURE_PAUSE_SECONDS = 300.0

_CHECKPOINT_MISSING = (
    "This session's sandbox checkpoint is missing from checkpoint storage, so its workspace and conversation "
    "cannot be restored; start a new session, and check that every replica uses the same checkpoints= store"
)


class SandboxCoordinator:
    """Restore, execute, checkpoint and atomically complete one logical session turn.

    Leases and recovery state live in ``db``, the same PostgresDb as the agent's
    sessions and runs. All replicas need the same provider namespace and durable
    checkpoint storage.

    Every turn ends with a checkpoint, which is the recovery point. The computer
    itself is kept for ``warm_computer_seconds`` afterwards, paused where the provider can
    pause and idle otherwise, and the next turn resumes it instead of creating a
    new one and restoring: no cold start, files and processes as the last turn
    left them. A computer that is gone, expired or differently configured is
    replaced by a fresh generation restored from the checkpoint, which is the only
    path with ``warm_computer_seconds=0``. Losing a caller detaches it; explicit
    cancellation and failures retire the computer. A warm computer past its window
    is retired by its session's next claim; one whose session never gets another
    turn is retired by ``asweep_warm``, which AgentOS's queue worker runs every few
    minutes. Without AgentOS, run it periodically yourself.
    """

    def __init__(
        self,
        db: Union[PostgresDb, AsyncPostgresDb],
        provider: Sandbox,
        transfer: CheckpointTransfer,
        *,
        lease_seconds: float = 600,
        poll_wait: float = 5,
        warm_computer_seconds: float = 300,
        retain_checkpoints: Optional[int] = 3,
    ) -> None:
        # poll_wait is how long one poll waits inside the container for new events; it also
        # bounds how long a cancellation can go unnoticed while a turn emits nothing.
        if not 30 <= lease_seconds <= 3600 or not 0 < poll_wait <= 30:
            raise ValueError("Use a 30-3600 second lease and a poll wait of up to 30 seconds")
        if not math.isfinite(warm_computer_seconds) or not 0 <= warm_computer_seconds <= 3600:
            raise ValueError("Keep computers warm for between 0 and 3600 seconds")
        self.store = _SandboxStore(db, track_unconfirmed_create=provider.track_unconfirmed_create)
        self.provider, self.transfer = provider, transfer
        self.client = SandboxRuntimeClient(provider)
        self.lease_seconds, self.poll_wait, self.warm_computer_seconds = lease_seconds, poll_wait, warm_computer_seconds
        self.retain_checkpoints = _retention(retain_checkpoints)
        # Agents whose sessions this coordinator cleans up when they are deleted.
        self.agent_ids: Set[str] = set()
        # By agent id: what writes that agent's login into its computer before a turn (ainstall)
        # and saves the refreshed copy before the computer is checkpointed or removed (acollect).
        # A login is never part of a request, a checkpoint or a stored record.
        self.logins: Dict[str, Any] = {}

    @staticmethod
    def _block_create(record: Dict[str, Any]) -> None:
        record.update(
            phase="stopping",
            stop_status="ERROR",
            stop_reason="Sandbox creation is blocked; verify provider scope and reconcile any unresolved allocation",
            computer_stopped=True,
            stop_retryable=False,
        )

    async def _averified_scope(self) -> Optional[Dict[str, str]]:
        """The provider's verified account and region identity, or None when it is missing or unavailable."""
        try:
            scope = await self.provider.ascope()
        except Exception:
            # An identity-service failure must stop the turn without a queue retry.
            return None
        if (
            isinstance(scope, dict)
            and set(scope) == {"namespace", "endpoint", "organization", "target"}
            and all(isinstance(value, str) and value and "\x00" not in value for value in scope.values())
        ):
            return scope
        return None

    async def _aconfirm_removed(self, session_id: str, attempt: Dict[str, Any]) -> bool:
        """Whether the provider confirms the allocation's recorded reference is gone, destroying it if still owned."""
        try:
            owned = await self.provider.afind_owned(
                session_id,
                agent_id=attempt["agent_id"],
                generation=attempt["generation"],
                attempt_token=attempt["token"],
            )
            if owned is not None:
                if owned.provider_ref != attempt["found"] or not self._owns(owned, session_id, attempt):
                    return False
                await self.provider.adestroy(owned)
            return await self.provider.aget(attempt["found"]) is None
        except Exception as error:
            # Not evidence of absence: the record stays and the turn stops without a retry.
            log_warning(f"Could not confirm removal of a tracked sandbox ({type(error).__name__})")
            return False

    @staticmethod
    def _owns(handle: SandboxHandle, session_id: str, attempt: Dict[str, Any]) -> bool:
        return (handle.session_id, handle.agent_id, handle.generation) == (
            session_id,
            attempt["agent_id"],
            attempt["generation"],
        )

    async def _atracked_create(
        self,
        lease: SandboxLease,
        record: Dict[str, Any],
        allocation: Dict[str, Any],
        dispatch: Dict[str, Any],
    ) -> Optional[SandboxHandle]:
        """Prepare an intent, discharge a removed allocation, or dispatch once after the intent committed.

        An inherited intent remains blocked even when no resource is visible.
        The in-memory token is permission for this invocation only, not recovery
        evidence that another invocation may replay a request. Returning None
        means the pass has written its record: the caller commits it and runs
        another pass while the turn is still executing.
        """
        scope = await self._averified_scope()
        verified = scope is not None
        attempt = record["create_attempt"]
        if verified and attempt is None and not dispatch:
            token = uuid4().hex
            record["create_attempt"] = dict(
                agent_id=lease.agent_id,
                generation=record["generation"],
                epoch=lease.epoch,
                token=token,
                scope=scope,
                found=None,
            )
            dispatch["token"] = token
            return None
        if (
            verified
            and attempt is not None
            and attempt["found"] is not None
            and attempt["scope"] == scope
            and attempt["token"] != dispatch.get("token")
            and await self._aconfirm_removed(lease.session_id, attempt)
        ):
            record["create_resolution"] = dict(kind="tied_removal", token=attempt["token"], found=attempt["found"])
            return None
        eligible = (
            verified
            and attempt is not None
            and attempt["token"] == dispatch.get("token")
            and not dispatch.get("dispatched")
            and attempt["generation"] == allocation["generation"]
            and attempt["agent_id"] == allocation["agent_id"] == lease.agent_id
            and attempt["epoch"] == lease.epoch
            and attempt["scope"] == scope
            and attempt["found"] is None
        )
        if eligible:
            existing = await self.provider.afind_owned(
                lease.session_id,
                agent_id=attempt["agent_id"],
                generation=attempt["generation"],
                attempt_token=attempt["token"],
            )
            if existing is None:
                dispatch["dispatched"] = True
                try:
                    handle = await self.provider.acreate(lease.session_id, **allocation, attempt_token=attempt["token"])
                except (SandboxCreateNotSent, ValueError):
                    # Rejected before a request left this process, so the intent can be discharged as unsent.
                    dispatch["dispatched"] = False
                    raise
                if self._owns(handle, lease.session_id, attempt):
                    return handle
                # Keep the returned reference for recovery, but never bind or act on it.
                attempt["found"] = handle.provider_ref
            else:
                attempt["found"] = existing.provider_ref
        self._block_create(record)
        return None

    async def arun(
        self,
        session_id: str,
        *,
        agent_id: str,
        run_id: str,
        input: str,
        sdk: str,
        user_id: Optional[str] = None,
        agent_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        env: Optional[Mapping[str, str]] = None,
        queue_attempt: Optional[int] = None,
        execution_timeout: float = 900,
        images: Optional[Sequence[Image]] = None,
        files: Optional[Sequence[File]] = None,
        session_metadata: Optional[Dict[str, Any]] = None,
    ) -> RunOutput:
        result = None
        async for value in self.astream(
            session_id,
            agent_id=agent_id,
            run_id=run_id,
            input=input,
            sdk=sdk,
            user_id=user_id,
            agent_name=agent_name,
            config=config,
            **({"metadata": metadata} if metadata is not None else {}),
            **({"session_metadata": session_metadata} if session_metadata is not None else {}),
            env=env,
            queue_attempt=queue_attempt,
            execution_timeout=execution_timeout,
            images=images,
            files=files,
        ):
            if isinstance(value, RunOutput):
                result = value
        if result is not None:
            return result
        raise SandboxError("Coordinator ended without a committed result")

    def run(
        self,
        session_id: str,
        *,
        agent_id: str,
        run_id: str,
        input: str,
        sdk: str,
        user_id: Optional[str] = None,
        agent_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        env: Optional[Mapping[str, str]] = None,
        queue_attempt: Optional[int] = None,
        execution_timeout: float = 900,
        images: Optional[Sequence[Image]] = None,
        files: Optional[Sequence[File]] = None,
    ) -> RunOutput:
        return self.store._sync(
            self.arun,
            session_id,
            agent_id=agent_id,
            run_id=run_id,
            input=input,
            sdk=sdk,
            user_id=user_id,
            agent_name=agent_name,
            config=config,
            **({"metadata": metadata} if metadata is not None else {}),
            env=env,
            queue_attempt=queue_attempt,
            execution_timeout=execution_timeout,
            images=images,
            files=files,
        )

    async def _stop(
        self, lease: SandboxLease, *, status: str, reason: str, retryable: bool = False, unsaved: bool = False
    ) -> Dict[str, Any]:
        state = await self.store.abegin_stop(lease, status=status, reason=reason, retryable=retryable, unsaved=unsaved)
        if state.record.get("computer") is not None:
            handle = SandboxHandle(**state.record["computer"])
            login = self.logins.get(lease.agent_id)
            if login is not None:
                await login.acollect(self.provider, handle)
            # The persisted stopping phase forbids every subsequent owner from
            # restarting execution on this immutable generation.
            await self.provider.adestroy(handle)
            if await self.provider.aget(handle.provider_ref) is not None:
                raise SandboxError("Provider has not confirmed compute removal")
            await self._aconfirm_stopped(lease, handle)
        return await self.store.afinish_stop(lease)

    async def _aconfirm_stopped(self, lease: SandboxLease, handle: SandboxHandle) -> None:
        scope = await self._averified_scope() if self.provider.track_unconfirmed_create else None
        await self.store.aconfirm_stopped(lease, handle.provider_ref, scope=scope)

    async def _aterminate(
        self,
        session_id: str,
        *,
        agent_id: str,
        run_id: str,
        user_id: Optional[str],
        queue_attempt: Optional[int],
        status: str,
        reason: str,
        cancellation_stage: Optional[str] = None,
        error_cause: Optional[str] = None,
        content: Optional[str] = None,
        env: Optional[Mapping[str, str]] = None,
    ) -> Any:
        """Fence a queue terminal path and retire the run's compute before its ticket settles."""
        from agno.run.status_persist import RunPersistOutcome

        state = await self.store._aclaim_stop(
            agent_id=agent_id,
            session_id=session_id,
            user_id=user_id,
            run_id=run_id,
            queue_attempt=queue_attempt,
            status=status,
            reason=reason,
            cancellation_stage=cancellation_stage,
            error_cause=error_cause,
            content=content,
        )
        if not hasattr(state, "lease"):
            return state
        allocation: Dict[str, Any] = dict(agent_id=agent_id, generation=state.record["generation"], env=env)

        async def find_orphan(record: Dict[str, Any]) -> Dict[str, Any]:
            if (
                not self.provider.track_unconfirmed_create
                and record.get("computer") is None
                and not record.get("stopped_ref")
            ):
                orphan = await self.provider.afind(session_id, **allocation)
                if orphan is not None:
                    record.update(computer=asdict(orphan), computer_stopped=False)
            return record

        try:
            await self.store._aoperation(state.lease, find_orphan)
            committed = await self._stop(state.lease, status=status, reason=reason)
            # An earlier stop that committed a different status wins; callers reconcile from the row.
            if committed.get("status") != status:
                return RunPersistOutcome.TERMINAL_REFUSED
            return RunPersistOutcome.UPDATED
        finally:
            with suppress(SandboxLeaseLost):
                await self.store.arelinquish(state.lease)

    async def aretire_computer(self, session_id: str, *, agent_id: str, user_id: Optional[str] = None) -> bool:
        """Remove the computer a session keeps warm between turns, if it has one.

        The checkpoint stays the recovery point, so the next turn simply runs on a
        fresh generation restored from it. Returns whether a computer was removed.
        """
        computer = await self.store.arelease_warm(session_id, agent_id=agent_id, user_id=user_id)
        if computer is None:
            return False
        with suppress(SandboxError):
            await self.provider.adestroy(SandboxHandle(**computer))
        return True

    def retire_computer(self, session_id: str, *, agent_id: str, user_id: Optional[str] = None) -> bool:
        return self.store._sync(self.aretire_computer, session_id, agent_id=agent_id, user_id=user_id)

    async def asweep_warm(self) -> int:
        """Retire every warm computer whose window has ended.

        A session's next claim retires its own stale computer, but a session that never
        returns would otherwise keep a paused container forever. Only the sessions of this
        coordinator's ``agent_ids`` are swept when it is not empty: another agent on the same
        tables may use another provider, which this one cannot remove. Each release is a
        per-row compare-and-set, so replicas sweeping at the same time are safe. Returns how
        many were removed.
        """
        now = time.time()
        removed = 0

        async def retire(session_id: str, agent_id: str, user_id: Optional[str]) -> bool:
            computer = await self.store.arelease_warm(session_id, agent_id=agent_id, user_id=user_id, before=now)
            if computer is None:
                return False
            with suppress(SandboxError):
                await self.provider.adestroy(SandboxHandle(**computer))
            return True

        for session_id, agent_id, user_id in await self.store.aexpired_warm(now, sorted(self.agent_ids)):
            # Shielded so a cancelled sweep still removes a computer it released from its binding.
            if await _settled(retire(session_id, agent_id, user_id)):
                removed += 1
        return removed

    def sweep_warm(self) -> int:
        return self.store._sync(self.asweep_warm)

    async def alist_unresolved_creates(self) -> List[Dict[str, Any]]:
        """Unresolved sandbox create attempts, including those of deleted conversations."""
        return await self.store.alist_creates()

    def list_unresolved_creates(self) -> List[Dict[str, Any]]:
        return self.store._sync(self.alist_unresolved_creates)

    async def areconcile_create(self, session_id: str) -> Dict[str, Any]:
        """Resolve one create attempt only on provider evidence about the allocation it tracks.

        An empty lookup, elapsed time, a requested lifetime or a stopped status never discharges an
        attempt. The record is removed after the provider confirms its recorded reference is gone.
        A session that still has a live binding for the attempt is left to its own run.
        """

        def outcome(kind: str, reason: Optional[str] = None) -> Dict[str, Any]:
            return {"session_id": session_id, "outcome": kind, "reason": reason}

        attempt = await self.store.aget_create(session_id)
        if attempt is None:
            return outcome("none")
        if attempt["active"]:
            return outcome("unresolved", "session_active")
        scope = await self._averified_scope()
        if scope is None:
            return outcome("unresolved", "scope_unavailable")
        if scope != attempt["scope"]:
            return outcome("unresolved", "scope_mismatch")
        try:
            return await self._areconcile_verified(session_id, attempt, outcome)
        except SandboxCreateBusy as error:
            return outcome("unresolved", error.reason)

    async def _areconcile_verified(self, session_id: str, attempt: Dict[str, Any], outcome: Any) -> Dict[str, Any]:
        try:
            owned = await self.provider.afind_owned(
                session_id,
                agent_id=attempt["agent_id"],
                generation=attempt["generation"],
                attempt_token=attempt["token"],
            )
        except Exception as error:
            log_warning(f"Could not look up a tracked sandbox ({type(error).__name__})")
            return outcome("unresolved", "lookup_failed")
        recorded = False
        if owned is not None:
            if not self._owns(owned, session_id, attempt):
                return outcome("unresolved", "identity_mismatch")
            if attempt["found"] not in (None, owned.provider_ref):
                return outcome("unresolved", "reference_conflict")
            if attempt["found"] is None:
                await self.store.arecord_create_found(session_id, attempt["token"], owned.provider_ref)
                attempt["found"], recorded = owned.provider_ref, True
            try:
                await self.provider.adestroy(owned)
            except Exception as error:
                log_warning(f"Could not remove a tracked sandbox ({type(error).__name__})")
                return outcome("observed", "destroy_failed")
        if attempt["found"] is None:
            return outcome("unresolved", "no_evidence")
        try:
            gone = await self.provider.aget(attempt["found"]) is None
        except Exception as error:
            log_warning(f"Could not confirm removal of a tracked sandbox ({type(error).__name__})")
            return outcome("observed" if recorded else "unresolved", "lookup_failed")
        if not gone:
            return outcome(
                "observed" if recorded else "unresolved", "removal_not_confirmed" if owned else "reference_visible"
            )
        await self.store.aclear_create(session_id, attempt["token"], attempt["found"])
        return outcome("resolved")

    def reconcile_create(self, session_id: str) -> Dict[str, Any]:
        return self.store._sync(self.areconcile_create, session_id)

    def preserve_deleted_sessions(
        self, connection: Any, session_ids: List[str], *, user_id: Optional[str] = None
    ) -> None:
        """Inside a session delete, keep the reference of an unconfirmed create or refuse the whole delete."""
        refused = self.store.preserve_creates(connection, session_ids, sorted(self.agent_ids), user_id)
        if refused:
            ids = sorted(refused)
            raise SandboxDeletionRefused(ids, refused[ids[0]])

    def collect_deleted_sessions(self, connection: Any, session_ids: List[str]) -> List[Dict[str, Any]]:
        """Read, inside a session delete, what its cascade would otherwise orphan."""
        return self.store.leftovers(connection, session_ids, sorted(self.agent_ids))

    async def arelease_deleted_sessions(self, leftovers: List[Dict[str, Any]]) -> None:
        """Remove deleted sessions' computers and checkpoint objects; best-effort after the delete commits."""
        for leftover in leftovers:
            if leftover["computer"] is not None:
                try:
                    await self.provider.adestroy(SandboxHandle(**leftover["computer"]))
                except Exception as error:
                    log_warning(f"Could not remove a deleted session's sandbox computer: {error}")
            for reference in leftover["checkpoints"]:
                try:
                    await self.transfer.store.adelete(CheckpointRef(**reference))
                except Exception as error:
                    log_warning(f"Could not delete a deleted session's checkpoint {reference.get('sha256')}: {error}")

    def release_deleted_sessions(self, leftovers: List[Dict[str, Any]]) -> None:
        _sync(self.arelease_deleted_sessions(leftovers))

    def stream(
        self,
        session_id: str,
        *,
        agent_id: str,
        run_id: str,
        input: str,
        sdk: str,
        user_id: Optional[str] = None,
        agent_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        env: Optional[Mapping[str, str]] = None,
        queue_attempt: Optional[int] = None,
        execution_timeout: float = 900,
        images: Optional[Sequence[Image]] = None,
        files: Optional[Sequence[File]] = None,
    ) -> Iterator[Any]:
        """Synchronous ``astream``: the turn runs on its own loop in a worker thread and events
        arrive as they are produced. Stopping early detaches this caller like any disconnect."""
        if isinstance(self.store.db, AsyncPostgresDb):
            raise TypeError("Use astream with AsyncPostgresDb")
        done = object()
        items: "Queue[Any]" = Queue()

        async def pump() -> None:
            try:
                async for value in self.astream(
                    session_id,
                    agent_id=agent_id,
                    run_id=run_id,
                    input=input,
                    sdk=sdk,
                    user_id=user_id,
                    agent_name=agent_name,
                    config=config,
                    **({"metadata": metadata} if metadata is not None else {}),
                    env=env,
                    queue_attempt=queue_attempt,
                    execution_timeout=execution_timeout,
                    images=images,
                    files=files,
                ):
                    items.put(value)
            except BaseException as error:
                items.put(error)
            finally:
                items.put(done)

        worker = threading.Thread(target=lambda: asyncio.run(pump()), name="sandbox-stream", daemon=True)
        worker.start()
        try:
            while True:
                item = items.get()
                if item is done:
                    return
                if isinstance(item, BaseException):
                    raise item
                yield item
        finally:
            worker.join()

    async def _deliver_native_decisions(
        self,
        lease: Any,
        execution: Any,
        run_id: str,
        pending_requests: Dict[str, Dict[str, Any]],
        delivered: set,
    ) -> None:
        """Hand the runtime each decision a continuation recorded on the run, exactly once.

        A continuation, on any replica, writes the decision to the run row while the run is paused; the
        runtime's native execution is waiting for it. A decision is delivered only for the exact
        request it answers: the same owner and the same action digest.
        """
        from agno.agents._hitl import KEY, db_call

        row = await db_call(self.store.db, "get_run", run_id)
        metadata = (row.get("metadata") if isinstance(row, dict) else getattr(row, "metadata", None)) or {}
        decisions = (metadata.get(KEY) or {}).get("decisions") or {}
        for tool_call_id, request in pending_requests.items():
            decision = decisions.get(tool_call_id)
            if tool_call_id in delivered or not decision:
                continue
            if decision.get("digest") != request["digest"] or decision.get("owner") != request["owner"]:
                continue

            async def deliver(
                record: Dict[str, Any], tool_call_id: str = tool_call_id, decision: Dict[str, Any] = decision
            ) -> Dict[str, Any]:
                if record["execution_id"] != execution.execution_id:
                    raise SandboxError("Native execution changed")
                acknowledgement = await self.client.aresolve(execution, {"tool_call_id": tool_call_id, **decision})
                if acknowledgement.get("accepted") is not True:
                    raise SandboxError("Runtime did not acknowledge the native decision")
                return record

            await self.store._aoperation(lease, deliver)
            delivered.add(tool_call_id)

    async def astream(
        self,
        session_id: str,
        *,
        agent_id: str,
        run_id: str,
        input: str,
        sdk: str,
        user_id: Optional[str] = None,
        agent_name: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        env: Optional[Mapping[str, str]] = None,
        queue_attempt: Optional[int] = None,
        execution_timeout: float = 900,
        images: Optional[Sequence[Image]] = None,
        files: Optional[Sequence[File]] = None,
        session_metadata: Optional[Dict[str, Any]] = None,
    ) -> AsyncGenerator[Any, None]:
        """Run one turn and yield its events as they arrive, then the committed ``RunOutput`` last.

        ``session_metadata`` is stored on the session when this turn creates it, such as a team
        member's link back to its team; an existing session keeps its metadata.

        The same turn as ``arun``: the run output is yielded only once the result and recovery
        checkpoint are stored, so a consumer that sees it can rely on it. Cancelling the consumer
        detaches it; the turn keeps running and a later call with the same run id reattaches.
        """
        if not isinstance(input, str) or sdk not in ("claude", "codex", "fixture"):
            raise ValueError("Sandbox runtime requires text input and a supported SDK")
        # Validate before any allocation, including JSON serializability and limits.
        from agno.sandbox.protocol import validate_request as _validate

        request = dict(
            version=1,
            execution_id="validate",
            run_id=run_id,
            agent_id=agent_id,
            session_id=session_id,
            user_id=user_id,
            input=input,
            sdk=sdk,
            config=dict(config or {}),
            execution_timeout=execution_timeout,
        )
        if metadata is not None:
            request["metadata"] = metadata
        media = encode_media(images=images, files=files)
        if media:
            request["media"] = media
        # Validate what the client will actually send, not this fingerprint form: the start request
        # carries a 32-character execution id and the committed conversation id, which is unknown
        # before the claim, so the largest id allowed stands in for it. Fixture opt-in belongs to the
        # compute image/environment; production SDKs use the same pure request validation without
        # importing either SDK.
        probe = {**request, "execution_id": "0" * 32, "native_session_id": "0" * 256}
        _validate({**probe, "sdk": "claude" if sdk == "fixture" else sdk})
        request = json.loads(json.dumps(request, allow_nan=False))
        config = request["config"]
        metadata = request.get("metadata")
        # The client's own measurement of the start request.
        if len(json.dumps(probe, allow_nan=False).encode()) > 1024 * 1024:
            raise ValueError("Runtime request exceeds 1 MiB")
        run = RunOutput(
            run_id=run_id,
            agent_id=agent_id,
            agent_name=agent_name,
            session_id=session_id,
            user_id=user_id,
            input=RunInput(input_content=input, **decode_media(media)),
            # The user's turn stays in the history of a run that is cancelled or fails before the
            # runtime returns any messages; a completed turn's messages replace it.
            messages=[Message(role="user", content=input, created_at=int(time.time()))],
            status=RunStatus.running,
        )
        prepared = run.to_dict()
        prepared["queue_attempt"] = queue_attempt
        claim_task = asyncio.create_task(
            self.store.aclaim(
                agent_id=agent_id,
                session_id=session_id,
                user_id=user_id,
                run_id=run_id,
                owner=uuid4().hex,
                queue_attempt=queue_attempt,
                lease_seconds=self.lease_seconds,
                prepared_run=prepared,
                session_metadata=session_metadata,
            )
        )
        try:
            state = await asyncio.shield(claim_task)
        except asyncio.CancelledError:
            # Drain without forwarding further cancels: a cancelled claim can still commit its lease.
            await _drain(claim_task)
            if not claim_task.cancelled() and claim_task.exception() is None:
                await _settled(self.store.arelinquish(claim_task.result().lease))
            raise
        except SandboxRunFinished as finished:
            yield self._terminal(finished.run)
            yield RunOutput.from_dict(finished.run)
            return
        lease = state.lease
        heartbeat_error: list[BaseException] = []

        async def heartbeat() -> None:
            try:
                while True:
                    await asyncio.sleep(self.lease_seconds / 3)
                    await self.store.arenew(lease, lease_seconds=self.lease_seconds)
            except asyncio.CancelledError:
                raise
            except BaseException as error:
                heartbeat_error.append(error)

        heart = asyncio.create_task(heartbeat())
        # Set once the turn's outcome is stored, which also releases the session.
        committed: Optional[Dict[str, Any]] = None
        try:
            # Image and resource limits belong to the provider; afind refuses a generation created with others.
            def allocation_for(record: Dict[str, Any]) -> Dict[str, Any]:
                return dict(agent_id=agent_id, generation=record["generation"], env=env)

            fingerprint = hashlib.sha256(
                json.dumps({"request": request, "env": dict(env or {})}, sort_keys=True, allow_nan=False).encode()
            ).hexdigest()
            dispatch: Dict[str, Any] = {}

            async def provision_pass(record: Dict[str, Any]) -> Dict[str, Any]:
                from agno.run.cancel import ais_cancelled

                allocation = allocation_for(record)
                if await ais_cancelled(run_id):
                    if record["phase"] == "stopping":
                        # A stop is already recorded; cleanup finishes it with its own status and reason.
                        return record
                    if (
                        not self.provider.track_unconfirmed_create
                        and record.get("computer") is None
                        and record["phase"] == "executing"
                    ):
                        orphan = await self.provider.afind(session_id, **allocation)
                        if orphan is not None:
                            record["computer"] = asdict(orphan)
                    record.update(
                        phase="stopping",
                        stop_unsaved=False,
                        stop_status="CANCELLED",
                        stop_reason="Run cancelled",
                        computer_stopped=record.get("computer") is None,
                    )
                    return record
                # Checked before any early return: a retry must not finalize a staged result
                # under a different SDK or configuration.
                if record.get("request_hash") not in (None, fingerprint):
                    raise SandboxError("Active run configuration changed; reconnect with the original configuration")
                if record["phase"] != "executing":
                    return record
                record["request_hash"] = fingerprint
                # Keep caller metadata on the service side. Runtime output cannot replace it,
                # and caller values cannot control execution status or recovery decisions.
                record["run_metadata"] = {
                    key: value
                    for key, value in (metadata or {}).items()
                    if key not in ("sandbox", "warnings", "attempts", "retryable", "error_type")
                }
                native = record.get("native") or {}
                if native and NATIVE_SESSION_KEYS[sdk] not in native:
                    # Starting the other SDK fresh would fork the conversation.
                    held = ", ".join(sorted(name for name, key in NATIVE_SESSION_KEYS.items() if key in native))
                    record.update(
                        phase="stopping",
                        stop_unsaved=False,
                        stop_status="ERROR",
                        stop_reason=f"This session's conversation belongs to {held}; it cannot continue with {sdk}",
                        computer_stopped=record.get("computer") is None,
                    )
                    return record
                if record.get("computer") is not None and record.get("restoring") is not None:
                    # An earlier owner bound this computer but never confirmed its restore, and may still be
                    # writing into it: replace it on a fresh generation, never execute on uncertain files.
                    await self.provider.adestroy(SandboxHandle(**record["computer"]))
                    record.update(generation=record["generation"] + 1, computer=None, restoring=None)
                    allocation = allocation_for(record)
                if record.get("computer") is not None and record.get("warm_until") is None:
                    # A retry reattaches to this turn's computer. If its host is gone, replace it from the
                    # checkpoint in this attempt: the turn reruns either way, and the queue budgets reruns.
                    handle = SandboxHandle(**record["computer"])
                    current = await self.provider.aget(handle.provider_ref)
                    # A native approval turn is never replayed: its pending requests belong to the lost execution.
                    if (current is not None and current.state == "running") or config.get("_native_hitl", False):
                        return record
                    await self.provider.adestroy(handle)
                    if await self.provider.aget(handle.provider_ref) is not None:
                        raise SandboxError("Provider has not confirmed compute removal")
                    record.update(generation=record["generation"] + 1, computer=None, execution_id=uuid4().hex)
                    allocation = allocation_for(record)
                elif record.get("computer") is not None:
                    # The last turn left its computer warm. Resume it if it is still there, inside
                    # its window and the same computer; otherwise retire it and take the cold path
                    # on a fresh generation.
                    resumed = await self._aresume_warm(record, allocation, execution_timeout)
                    if resumed is not None:
                        record.update(computer=asdict(resumed), warm_until=None, resumed=True)
                        return record
                    record.update(generation=record["generation"] + 1, computer=None, warm_until=None)
                    allocation = allocation_for(record)
                # No SDK execution can start before this binding commits. An
                # unbound allocation is a crashed provisioning attempt: replace
                # it before retrying restore, never restore over uncertain files.
                if self.provider.track_unconfirmed_create:
                    tracked_handle = await self._atracked_create(lease, record, allocation, dispatch)
                    if tracked_handle is None:
                        return record
                    handle = tracked_handle
                else:
                    orphan = await self.provider.afind(session_id, for_create=True, **allocation)
                    if orphan is not None:
                        await self.provider.adestroy(orphan)
                    handle = await self.provider.acreate(session_id, **allocation)
                # The restore runs once this binding commits, outside the row locks, since moving a
                # checkpoint can take minutes; nothing executes on the computer until it is confirmed.
                record.update(
                    computer=asdict(handle),
                    computer_since=time.time(),
                    resumed=False,
                    restoring=record.get("checkpoint"),
                )
                if self.provider.track_unconfirmed_create:
                    record["create_resolution"] = dict(kind="bound", token=dispatch["token"], found=handle.provider_ref)
                return record

            async def provision(record: Dict[str, Any]) -> Dict[str, Any]:
                attempt = record.get("create_attempt")
                own = attempt is not None and attempt["token"] == dispatch.get("token") and attempt["found"] is None
                if not self.provider.track_unconfirmed_create or not own:
                    return await provision_pass(record)
                before = deepcopy(record)
                try:
                    result = await provision_pass(record)
                except Exception as error:
                    if dispatch.get("dispatched"):
                        raise
                    # Defer the error until the resolution below has committed.
                    dispatch["error"], result = error, before
                observed = (result.get("create_attempt") or {}).get("found") is not None
                if not dispatch.get("dispatched") and result.get("computer") is None and not observed:
                    # Only this invocation holds the token it wrote, and it never entered the create call.
                    result["create_resolution"] = dict(kind="unsent", token=dispatch["token"])
                return result

            try:
                state = await self.store._aoperation(lease, provision)
                # Each pass is one committed durable step (discharge of a removed allocation, new
                # intent, dispatch), with one spare. Never enter the next pass after an ambiguous
                # or failed commit.
                for _ in range(4):
                    if (
                        not self.provider.track_unconfirmed_create
                        or state.record["phase"] != "executing"
                        or state.record.get("computer") is not None
                    ):
                        break
                    state = await self.store._aoperation(lease, provision)
                    if "error" in dispatch:
                        raise dispatch["error"]
                else:
                    raise SandboxError("Sandbox creation did not reach dispatch or a block")
                if "error" in dispatch:
                    raise dispatch["error"]
            except ValueError as error:
                committed = await self._retire_invalid(lease, error)
                yield self._terminal(committed)
                yield RunOutput.from_dict(committed)
                return
            if state.record["phase"] == "executing" and state.record.get("restoring") is not None:
                state = await self._arestore(lease, state)
            if state.record["phase"] == "stopping":
                committed = await self._stop(
                    lease, status=state.record["stop_status"], reason=state.record["stop_reason"]
                )
            else:
                if state.record["phase"] == "executing":
                    handle = SandboxHandle(**state.record["computer"])
                    current = await self.provider.aget(handle.provider_ref)
                    if current is None or current.state != "running":
                        committed = await self._stop(
                            lease,
                            status="ERROR",
                            reason="Sandbox execution computer was lost; recover from the previous completed turn",
                            retryable=not config.get("_native_hitl", False),
                        )
                        yield self._terminal(committed)
                        yield RunOutput.from_dict(committed)
                        return
                    execution = RuntimeExecution(handle, state.record["execution_id"], run_id)
                    try:
                        login = self.logins.get(agent_id)
                        if login is not None:
                            await login.ainstall(self.provider, handle)
                        # Identical execution identity/request reconciles a lost start acknowledgement.
                        await self.client.astart(
                            handle,
                            execution_id=execution.execution_id,
                            run_id=run_id,
                            sdk=sdk,
                            input=input,
                            user_id=user_id,
                            config=config,
                            execution_timeout=execution_timeout,
                            media=media,
                            **({"metadata": metadata} if metadata is not None else {}),
                            # The conversation the restored checkpoint must hold; None on a session's first turn.
                            native_session_id=(state.record.get("native") or {}).get(NATIVE_SESSION_KEYS[sdk]),
                        )
                    except ValueError as error:
                        committed = await self._retire_invalid(lease, error)
                        yield self._terminal(committed)
                        yield RunOutput.from_dict(committed)
                        return
                    cursor = 0
                    # The runtime's native permission requests waiting for a decision, by tool call id.
                    pending_requests: Dict[str, Dict[str, Any]] = {}
                    delivered: set[str] = set()
                    while True:
                        if heartbeat_error:
                            raise heartbeat_error[0]
                        from agno.run.cancel import ais_cancelled

                        if await ais_cancelled(run_id):
                            committed = await self._stop(lease, status="CANCELLED", reason="Run cancelled")
                            yield self._terminal(committed)
                            yield RunOutput.from_dict(committed)
                            return
                        if any(key not in delivered for key in pending_requests):
                            await self._deliver_native_decisions(lease, execution, run_id, pending_requests, delivered)
                        page = await self.client.apoll(
                            execution,
                            cursor=cursor,
                            wait=min(self.poll_wait, 1.0) if pending_requests else self.poll_wait,
                        )
                        cursor = page.cursor
                        # One lease check per page, before its events are published; the heartbeat
                        # keeps the lease alive. A resumed caller may receive provisional events
                        # again; queue/event transport supplies its own attempt fencing.
                        await self.store.aget(lease)
                        for event in page.events:
                            if event.get("event") == "RunPaused" and event.get("external_agent_request"):
                                await self.store._anative_hitl_event(lease, event)
                                request = event["external_agent_request"]
                                pending_requests[request["tool_call_id"]] = request
                            elif event.get("event") == "RunContinued" and event.get("external_agent_request_id"):
                                await self.store._anative_hitl_event(lease, event)
                                pending_requests.pop(event["external_agent_request_id"], None)
                            yield run_output_event_from_dict(event)
                        if page.result is not None:
                            if page.result["type"] != "execution_finished":
                                committed = await self._stop(
                                    lease,
                                    status="ERROR",
                                    reason=str(page.result.get("error", "Runtime outcome is unknown"))[:8192],
                                    # Any other failure may have run tools with side effects; never replay it.
                                    retryable=page.result.get("reason")
                                    in ("native_state_missing", "repository_preparation_failed"),
                                )
                                yield self._terminal(committed)
                                yield RunOutput.from_dict(committed)
                                return
                            state = await self.store.astage_result(lease, page.result)
                            break
                result = state.record["result"]["run"]
                native_id = (state.record["result"]["session"].get("session_data") or {}).get(NATIVE_SESSION_KEYS[sdk])
                native_failed = any(
                    isinstance(warning, dict) and warning.get("type") == "transcript_persistence_failed"
                    for warning in (result.get("metadata") or {}).get("warnings", [])
                )
                if native_failed:
                    committed = await self._stop(
                        lease,
                        status="ERROR",
                        reason="Native transcript persistence failed; cannot publish recoverable completion",
                    )
                elif result["status"] == "COMPLETED" and not native_id:
                    # Publishing it would leave the next turn no conversation to require.
                    committed = await self._stop(
                        lease,
                        status="ERROR",
                        reason="Completed turn reported no native conversation; cannot publish recoverable completion",
                    )
                elif state.record["result"]["run"]["status"] != "COMPLETED":
                    result = state.record["result"]["run"]
                    reason = str(result.get("content", "Execution failed"))
                    # The runtime adds this when the kernel killed processes for memory during the turn.
                    note = state.record["result"].get("memory_note")
                    if isinstance(note, str) and note:
                        reason = f"{reason.rstrip('. ')}. {note}"
                    committed = await self._stop(
                        lease,
                        status=result["status"],
                        reason=reason[:8192],
                        retryable=not config.get("_native_hitl", False)
                        and (result.get("metadata") or {}).get("retryable") is not False,
                    )
                else:
                    committed = await self._finalize(lease)
            yield self._terminal(committed)
            yield RunOutput.from_dict(committed)
        except Exception as error:
            from agno.exceptions import RunCancelledException
            from agno.run.cancel import ais_cancelled

            # A cancel issued elsewhere, by the cancel endpoint or another replica, fences this
            # lease and retires this computer, so this attempt fails with a lost lease or a dead
            # transport. Report the cancellation the caller asked for rather than the failure it
            # caused, so the queue settles its ticket as cancelled instead of failed. Another
            # replica's cancel intent may never reach this process, so the binding decides too.
            if not isinstance(error, RunCancelledException):
                cancelled = await ais_cancelled(run_id)
                if not cancelled:
                    with suppress(Exception):
                        cancelled = await self.store.acancelled_elsewhere(session_id, run_id)
                if cancelled:
                    raise RunCancelledException("Run cancelled elsewhere") from error
            raise
        except asyncio.CancelledError:
            from agno.run.cancel import ais_cancelled
            from agno.run.concurrency import get_worker_ownership

            owner = get_worker_ownership(run_id)
            cause = owner.cancellation_cause if owner is not None else None
            if cause in ("user_cancel", "timeout") or await ais_cancelled(run_id):
                with suppress(SandboxLeaseLost):
                    await self._stop(
                        lease,
                        status="ERROR" if cause == "timeout" else "CANCELLED",
                        reason="Run timed out" if cause == "timeout" else "Run cancelled",
                        retryable=cause == "timeout" and not config.get("_native_hitl", False),
                    )
            # Shutdown/disconnect alone detaches; the queue's next attempt uses
            # this generation's execution journal instead of rerunning tools.
            raise
        finally:
            heart.cancel()
            with suppress(asyncio.CancelledError):
                await heart
            if committed is None:
                # The caller is leaving a turn that is still running: detach, keep execution going.
                # Shielded so a further cancel cannot abort the release and leave the lease to run out.
                with suppress(SandboxLeaseLost):
                    await _settled(self.store.arelinquish(lease))
            else:
                await self._aprune_checkpoints(session_id)

    async def _aprune_checkpoints(self, session_id: str) -> None:
        """Delete the checkpoints retention retired; best-effort, a later turn retries what is left."""
        try:
            deleted = []
            for reference in await self.store.aretired_checkpoints(session_id):
                try:
                    await self.transfer.store.adelete(CheckpointRef(**reference))
                except Exception as error:
                    log_warning(f"Could not delete retired sandbox checkpoint {reference.get('sha256')}: {error}")
                    continue
                deleted.append(reference)
            if deleted:
                await self.store.aforget_checkpoints(session_id, deleted)
        except Exception as error:
            log_warning(f"Sandbox checkpoint retention for session {session_id} failed: {error}")

    async def _arestore(self, lease: SandboxLease, state: SandboxState) -> SandboxState:
        """Restore the committed checkpoint into the computer just bound, then confirm it under the lease."""
        computer, reference = state.record["computer"], state.record["restoring"]
        handle = SandboxHandle(**computer)
        try:
            # No row lock is held while the files move. A newer owner that finds the restore unconfirmed
            # replaces the computer, so this owner's late writes land on compute nothing will run.
            restored = await self.transfer.arestore(handle, CheckpointRef(**reference))
            if restored.get("binding") != state.record.get("checkpoint_identity"):
                raise SandboxError("Checkpoint manifest does not match committed session identity")
        except CheckpointObjectNotFound:

            async def missing(record: Dict[str, Any]) -> Dict[str, Any]:
                # No retry can bring the object back; stop the turn instead of failing every attempt.
                record.update(
                    phase="stopping",
                    stop_unsaved=False,
                    stop_status="ERROR",
                    stop_reason=_CHECKPOINT_MISSING,
                    restoring=None,
                )
                return record

            return await self.store._aoperation(lease, missing)
        except BaseException:

            async def unbind(record: Dict[str, Any]) -> Dict[str, Any]:
                # A partially restored computer must never run a turn; the next attempt creates a fresh one
                # on a fresh generation, since a provider may refuse to recreate a generation it destroyed.
                if record.get("computer") == computer:
                    await self.provider.adestroy(handle)
                    record.update(generation=record["generation"] + 1, computer=None, restoring=None)
                return record

            with suppress(Exception):
                await self.store._aoperation(lease, unbind)
            raise

        async def confirm(record: Dict[str, Any]) -> Dict[str, Any]:
            if record.get("computer") != computer or record.get("restoring") != reference:
                raise SandboxLeaseLost("Another owner replaced this computer during its restore")
            record["restoring"] = None
            return record

        return await self.store._aoperation(lease, confirm)

    async def _retire_invalid(self, lease: SandboxLease, error: ValueError) -> Dict[str, Any]:
        # A request the runtime can never accept was only caught after the claim, before anything
        # executed. Retire the turn so the session is released: propagating would leave the run
        # bound to it, and every retry would fail the same way. Provider and transport failures
        # still propagate, since a retry of the same run reconciles them.
        return await self._stop(lease, status="ERROR", reason=str(error)[:8192] or "Invalid runtime request")

    async def _aresume_warm(
        self, record: Dict[str, Any], allocation: Dict[str, Any], execution_timeout: float
    ) -> Optional[SandboxHandle]:
        """The last turn's warm computer, resumed and running; None once it has been retired."""
        kept = SandboxHandle(**record["computer"])
        usable = time.time() < float(record["warm_until"])
        lifetime = getattr(self.provider, "lifetime", None)
        if usable and isinstance(lifetime, (int, float)):
            # A provider that ends computers at a fixed lifetime must still have room for this turn.
            usable = time.time() - float(record.get("computer_since") or 0) + execution_timeout + 120 < lifetime
        found: Optional[SandboxHandle] = None
        if usable:
            try:
                found = await self.provider.afind(kept.session_id, **allocation)
            except (SandboxError, NotImplementedError):
                # A provider that cannot look a computer up cannot vouch for the one it parked idle.
                found = None
        if found is not None and found.name == kept.name:
            try:
                if found.state == "paused":
                    found = await self.provider.aresume(found)
                if found.state == "running":
                    return found
            except SandboxError:
                pass
        # Gone, expired, changed or not resumable: nothing of it may stay behind.
        with suppress(Exception):
            await self.provider.adestroy(kept)
        return None

    async def _akeep_warm(self, handle: SandboxHandle) -> bool:
        """Park the computer for the next turn: paused where the provider can, idle otherwise."""
        try:
            await self.provider.apause(handle)
        except NotImplementedError:
            return True
        except SandboxError:
            return False
        return True

    async def _arunning(self, lease: SandboxLease, handle: SandboxHandle) -> Optional[SandboxHandle]:
        """The finished turn's computer once it is running again; None when it is gone."""
        deadline = asyncio.get_running_loop().time() + _CAPTURE_PAUSE_SECONDS
        while True:
            current = await self.provider.aget(handle.provider_ref)
            # One lease check per look: an owner that lost the turn must not resume a computer the new owner parked.
            await self.store.aget(lease)
            if current is None or current.state not in ("running", "paused"):
                return None
            if current.state == "running":
                return current
            # Another owner's capture pauses the computer while it copies files: wait for it to release
            # the computer, and resume it once the pause outlives any capture, since its owner died holding it.
            if asyncio.get_running_loop().time() >= deadline:
                try:
                    return await self.provider.aresume(current)
                except (NotImplementedError, SandboxError):
                    return None
            await asyncio.sleep(1)

    async def _finalize(self, lease: SandboxLease) -> Dict[str, Any]:
        state = await self.store.aget(lease)
        record = state.record
        if record["phase"] != "finalizing":
            raise SandboxError("Only retained execution output can be finalized")
        if record.get("staged_checkpoint") is None:
            handle = await self._arunning(lease, SandboxHandle(**record["computer"]))
            if handle is None:
                return await self._stop(
                    lease,
                    status="ERROR",
                    reason="Completed execution lost compute before checkpointing; model execution will not be repeated",
                )
            identity = dict(
                agent_id=lease.agent_id,
                session_id=lease.session_id,
                user_id=lease.user_id,
                incarnation=record["incarnation"],
                run_id=lease.run_id,
                execution_id=record["execution_id"],
                generation=record["generation"],
            )
            login = self.logins.get(lease.agent_id)
            if login is not None:
                await login.acollect(self.provider, handle)
            # A digest, not the result: the manifest is capped at the runtime's own result limit.
            digest = hashlib.sha256(
                json.dumps(record["result"], sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            ).hexdigest()
            # Outside the row locks: archiving and uploading a large workspace can take minutes.
            try:
                reference = await self.transfer.acapture(handle, state={"binding": identity, "result_sha256": digest})
            except CheckpointContentError as error:
                # Capturing the same files again fails the same way; a retry would only keep the session busy.
                # The turn itself completed, so its answer is published with the reason its files were not
                # saved, and the session continues from the previous checkpoint.
                return await self._stop(lease, status="ERROR", reason=str(error)[:8192], unsaved=True)
            await self.transfer.store.averify(reference)
            state = await self.store.astage_checkpoint(lease, reference, identity=identity)
        await self.transfer.store.averify(CheckpointRef(**state.record["staged_checkpoint"]))
        handle = SandboxHandle(**state.record["computer"]) if state.record.get("computer") is not None else None
        keep_until: Optional[float] = None
        if handle is not None and self.warm_computer_seconds > 0 and await self._akeep_warm(handle):
            keep_until = time.time() + self.warm_computer_seconds
        elif handle is not None:
            await self.provider.adestroy(handle)
            if await self.provider.aget(handle.provider_ref) is not None:
                raise SandboxError("Provider has not confirmed compute removal")
            await self._aconfirm_stopped(lease, handle)
        try:
            return await self.store.acommit(
                lease, keep_computer_until=keep_until, retain_checkpoints=self.retain_checkpoints
            )
        except SandboxRunFinished as finished:
            # Another writer finished the run; the commit already released the session and kept
            # the previous checkpoint, so the stored outcome is the result.
            if keep_until is not None and handle is not None:
                with suppress(Exception):
                    await self.provider.adestroy(handle)
            return finished.run

    @staticmethod
    def _terminal(run: Dict[str, Any]) -> Any:
        fields: Dict[str, Any] = {key: run.get(key) for key in ("run_id", "agent_id", "session_id", "content")}
        if run["status"] == "COMPLETED":
            output = RunOutput.from_dict(deepcopy(run))
            return RunCompletedEvent(**fields, content_type=output.content_type, metrics=output.metrics)
        if run["status"] == "CANCELLED":
            fields.pop("content")
            return RunCancelledEvent(**fields, reason="Run cancelled")
        return RunErrorEvent(**fields)
