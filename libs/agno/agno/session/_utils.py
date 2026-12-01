"""Shared utilities for agent / team / workflow run loops."""

from __future__ import annotations

from copy import copy, deepcopy
from typing import TYPE_CHECKING, Any, Dict, Optional, TypeVar, Union

if TYPE_CHECKING:
    from agno.run.agent import RunOutput
    from agno.run.team import TeamRunOutput
    from agno.run.workflow import WorkflowRunOutput
    from agno.session.agent import AgentSession
    from agno.session.team import TeamSession
    from agno.session.workflow import WorkflowSession

HistorySessionT = TypeVar("HistorySessionT", "AgentSession", "TeamSession")
SessionT = TypeVar("SessionT", "AgentSession", "TeamSession", "WorkflowSession")


def is_transient(session: Any) -> bool:
    """Whether ``session`` is a temporary run's private copy, which is never written or offloaded."""
    return bool(getattr(session, "transient", False))


def transient_copy(session: SessionT) -> SessionT:
    """Return a private, never-persisted copy of a cached session for a temporary run.

    The copy carries the history the run needs, while the shared cached object stays
    untouched by the run that is not stored.
    """
    from copy import deepcopy

    detached = deepcopy(session)
    detached.transient = True
    return detached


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
    """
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
    """Return a copy of ``session`` without the continued run.

    The continued run's messages are its input, so it must not also come back as history, whatever
    its stored status. The original session and its runs are left untouched, including cached sessions.
    """
    if run is None:
        return session
    history_session = copy(session)
    history_session.runs = [r for r in session.runs or [] if r.run_id != run.run_id]
    return history_session


def paused_run_session_state(run_response: Any, store_run: bool) -> Optional[Dict[str, Any]]:
    """The session-state snapshot a temporary continuation resumes from, or None to load the stored state.

    A stored pause left its state on the session row, so the continuation loads it. A temporary pause
    stored nothing: the state the paused run carried is the whole latest state, deletions included, so
    it is installed as is rather than merged over the stale stored one.
    """
    if store_run:
        return None
    carried = getattr(run_response, "session_state", None)
    return None if carried is None else deepcopy(carried)


def resumes_paused_snapshot(run_context: Any, run_response: Any) -> bool:
    """Whether a continuation's run context holds a temporary pause's snapshot, to install whole, not merge."""
    return getattr(run_context, "store_run", True) is False and getattr(run_response, "session_state", None) is not None


def install_session_state(session: Any, session_state: Dict[str, Any]) -> None:
    """Make ``session_state`` the session's whole stored state, so the state load merges nothing stale under it."""
    if session.session_data is None:
        session.session_data = {}
    session.session_data["session_state"] = session_state
