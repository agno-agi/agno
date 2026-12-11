"""The handler behind the agent and team steer endpoints."""

import inspect
from typing import Any, Dict, Optional

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from agno.os.middleware.user_scope import (
    SESSION_ID_REQUIRED,
    ComponentType,
    get_scoped_user_id,
    verify_run_belongs_to_component,
    verify_run_in_session,
    verify_run_in_session_via_db,
)
from agno.run.base import RunStatus
from agno.run.cancel import ais_run_executing
from agno.run.steer import asteer_run, get_steering_manager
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


async def _ais_being_continued(run_id: str, status: Optional[str]) -> bool:
    """Whether a run whose row reads PAUSED or ERROR is executing again, in a process this one can ask.

    A foreground continue has no queue ticket and does not store the run before it executes. The
    run registers itself for cancellation for as long as it executes, which is what is asked here.
    """
    if status not in _CONTINUED_FROM:
        return False
    try:
        return await ais_run_executing(run_id)
    except Exception:
        return False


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


# The ticket's name for the component type of each steer route.
_TICKET_COMPONENT_TYPE = {"agents": "agent", "teams": "team"}


def _ticket_binds(
    ticket: Optional[Dict[str, Any]], component: Any, component_type: ComponentType, component_id: str
) -> bool:
    """Whether the run's queue ticket says it is a run of the path component."""
    if ticket is None or ticket.get("component_type") != _TICKET_COMPONENT_TYPE.get(component_type):
        return False
    return ticket.get("component_id") in (component_id, getattr(component, "id", None) or component_id)


async def asteer_component_run(
    request: Request,
    component: Any,
    db: Any,
    *,
    component_type: ComponentType,
    component_id: str,
    run_id: str,
    session_id: Optional[str],
    input: str,
    interrupt: bool = False,
    is_factory: bool = False,
) -> JSONResponse:
    """Check the caller may act on the run, then hold the steer for it.

    The checks are the cancel route's: a steer, like a cancellation, is keyed on the
    run_id alone, so the run must be tied to the caller and the path component first.
    ``component`` is the resolved agent or team, or its factory with ``is_factory``.
    """
    ticket = await _aread_ticket(request, run_id)
    scoped_user_id = get_scoped_user_id(request)
    if scoped_user_id is not None:
        # Non-admin JWT callers must supply a session_id and the run must live in a session they own.
        if not session_id:
            raise HTTPException(status_code=400, detail=SESSION_ID_REQUIRED)
        if is_factory:
            await verify_run_in_session_via_db(
                db, session_id, run_id, scoped_user_id, component_type=component_type, component_id=component_id
            )
        else:
            await verify_run_in_session(
                component, session_id, run_id, scoped_user_id, component_type=component_type, component_id=component_id
            )
    else:
        # RBAC without isolation: the run must belong to the gated component. A run with neither a
        # stored row nor a queue ticket cannot be tied to it, and a steer is not accepted on the
        # run_id alone: it would reach the model of a run of any other component.
        await verify_run_belongs_to_component(
            request,
            db,
            component_type=component_type,
            component_id=component_id,
            run_id=run_id,
            session_id=session_id,
            require_run=not _ticket_binds(ticket, component, component_type, component_id),
        )

    status = await _aread_run_status(db, run_id)
    # The queue still has work to do on a run whose ticket waits for a worker (a retry, a continue) or
    # is held by one. The row of such a run can read ERROR or PAUSED.
    queue_has_work = ticket is not None and ticket.get("status") in ("queued", "running")
    if status in _NOT_EXECUTING and not queue_has_work and not await _ais_being_continued(run_id, status):
        raise HTTPException(
            status_code=409,
            detail=f"Run is {status}. Only a run that is executing can be steered; send the input as a new run.",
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

    try:
        steer = await asteer_run(run_id, input, interrupt=interrupt)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log_error(f"Could not hold a steer for run {run_id}: {e}")
        raise HTTPException(status_code=503, detail="Steering is unavailable")
    return JSONResponse(status_code=202, content={"run_id": run_id, "steer_id": steer.id})
