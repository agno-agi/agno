"""Shared utilities for agent / team / workflow run loops."""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, FrozenSet, Optional, TypeVar, Union

if TYPE_CHECKING:
    from agno.run.agent import RunOutput
    from agno.run.team import TeamRunOutput
    from agno.run.workflow import WorkflowRunOutput
    from agno.session.agent import AgentSession
    from agno.session.team import TeamSession
    from agno.session.workflow import WorkflowSession

HistorySessionT = TypeVar("HistorySessionT", bound=Union["AgentSession", "TeamSession"])


@dataclass(frozen=True)
class BoundedRunsRead:
    """What a bounded session read leaves behind on the session it returned.

    A session read with a ``runs_limit`` holds only the most recent runs in ``session.runs``,
    so anything derived from the whole list is wrong for it. This records what the rest of the
    run needs to stay correct:

    - ``loaded_run_ids``: the runs that were read. Their metrics are already inside the stored
      session metrics, so they must not be added to it again.
    - ``session_metrics``: the session metrics as they were stored when the session was read.
    """

    loaded_run_ids: FrozenSet[str] = field(default_factory=frozenset)
    session_metrics: Dict[str, Any] = field(default_factory=dict)


def resolve_run_index(
    session: Union["AgentSession", "TeamSession", "WorkflowSession"],
    run: Union["RunOutput", "TeamRunOutput", "WorkflowRunOutput", Any],
) -> Optional[int]:
    """Find the position of ``run`` within ``session.runs``.

    Called after ``session.upsert_run(...)``: returns the 0-based index of the
    run that matches ``run.run_id``. Returns ``None`` when the run cannot be
    located (missing ``run_id``, no runs on the session, or ``run_id`` not
    present in ``session.runs``) — callers pass the result straight through to
    ``save_run``/``asave_run`` as ``run_index``, so ``None`` stores NULL rather
    than silently colliding with an unrelated run's position.

    Also returns ``None`` for a session read with a ``runs_limit`` (see
    :class:`BoundedRunsRead`): its ``runs`` list is only the most recent runs, so a position
    in it says nothing about where the run belongs in the stored session. This is defensive:
    adapters that set ``assigns_run_index`` number a run saved without an index themselves (the
    session's MAX(run_index) + 1), and a bounded read is only used on those adapters; returning None
    keeps the agent from ever handing them a position in the tail.
    """
    if getattr(session, "_bounded_read", None) is not None:
        return None
    runs = session.runs or []
    if not runs:
        return None

    target_id = getattr(run, "run_id", None)
    if target_id is None and isinstance(run, dict):
        target_id = run.get("run_id")

    if target_id is None:
        return None

    for idx, existing in enumerate(runs):
        existing_id = existing.get("run_id") if isinstance(existing, dict) else getattr(existing, "run_id", None)
        if existing_id == target_id:
            return idx
    return None


def continue_history_session(
    session: HistorySessionT,
    run: Optional[Union["RunOutput", "TeamRunOutput"]],
) -> HistorySessionT:
    """Return a copy of ``session`` without the current run and without unfinished checkpoints.

    The current run's messages are its input, so it must not also come back as history, whatever
    its stored status. A run stored as running by a mid-run checkpoint holds a turn that has not
    ended: a live concurrent turn, or one whose worker died. Its messages are not history either.
    The original session and its runs are left untouched, including cached sessions.
    """
    from agno.run.base import RunStatus

    history_session = copy(session)
    history_session.runs = [
        r
        for r in session.runs or []
        if (run is None or r.run_id != run.run_id)
        and not (r.status == RunStatus.running and getattr(r, "last_checkpoint_at_message_index", None) is not None)
    ]
    return history_session
