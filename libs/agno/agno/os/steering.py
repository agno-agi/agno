"""The handler behind the agent and team steer endpoints."""

import inspect
from typing import Any, Dict, Optional

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from agno.db.schemas.jobs import STEERED_INTO_PAYLOAD_KEY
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


def _queued_run_not_found(queued_run_id: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"Queued run {queued_run_id} not found")


def _queued_run_started(queued_run_id: str) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail=f"Run {queued_run_id} is no longer waiting in the queue. It runs, or ran, as its own run.",
    )


async def _aqueued_input(
    request: Request,
    component: Any,
    *,
    component_type: ComponentType,
    component_id: str,
    run_id: str,
    queued_run_id: str,
    scoped_user_id: Optional[str],
) -> str:
    """The text of a queued run that may be sent to ``run_id`` as a steer. Raises the HTTP error otherwise.

    The queued run must be the caller's, wait behind ``run_id`` in its session and never have
    been claimed. Waiting behind it is what makes the hand-over safe: the worker claims the
    queued run only once ``run_id`` has stopped, and then knows whether the steer was delivered.
    """
    from agno.os.job_queue import QueueWorker

    queue_worker = getattr(request.app.state, "queue_worker", None)
    store = getattr(queue_worker, "store", None)
    blocker_of = getattr(store, "session_blocker", None)
    if store is None or blocker_of is None or getattr(store, "steer_job", None) is None:
        raise HTTPException(status_code=409, detail="This AgentOS has no queue that orders the runs of a session")
    queued = await _aread_ticket(request, queued_run_id)
    if queued is None:
        raise _queued_run_not_found(queued_run_id)
    # The same answer for a ticket of another component or another user as for no ticket at all.
    if queued.get("component_type") != _TICKET_COMPONENT_TYPE[component_type]:
        raise _queued_run_not_found(queued_run_id)
    if queued.get("component_id") not in (component_id, getattr(component, "id", None) or component_id):
        raise _queued_run_not_found(queued_run_id)
    if scoped_user_id is not None and queued.get("user_id") != scoped_user_id:
        raise _queued_run_not_found(queued_run_id)

    payload = queued.get("payload") or {}
    if queued.get("job_type", "run") != "run" or queued.get("status") != "queued" or queued.get("attempt"):
        raise _queued_run_started(queued_run_id)
    if payload.get("continue"):
        raise _queued_run_started(queued_run_id)
    earlier = payload.get(STEERED_INTO_PAYLOAD_KEY)
    if isinstance(earlier, dict) and earlier.get("run_id") != run_id:
        raise HTTPException(
            status_code=409,
            detail=f"Run {queued_run_id} was already sent to run {earlier.get('run_id')} as a steer",
        )
    try:
        blocker = await blocker_of(queued_run_id)
    except Exception as e:
        log_error(f"Could not tell which run queued run {queued_run_id} waits behind: {e}")
        raise HTTPException(status_code=503, detail="Steering is unavailable")
    if blocker != run_id:
        raise HTTPException(
            status_code=409,
            detail=f"Run {queued_run_id} does not wait behind run {run_id}, so it cannot be sent to it as a steer",
        )

    # A steer carries text. A queued run that carries more keeps it by running as its own run.
    input = payload.get("input")
    if not isinstance(input, str) or not input.strip():
        raise HTTPException(status_code=422, detail="Only a queued run with a text input can be sent as a steer")
    if payload.get("kwargs") or payload.get("company_task_id") or QueueWorker._requested_from(queued) is not None:
        raise HTTPException(
            status_code=422,
            detail="This queued run carries settings a steer cannot carry. It runs as its own run.",
        )
    return input


async def asteer_component_run(
    request: Request,
    component: Any,
    db: Any,
    *,
    component_type: ComponentType,
    component_id: str,
    run_id: str,
    session_id: Optional[str],
    input: Optional[str] = None,
    interrupt: bool = False,
    is_factory: bool = False,
    queued_run_id: Optional[str] = None,
) -> JSONResponse:
    """Check the caller may act on the run, then hold the steer for it.

    The checks are the cancel route's: a steer, like a cancellation, is keyed on the
    run_id alone, so the run must be tied to the caller and the path component first.
    ``component`` is the resolved agent or team, or its factory with ``is_factory``.

    With ``queued_run_id`` the steer is the input of a run that waits in the queue behind this
    one, and its id is that run's id. The queued run stays in the queue: the worker that claims
    it skips it when the steer was delivered and runs it when it was not.
    """
    if (input is None) == (queued_run_id is None):
        raise HTTPException(status_code=422, detail="Send either input or queued_run_id")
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
        # RBAC without isolation: the run must still belong to the gated component.
        await verify_run_belongs_to_component(
            request, db, component_type=component_type, component_id=component_id, run_id=run_id, session_id=session_id
        )

    status = await _aread_run_status(db, run_id)
    ticket = await _aread_ticket(request, run_id)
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

    if queued_run_id is not None:
        input = await _aqueued_input(
            request,
            component,
            component_type=component_type,
            component_id=component_id,
            run_id=run_id,
            queued_run_id=queued_run_id,
            scoped_user_id=scoped_user_id,
        )
        # The record goes on the ticket before the steer is held: a claim that finds the record
        # and no delivered steer runs the ticket, so neither order of failure loses the message.
        try:
            recorded = await request.app.state.queue_worker.store.steer_job(
                queued_run_id, {"run_id": run_id, "interrupt": bool(interrupt)}
            )
        except Exception as e:
            log_error(f"Could not record the steer of queued run {queued_run_id}: {e}")
            raise HTTPException(status_code=503, detail="Steering is unavailable")
        if not recorded:
            raise _queued_run_started(queued_run_id)

    try:
        steer = await asteer_run(run_id, input or "", interrupt=interrupt, steer_id=queued_run_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log_error(f"Could not hold a steer for run {run_id}: {e}")
        raise HTTPException(status_code=503, detail="Steering is unavailable")
    return JSONResponse(status_code=202, content={"run_id": run_id, "steer_id": steer.id})
