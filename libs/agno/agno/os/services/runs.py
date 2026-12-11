"""Run-lifecycle operations (continue, cancel) shared by REST and MCP surfaces.

The continue payloads mirror what the surfaces hand the client when a run
pauses: agents/teams ship ``RunRequirement`` dicts, workflows ship
``StepRequirement`` dicts. The client resolves them (confirmation, input,
selection) and passes them back verbatim.
"""

import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Tuple, Union
from weakref import WeakValueDictionary

from agno.agent.agent import Agent
from agno.agents.base import BaseExternalAgent
from agno.remote.base import BaseRemote
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.team.team import Team
from agno.workflow.workflow import Workflow

AnyRunOutput = Union[RunOutput, TeamRunOutput, WorkflowRunOutput]


class RunAlreadyContinued(Exception):
    """The paused run was already continued, or has moved on to another pause, by another caller."""


class RemoteContinuationUnsupported(Exception):
    """Raised when continue is attempted on a remote component over a surface that
    cannot forward HITL requirements to it (mirrors the REST 400 guard)."""


def parse_run_requirements(requirements: Optional[List[Dict[str, Any]]]) -> Optional[List[RunRequirement]]:
    if not requirements:
        return None
    return [RunRequirement.from_dict(req) if isinstance(req, dict) else req for req in requirements]


def parse_step_requirements(requirements: Optional[List[Dict[str, Any]]]) -> Optional[List[Any]]:
    from agno.workflow.types import StepRequirement

    if not requirements:
        return None
    return [StepRequirement.from_dict(req) if isinstance(req, dict) else req for req in requirements]


# Per-run locks for agents whose database cannot claim a run atomically. They hold within one process
# only; a run's lock is dropped once nothing holds or waits on it.
_unclaimable_run_locks: "WeakValueDictionary[str, asyncio.Lock]" = WeakValueDictionary()


def _unclaimable_run_lock(run_id: str) -> asyncio.Lock:
    lock = _unclaimable_run_locks.get(run_id)
    if lock is None:
        lock = _unclaimable_run_locks[run_id] = asyncio.Lock()
    return lock


def _claims_atomically(component: Any) -> bool:
    return isinstance(component, Agent) and callable(getattr(component.db, "update_run_if_matches", None))


async def read_paused_run(
    agent: Any, run_id: str, session_id: Optional[str], user_id: Optional[str]
) -> Tuple[Any, Optional[Dict[str, Any]]]:
    """The stored run, and its stored data when the database can claim it atomically (else None)."""
    from agno.agents._hitl import db_call
    from agno.db.utils import deserialize_run

    if not _claims_atomically(agent):
        return await agent.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id), None
    row = await db_call(agent.db, "get_run", run_id, deserialize=False)
    data = row.get("run_data") if isinstance(row, dict) else None
    if not isinstance(data, dict) or data.get("session_id") != session_id:
        return None, None
    # Deserialize a copy: it can rewrite the dict, and the claim compares against the stored values
    return deserialize_run(row.get("run_type"), deepcopy(data)), data


async def _move_paused_run(agent: Any, data: Dict[str, Any], user_id: Optional[str], to: str, frm: str) -> bool:
    """Move the stored run from status ``frm`` to ``to`` in one atomic write, only while it holds ``data``'s requirements."""
    from agno.agents._hitl import db_call

    expected = {"status": frm, "requirements": data.get("requirements")}
    return bool(
        await db_call(agent.db, "update_run_if_matches", data["run_id"], data["session_id"], expected, {"status": to}, user_id=user_id)
    )


def _answered_ids(requirements: Optional[List[Any]]) -> set:
    return {req.get("id") if isinstance(req, dict) else getattr(req, "id", None) for req in requirements or []} - {None}


def _stored_open_ids(data: Dict[str, Any]) -> set:
    """The ids of the requirements a stored paused run still waits on."""
    open_ids = set()
    for raw in data.get("requirements") or []:
        try:
            requirement = RunRequirement.from_dict(raw) if isinstance(raw, dict) else raw
        except Exception:
            continue
        if not requirement.is_resolved():
            open_ids.add(requirement.id)
    return open_ids


def _answers_this_pause(requirements: Optional[List[Any]], open_ids: set) -> bool:
    """False when the caller resolves requirements, but none of them is one this pause waits on.

    A replay of an earlier pause's answer names that pause's requirements: claiming a newer pause
    with it would resolve the newer pause's requirements without anyone having answered them.
    """
    answered = _answered_ids(requirements)
    return not answered or bool(answered & open_ids)


# Hand-backs that outlive a cancelled call, kept referenced until they finish
_pending_hand_backs: set = set()


async def _claim_paused(agent: Any, data: Dict[str, Any], user_id: Optional[str]) -> bool:
    """Claim the stored paused run; a cancellation cannot separate the caller from the claim's result.

    The write can commit while the caller is cancelled. The claim runs as its own task, so on
    cancellation its result is still read: a claim this call won is handed back, and one another
    worker won is left alone (handing back would undo theirs, which looks the same in storage).
    """
    paused, running = RunStatus.paused.value, RunStatus.running.value
    claim = asyncio.ensure_future(_move_paused_run(agent, data, user_id, to=running, frm=paused))
    try:
        return await asyncio.shield(claim)
    except asyncio.CancelledError:

        async def hand_back_if_won() -> None:
            if await claim:
                await _move_paused_run(agent, data, user_id, to=paused, frm=running)

        hand_back = asyncio.ensure_future(hand_back_if_won())
        _pending_hand_backs.add(hand_back)
        hand_back.add_done_callback(_pending_hand_backs.discard)
        raise


@asynccontextmanager
async def _claimed(
    component: Any,
    run_id: str,
    session_id: Optional[str],
    user_id: Optional[str],
    requirements: Optional[List[Dict[str, Any]]],
    expected: Optional[Dict[str, Any]],
    answering: bool,
    on_claimed: Optional[Callable[[], None]] = None,
) -> AsyncIterator[None]:
    """Hold an agent's paused run for this caller while it is continued, so it is continued once.

    On a database that can claim atomically (Postgres, SQLite), the run moves from PAUSED to RUNNING
    in one write, across every worker; ``expected`` binds the claim to the pause the caller read.
    Other databases take a per-run lock, which holds within one process only. Either way, requirements
    that name none of the current pause's open requirements are refused, so a replayed answer to an
    earlier pause cannot consume a newer one; an ``answering`` caller is also refused once the run has
    left its pause. Raises ``RunAlreadyContinued`` when another caller got there first.
    """
    from agno.db.utils import canonical_run_status

    if not isinstance(component, Agent):
        yield
        return
    paused, running = RunStatus.paused.value, RunStatus.running.value
    if _claims_atomically(component):
        data = expected
        if data is None:
            _, data = await read_paused_run(component, run_id, session_id, user_id)
        status = canonical_run_status(data.get("status")) if data is not None else None
        if status == running:
            raise RunAlreadyContinued(f"Run {run_id} is already being continued.")
        # A run that is not paused has no pause to claim, and continues as it always has
        if status != paused or data is None:
            if on_claimed is not None:
                on_claimed()
            yield
            return
        if not _answers_this_pause(requirements, _stored_open_ids(data)):
            raise RunAlreadyContinued(f"Run {run_id} is no longer paused on these requirements.")
        if not await _claim_paused(component, data, user_id):
            raise RunAlreadyContinued(f"Run {run_id} is already being continued.")
        if on_claimed is not None:
            on_claimed()
        try:
            yield
        except (Exception, asyncio.CancelledError):
            # Hand the run back if it never started, so it can still be continued. A cancellation counts
            # too, and the write is shielded from it; it applies only while the row is as claimed, so a
            # continuation that already saved its progress is never rolled back.
            await asyncio.shield(_move_paused_run(component, data, user_id, to=paused, frm=running))
            raise
        return
    async with _unclaimable_run_lock(run_id):
        stored = await component.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)
        if stored is not None and stored.status == RunStatus.paused:
            open_ids = {req.id for req in stored.active_requirements}
            if not _answers_this_pause(requirements, open_ids):
                raise RunAlreadyContinued(f"Run {run_id} is no longer paused on these requirements.")
        elif answering and stored is not None and _answered_ids(requirements):
            # An answer to a pause the run has already left
            raise RunAlreadyContinued(f"Run {run_id} is no longer paused on these requirements.")
        if on_claimed is not None:
            on_claimed()
        yield


async def continue_paused_run(
    component: Union[Agent, Team, Workflow],
    *,
    run_id: str,
    session_id: Optional[str],
    user_id: Optional[str] = None,
    requirements: Optional[List[Dict[str, Any]]] = None,
    expected: Optional[Dict[str, Any]] = None,
    answering: bool = False,
    on_claimed: Optional[Callable[[], None]] = None,
) -> AnyRunOutput:
    """Resume a paused run on any local component with the client's resolved requirements.

    Remote components are rejected: resolved HITL requirements cannot be forwarded to a
    downstream OS over this service (remote HITL forwarding is deferred), so failing
    clearly beats the opaque downstream error that a forward would raise. This is a
    deliberate restriction of the MCP/A2A path, not REST parity -- the REST agent/team
    continue routes do forward a bare resume to a remote proxy; matching that here is
    future work.

    ``stream=False`` is pinned: run-option resolution is call-site > component.stream >
    False, so a component configured with ``stream=True`` would otherwise return an
    async iterator instead of the final run output.

    An agent's paused run is claimed first (see ``_claimed``), so every caller of this service
    continues it once; ``expected`` is the stored run the caller read, to bind the claim to that
    pause, and ``answering`` marks a caller answering that pause's questions. ``on_claimed`` is
    called once the run is this caller's, before it is continued. Raises
    ``RunAlreadyContinued`` when another caller continued it first.
    """
    if isinstance(component, BaseRemote):
        raise RemoteContinuationUnsupported(
            "Continuing paused runs on remote components is not supported over this interface."
        )
    # Inline-door admission gate: a paused/queued/running durable ticket OWNS
    # this run's continuation, and that holds for EVERY public interface -
    # this service backs the MCP continue_run tool, which must not execute a
    # ticketed run inline while an HTTP durable continue CASes the ticket
    # (the cross-door double-execution race). 409/503 HTTPException raises.
    from agno.os.job_queue import (
        acontinue_after_failure,
        araise_if_ticket_owns_continue,
        await_continued_leg,
        get_active_queue_worker,
    )

    component_type = (
        "workflow" if isinstance(component, Workflow) else ("team" if isinstance(component, Team) else "agent")
    )
    if not isinstance(component, Workflow) and not requirements:
        # A run that rode the queue and stopped mid-flight is continued by a worker, on its ticket.
        accepted = await acontinue_after_failure(
            get_active_queue_worker(),
            component,
            component_type,
            getattr(component, "id", None),
            run_id,
            session_id,
            user_id,
            {"continue_from": "end", "kwargs": {}},
        )
        if accepted is not None:
            left_queue = await await_continued_leg(get_active_queue_worker(), component, run_id, session_id, user_id)
            continued = await component.aget_run_output(run_id, session_id=session_id, user_id=user_id)
            if continued is None:
                raise ValueError(f"Run {run_id} not found")
            if not left_queue:
                # No worker has started the leg: the row still holds the failed attempt's words.
                continued.status = RunStatus.pending
                continued.content = "The continue of this run is queued and has not started. Read the run again later."
            return continued
    await araise_if_ticket_owns_continue(
        get_active_queue_worker(), run_id, component_type=component_type, component_id=getattr(component, "id", None)
    )
    result: AnyRunOutput
    if isinstance(component, Workflow):
        from agno.run.authorization import current_authorization, require_task_authority

        # The tool-level check covers only steps that call a tool, so a run that a Company Task
        # started is refused here, as on the REST and WebSocket continue doors.
        stored = await component.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)
        require_task_authority(getattr(stored, "metadata", None), current_authorization())
        result = await component.acontinue_run(
            run_id=run_id,
            session_id=session_id,
            step_requirements=parse_step_requirements(requirements),
            stream=False,
        )
    else:
        async with _claimed(component, run_id, session_id, user_id, requirements, expected, answering, on_claimed):
            result = await component.acontinue_run(  # type: ignore[misc]
                run_id=run_id,
                session_id=session_id,
                user_id=user_id,
                requirements=parse_run_requirements(requirements),
                stream=False,
            )
    # Status-only stream sync (parity with the REST non-stream continue
    # door): a formerly-queued/streamed run's stream view must stop saying
    # PAUSED once the continue settles - otherwise every later /resume
    # replays the stale paused snapshot, and on Redis the pausing replica's
    # TTL refresher keeps those keys alive indefinitely. only_if_tracked
    # leaves never-streamed runs alone; a re-paused continue re-parks the
    # stream as PAUSED.
    from agno.os.utils import acomplete_continue_stream

    await acomplete_continue_stream(
        component,
        run_id,
        session_id,
        only_if_tracked=True,
        final_status=getattr(result, "status", None),
    )
    return result


async def cancel_component_run(
    component: Union[Agent, BaseExternalAgent, Team, Workflow], run_id: str, auth_token: Optional[str] = None
) -> None:
    """Request cancellation of ``run_id`` on the component that owns it.

    Local agent/team/workflow cancellation all delegate to one process-global
    cancellation manager that records an intent even for a not-yet-registered run, so
    it always succeeds -- ownership is enforced by the caller before we get here
    (mirroring the REST cancel endpoints), which is also what keeps a bogus id from
    leaking an entry. (Its False return means "intent stored for an unregistered run",
    which is cancel-before-start, not failure.) Remote components forward the cancel
    over HTTP and return False when the call fails; that must surface, not read as
    success.
    """
    if isinstance(component, BaseRemote):
        # A remote component's run lives on the downstream OS -- nothing of it can be
        # in the local queue, so the local tombstone below must not fire: keyed on
        # run_id alone, it would tombstone an unrelated LOCAL run whose id the caller
        # passed. The downstream OS tombstones its own queue. The caller's token is
        # forwarded (as the run path does) so a protected downstream accepts the call.
        cancelled = await component.acancel_run(run_id=run_id, auth_token=auth_token)
        if cancelled is False:
            raise Exception(f"Cancellation of run {run_id} could not be delivered to the remote component.")
        return
    # Tombstone a still-queued durable ticket first (parity with the REST
    # cancel routes): intent alone does not stop a job no task is executing
    # yet - without this, a worker claims the waiting ticket, starts the leg,
    # and the leg only dies at its first cancellation checkpoint, burning an
    # attempt and stamping a spurious execution start on the run row.
    # acancel_queued is a no-op for unticketed or already-executing runs.
    from agno.os.job_queue import get_active_queue_worker

    queue_worker = get_active_queue_worker()
    if queue_worker is not None:
        await queue_worker.acancel_queued(run_id)
    await component.acancel_run(run_id=run_id)
