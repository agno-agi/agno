"""The handler behind the agent and team steer endpoints."""

import inspect
from typing import Any, Dict, Optional

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from agno.agent.agent import Agent
from agno.os.middleware.user_scope import (
    SESSION_ID_REQUIRED,
    ComponentType,
    get_scoped_user_id,
    verify_run_belongs_to_component,
    verify_run_in_session,
    verify_run_in_session_via_db,
)
from agno.run.base import RunStatus
from agno.run.cancel import (
    aget_run_owner,
    ais_cancelled,
    ais_run_executing,
    ais_run_registered_here,
    get_cancellation_manager,
)
from agno.run.cancellation_management.base import RunOwner
from agno.run.steer import asteer_run, get_steering_manager
from agno.team.team import Team
from agno.utils.log import log_error

# A run in one of these states has no tool batch ahead of it to take a steer in.
_NOT_EXECUTING = (
    RunStatus.completed.value,
    RunStatus.paused.value,
    RunStatus.cancelled.value,
    RunStatus.error.value,
    RunStatus.regenerated.value,
)

# A run continued in the foreground keeps the row it stopped with until it stores again.
_CONTINUED_FROM = (RunStatus.paused.value, RunStatus.error.value)


async def _ais_executing(run_id: str) -> bool:
    """Whether the run is registered as executing, in a process a steer held here reaches.

    A run registers itself for cancellation for as long as it executes, whatever its stored row
    says: a foreground run stores nothing before its first checkpoint, and a foreground continue
    keeps the row it stopped with. A cancellation manager shared between processes lists the runs
    of all of them, so when steers stay in this process the run must have registered in it too.
    """
    try:
        if not await ais_run_executing(run_id):
            return False
    except Exception:
        return False
    return get_steering_manager().reaches_other_processes or await ais_run_registered_here(run_id)


async def _ais_being_cancelled(run_id: str) -> bool:
    """Whether somebody asked to cancel the run and it has not ended yet. It reads no steer any more."""
    try:
        return await ais_cancelled(run_id)
    except Exception:
        return False


def _unregistered_run_is_out_of_reach() -> bool:
    """Whether a run the cancellation manager does not list as executing cannot take a steer held here.

    True when steers stay in this process, or when the cancellation manager lists the runs of every
    process. A cancellation manager of one process next to a shared steering manager cannot tell.
    """
    return not get_steering_manager().reaches_other_processes or get_cancellation_manager().reaches_other_processes


async def _aread_run_status(db: Any, run_id: str) -> Optional[str]:
    """The stored status of a run, or None when it cannot be told (no row yet, no db, a failed read)."""
    getter = getattr(db, "get_run", None)
    if getter is None:
        return None
    try:
        run = getter(run_id=run_id, deserialize=False)
        if inspect.isawaitable(run):
            run = await run
    except Exception:
        return None
    status = run.get("status") if isinstance(run, dict) else getattr(run, "status", None)
    return getattr(status, "value", status)


async def _aread_ticket(request: Request, run_id: str) -> Optional[Dict[str, Any]]:
    """The run's durable queue ticket, or None when it has none or it cannot be read."""
    queue_worker = getattr(request.app.state, "queue_worker", None)
    if queue_worker is None:
        return None
    try:
        return await queue_worker.store.get_job(run_id)
    except Exception:
        return None


def _held_by_another_process(request: Request, ticket: Optional[Dict[str, Any]]) -> bool:
    """Whether a worker of another process holds the run and this process's steers cannot reach it."""
    if ticket is None or ticket.get("status") != "running" or get_steering_manager().reaches_other_processes:
        return False
    queue_worker = getattr(request.app.state, "queue_worker", None)
    return ticket.get("locked_by") != getattr(queue_worker, "worker_id", None)


def _may_be_claimed_by_another_process(request: Request, ticket: Optional[Dict[str, Any]]) -> bool:
    """Whether the run waits in a queue that workers of other processes claim from, while steers stay in this one.

    No worker holds a queued run yet, so nothing says which process will execute it. A store says
    whether other processes claim from it (``reaches_other_processes``); one that does not say is
    taken to be shared, as the database stores are.
    """
    if ticket is None or ticket.get("status") != "queued" or get_steering_manager().reaches_other_processes:
        return False
    queue_worker = getattr(request.app.state, "queue_worker", None)
    return bool(getattr(getattr(queue_worker, "store", None), "reaches_other_processes", True))


# The ticket's name for the component type of each steer route.
_TICKET_COMPONENT_TYPE = {"agents": "agent", "teams": "team"}


def _is_path_component(
    bound_type: Optional[str], bound_id: Optional[str], component: Any, component_type: ComponentType, component_id: str
) -> bool:
    """Whether the component a run is bound to is the path component."""
    if bound_type != _TICKET_COMPONENT_TYPE.get(component_type):
        return False
    return bound_id in (component_id, getattr(component, "id", None) or component_id)


def _ticket_binds(
    ticket: Optional[Dict[str, Any]], component: Any, component_type: ComponentType, component_id: str
) -> bool:
    """Whether the run's queue ticket says it is a run of the path component."""
    if ticket is None:
        return False
    return _is_path_component(
        ticket.get("component_type"), ticket.get("component_id"), component, component_type, component_id
    )


async def _aread_owner(run_id: str) -> Optional[RunOwner]:
    """Who the run says it belongs to while it executes, or None when it is not known.

    A foreground run stores nothing before its first checkpoint, so until then this is all that
    ties it to a component and a user.
    """
    try:
        return await aget_run_owner(run_id)
    except Exception:
        return None


async def asteer_component_run(
    request: Request,
    component: Any,
    db: Any,
    *,
    component_type: ComponentType,
    component_id: str,
    run_id: str,
    session_id: Optional[str],
    input: Optional[str],
    steer_id: Optional[str] = None,
    interrupt: bool = False,
    is_factory: bool = False,
) -> JSONResponse:
    """Check the caller may act on the run, then hold the steer for it.

    The checks are the cancel route's: a steer, like a cancellation, is keyed on the
    run_id alone, so the run must be tied to the caller and the path component first.
    ``component`` is the resolved agent or team, or its factory with ``is_factory``.
    """
    if steer_id is not None:
        if input is not None or not interrupt or not steer_id.strip():
            raise HTTPException(status_code=400, detail="Send steer_id with interrupt=true and no input")
    elif input is None:
        raise HTTPException(status_code=422, detail="A steer needs input or a steer_id")
    elif not isinstance(input, str) or not input.strip():
        # Said first: what is wrong with the request does not depend on the run it names
        raise HTTPException(status_code=400, detail="A steer needs a non-empty text input")
    ticket = await _aread_ticket(request, run_id)
    owner = await _aread_owner(run_id)
    executes_as_component = owner is not None and _is_path_component(
        owner.component_type, owner.component_id, component, component_type, component_id
    )
    scoped_user_id = get_scoped_user_id(request)
    if owner is not None:
        # What an executing run says of itself is not overruled by a stored row or a queue ticket:
        # a second run started under the same id can write those, and cannot replace the owner.
        # A factory's run says so too: the component a factory produces carries the factory's id.
        of_another_user = scoped_user_id is not None and owner.user_id not in (None, scoped_user_id)
        if not executes_as_component or of_another_user:
            raise HTTPException(status_code=404, detail="Run not found")
    if scoped_user_id is not None:
        # Non-admin JWT callers must supply a session_id and the run must live in a session they own.
        if not session_id:
            raise HTTPException(status_code=400, detail=SESSION_ID_REQUIRED)
        owned = owner is not None and (owner.session_id, owner.user_id) == (session_id, scoped_user_id)
        # A run executing as the caller's own, in the session they named, needs no stored row to say so.
        if executes_as_component and owned:
            pass
        elif is_factory:
            await verify_run_in_session_via_db(
                db, session_id, run_id, scoped_user_id, component_type=component_type, component_id=component_id
            )
        else:
            await verify_run_in_session(
                component, session_id, run_id, scoped_user_id, component_type=component_type, component_id=component_id
            )
    else:
        # RBAC without isolation: the run must belong to the gated component. A run that nothing ties
        # to it (a stored row, a queue ticket, what the run says while it executes) is not steered on
        # the run_id alone: the steer would reach the model of a run of any other component.
        await verify_run_belongs_to_component(
            request,
            db,
            component_type=component_type,
            component_id=component_id,
            run_id=run_id,
            session_id=session_id,
            require_run=not (executes_as_component or _ticket_binds(ticket, component, component_type, component_id)),
        )

    status = await _aread_run_status(db, run_id)
    # The queue still has work to do on a run whose ticket waits for a worker (a retry, a continue) or
    # is held by one. The row of such a run can read ERROR or PAUSED.
    queue_has_work = ticket is not None and ticket.get("status") in ("queued", "running")
    if not queue_has_work:
        executing = await _ais_executing(run_id)
        if status in _NOT_EXECUTING and not (executing and status in _CONTINUED_FROM):
            raise HTTPException(
                status_code=409,
                detail=f"Run is {status}. Only a run that is executing can be steered; send the input as a new run.",
            )
        if not executing and await _ais_being_cancelled(run_id):
            raise HTTPException(
                status_code=409,
                detail="Run is being cancelled. Only a run that is executing can be steered; send the input as a new run.",
            )
        if not executing and _unregistered_run_is_out_of_reach():
            # Accepting it would lose it: nothing that executes would read it.
            if status is None:
                raise HTTPException(status_code=404, detail="Run not found")
            raise HTTPException(
                status_code=409,
                detail=(
                    "Run is not executing in a process this one can steer. "
                    "With more than one process, set QueueConfig(redis=...) so a steer reaches every process."
                ),
            )
    if _held_by_another_process(request, ticket):
        # Accepting it would lose it: the in-memory steering manager is read by this process only.
        raise HTTPException(
            status_code=409,
            detail=(
                "Run is executing in another process, which this one cannot steer. "
                "Set QueueConfig(redis=...) so a steer reaches every process."
            ),
        )
    if _may_be_claimed_by_another_process(request, ticket):
        # Accepting it would lose it whenever the worker that claims the run is not this process's.
        raise HTTPException(
            status_code=409,
            detail=(
                "Run waits for a queue worker, and a worker of another process may take it, which this "
                "one cannot steer. Set QueueConfig(redis=...) so a steer reaches every process."
            ),
        )

    # The routes require the component to have asteer_run, so the component's own is the one called:
    # a subclass or a remote component may hold steers its own way. A factory has no instance.
    hold = asteer_run if is_factory else getattr(component, "asteer_run", asteer_run)
    uses_manager = hold in (asteer_run, Agent.asteer_run, Team.asteer_run)
    promote = getattr(get_steering_manager(), "ainterrupt_steer", None) if uses_manager else None
    try:
        if steer_id is not None:
            if promote is None:
                raise HTTPException(status_code=501, detail="Interrupting a pending steer is not supported")
            if not await promote(run_id, steer_id):
                raise HTTPException(status_code=409, detail="Steer is no longer pending")
        else:
            assert input is not None
            steer = await hold(run_id, input, interrupt=interrupt)
            steer_id = steer.id
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log_error(f"Could not hold a steer for run {run_id}: {e}")
        raise HTTPException(status_code=503, detail="Steering is unavailable")
    return JSONResponse(
        status_code=202,
        content={"run_id": run_id, "steer_id": steer_id, "can_interrupt": not interrupt and promote is not None},
    )
