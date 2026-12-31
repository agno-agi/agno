"""Run-lifecycle operations (continue, cancel) shared by REST and MCP surfaces.

The continue payloads mirror what the surfaces hand the client when a run
pauses: agents/teams ship ``RunRequirement`` dicts, workflows ship
``StepRequirement`` dicts. The client resolves them (confirmation, input,
selection) and passes them back verbatim.
"""

from typing import Any, Callable, Dict, List, Optional, Union

from agno.agent.agent import Agent
from agno.agents.base import BaseExternalAgent
from agno.remote.base import BaseRemote
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.team.team import Team
from agno.utils.log import log_debug
from agno.workflow.workflow import Workflow

AnyRunOutput = Union[RunOutput, TeamRunOutput, WorkflowRunOutput]


class RunAlreadyContinued(Exception):
    """The paused run has moved on from the pause these requirements answer."""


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


def _answered_ids(requirements: Optional[List[Any]]) -> set:
    return {req.get("id") if isinstance(req, dict) else getattr(req, "id", None) for req in requirements or []} - {None}


def _answers_this_pause(requirements: Optional[List[Any]], open_ids: set) -> bool:
    """False when the caller resolves requirements, but none of them is one this pause waits on.

    A replay of an earlier pause's answer names that pause's requirements: continuing a newer pause
    with it would resolve the newer pause's requirements without anyone having answered them.
    """
    answered = _answered_ids(requirements)
    return not answered or bool(answered & open_ids)


def _answers_this_step(requirements: List[Any], stored: Any) -> bool:
    """False when a workflow's requirements answer a pause other than the one the stored run is paused on.

    The last requirement is the one a workflow continues with, so it must name a pause the stored run waits on:
    by its id when it sends one, since a step that pauses again keeps its step id, else by its step id.
    """
    if stored is None or stored.status != RunStatus.paused:
        return True
    last = requirements[-1]

    def read(name: str) -> Any:
        return last.get(name) if isinstance(last, dict) else getattr(last, name, None)

    open_steps = stored.active_step_requirements
    open_ids = {req.id for req in open_steps if req.id}
    if open_ids and read("id") is not None:
        return read("id") in open_ids
    return read("step_id") in {req.step_id for req in open_steps}


async def _refuse_a_replayed_answer(
    component: Union[Agent, Team],
    run_id: str,
    session_id: Optional[str],
    user_id: Optional[str],
    requirements: Optional[List[Any]],
) -> None:
    """Raise ``RunAlreadyContinued`` when the requirements name none of the stored pause's open requirements.

    A team's open requirements include those it lifted from its members.
    """
    stored = await component.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)
    if stored is None or stored.status != RunStatus.paused:
        return
    if not _answers_this_pause(requirements, {req.id for req in stored.active_requirements}):
        raise RunAlreadyContinued(f"Run {run_id} is no longer paused on these requirements.")


async def continue_paused_run(
    component: Union[Agent, Team, Workflow],
    *,
    run_id: str,
    session_id: Optional[str],
    user_id: Optional[str] = None,
    requirements: Optional[List[Dict[str, Any]]] = None,
    on_accepted: Optional[Callable[[], None]] = None,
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

    An agent's or team's requirements that name none of the stored pause's open requirements, or a workflow's
    that answer another step, are refused with ``RunAlreadyContinued``: a replayed answer to an earlier pause
    cannot resolve a newer one.
    ``on_accepted`` is called once those checks pass, just before the component continues the run.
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
    if isinstance(component, Workflow):
        from agno.run.authorization import current_authorization, require_task_authority

        # The tool-level check covers only steps that call a tool, so a run that a Company Task
        # started is refused here, as on the REST and WebSocket continue doors.
        stored = await component.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)
        require_task_authority(getattr(stored, "metadata", None), current_authorization())
        if requirements and not _answers_this_step(requirements, stored):
            raise RunAlreadyContinued(
                f"These requirements answer an earlier pause of run {run_id}. Read the run again and continue it "
                "with the step requirement it is paused on now."
            )
        if on_accepted is not None:
            on_accepted()
        result: AnyRunOutput = await component.acontinue_run(
            run_id=run_id,
            session_id=session_id,
            step_requirements=parse_step_requirements(requirements),
            stream=False,
        )
    else:
        if isinstance(component, (Agent, Team)):
            # A replayed answer to an earlier pause must not resolve a newer one
            await _refuse_a_replayed_answer(component, run_id, session_id, user_id, requirements)
        if on_accepted is not None:
            on_accepted()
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
    await acancel_paused_run(
        getattr(component, "db", None),
        run_id,
        component_type=_component_type(component),
        component_id=getattr(component, "id", None),
    )


def _component_type(component: Any) -> str:
    if isinstance(component, Team):
        return "team"
    if isinstance(component, Workflow):
        return "workflow"
    return "agent"


async def acancel_paused_run(
    db: Any, run_id: str, *, component_type: str, component_id: Optional[str], session_id: Optional[str] = None
) -> bool:
    """Save a paused run as cancelled, and return whether it was.

    A cancel only asks a running run to stop at its next checkpoint, and a paused run is not running anywhere,
    so without this it stays PAUSED. The write is one atomic step that applies only while the run is still paused,
    so a continue that took the run first wins. It needs an adapter with a conditional update (``update_run_if_matches``:
    Postgres and SQLite); on any other the run stays paused. A run on a durable queue ticket is cancelled by the queue.
    """
    from agno.agents._hitl import db_call
    from agno.remote.base import RemoteDb
    from agno.run.base import CancellationStage

    if db is None or isinstance(db, RemoteDb):
        return False
    stored = await db_call(db, "get_run", run_id)
    if stored is None or isinstance(stored, dict) or stored.status != RunStatus.paused:
        return False
    # Only the component's own run, in the session the caller named
    if getattr(stored, f"{component_type}_id", None) != component_id:
        return False
    if session_id is not None and stored.session_id != session_id:
        return False
    # Only as one atomic step that finds the run still paused: a continue that saved the run first must win, and a
    # read followed by a write cannot promise that. Without it the run stays paused, with the cancel's intent stored
    if not callable(getattr(db, "update_run_if_matches", None)):
        log_debug(f"Run {run_id} stays paused: {type(db).__name__} cannot cancel a paused run atomically")
        return False
    fields = {"status": RunStatus.cancelled.value, "cancellation_stage": CancellationStage.paused.value}
    return bool(
        await db_call(
            db,
            "update_run_if_matches",
            run_id,
            stored.session_id,
            {"status": RunStatus.paused.value},
            fields,
            user_id=stored.user_id,
        )
    )
