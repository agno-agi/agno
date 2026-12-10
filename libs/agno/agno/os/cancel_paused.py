"""End a paused agent or team run when it is cancelled.

The cancel endpoints store cancellation intent, which an executing run reads at its
next check. A run paused for human input has no execution, so nothing ever read that
intent: the row stayed PAUSED, no RunCancelled event was written, and the run could
still be continued. This writes the cancellation onto such a run directly, the way the
executing path would have.
"""

from typing import Any, Optional, Union

from agno.agent import Agent
from agno.agents._hitl import db_call
from agno.exceptions import RunCancelledException
from agno.run.agent import RunOutput
from agno.run.base import CancellationStage, RunStatus
from agno.run.team import TeamRunOutput
from agno.team import Team
from agno.utils.log import log_warning


async def acancel_paused_run(component: Union[Agent, Team], run_id: str, queue_worker: Any = None) -> bool:
    """Mark ``run_id`` CANCELLED when it is a PAUSED run of ``component``. Returns whether it did.

    The write is a compare-and-set on PAUSED where the adapter supports it, so a continue
    that claimed the run first wins, and its execution then reads the stored intent instead.
    """
    from agno.agent._run import _handle_run_cancellation
    from agno.team._run import _handle_team_run_cancellation
    from agno.utils.events import create_run_cancelled_event, create_team_run_cancelled_event, handle_event

    db = getattr(component, "db", None)
    if db is None or not isinstance(component, (Agent, Team)):
        return False
    is_team = isinstance(component, Team)
    run = await _aread_run(db, run_id, TeamRunOutput if is_team else RunOutput)
    owner_id = getattr(run, "team_id" if is_team else "agent_id", None)
    if run is None or run.session_id is None or owner_id != component.id or run.status != RunStatus.paused:
        return False

    error = RunCancelledException(f"Run {run_id} was cancelled")
    if isinstance(run, TeamRunOutput):
        _handle_team_run_cancellation(run, error)
        event: Any = create_team_run_cancelled_event(run, reason=str(error))
    else:
        _handle_run_cancellation(run, error)
        event = create_run_cancelled_event(run, reason=str(error))
    run.cancellation_stage = CancellationStage.paused
    handle_event(
        event,
        run,
        events_to_skip=component.events_to_skip,  # type: ignore[arg-type]
        store_events=component.store_events,
    )

    try:
        if not await _apersist_if_still_paused(component, run, is_team):
            return False
    except Exception as e:
        log_warning(f"Could not mark paused run {run_id} cancelled: {e}")
        return False

    from agno.os.utils import afinalize_continue_stream
    from agno.run.cancel import acleanup_run

    # Close a parked stream view and settle the paused queue ticket with the run
    await afinalize_continue_stream(
        component,
        run_id,
        run.session_id,
        queue_worker=queue_worker,
        only_if_tracked=True,
        final_status=RunStatus.cancelled,
    )
    await acleanup_run(run_id)
    return True


async def _aread_run(db: Any, run_id: str, run_type: Any) -> Optional[Any]:
    getter = getattr(db, "get_run", None)
    if getter is None:
        return None
    run = await db_call(db, "get_run", run_id)
    if isinstance(run, dict):
        run = run_type.from_dict(run)
    return run if isinstance(run, run_type) else None


async def _apersist_if_still_paused(component: Any, run: Any, is_team: bool) -> bool:
    db = component.db
    fields = {**run.to_dict(), "status": RunStatus.cancelled.value}
    if callable(getattr(db, "update_run_if_matches", None)):
        return bool(
            await db_call(
                db,
                "update_run_if_matches",
                run.run_id,
                run.session_id,
                {"status": RunStatus.paused.value},
                fields,
                user_id=run.user_id,
            )
        )
    # Adapters without the compare-and-set: the same unfenced write the other status transitions use
    from agno.run.status_persist import apersist_run_transition

    await apersist_run_transition(
        component, "team" if is_team else "agent", run.session_id, run, user_id=run.user_id, full_run=True
    )
    return True
