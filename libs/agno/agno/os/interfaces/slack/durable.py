"""Slack turns on the durable job queue: accepted as a ticket, run by a queue worker, read from its event stream."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from agno.os.job_queue import (
    aaccept_queued_run,
    component_is_queueable,
    get_active_queue_worker,
    payload_is_queueable,
    resolve_queue_scope,
)
from agno.run.cancel import ais_cancelled, get_cancellation_manager
from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager
from agno.run.steer import get_steering_manager
from agno.utils.log import log_warning

if TYPE_CHECKING:
    from agno.os.interfaces.slack.context import EventContext, SlackContext
    from agno.run.requirement import RunRequirement

# Run arguments that hold a message's attachments, which a ticket cannot carry yet
_MEDIA_ARGUMENTS = ("files", "images", "videos", "audio")
# Run arguments the ticket names itself, or the worker sets for every run it executes
_TICKET_ARGUMENTS = ("run_id", "session_id", "user_id", "stream", "stream_events", "background")
# Ticket payload key for the Slack message a turn answers, which a reply posted after a restart is addressed from
SLACK_KEY = "slack"
# Slack message metadata event type that marks the outcome of one attempt of a turn's ticket as posted
REPLY_EVENT = "agno_slack_reply"
# How long a Stop waits for a worker to park the ticket of a run that just paused
_PARK_SECONDS = 5.0
_ENDED_TICKETS = frozenset({"completed", "failed", "cancelled"})


def queue_worker_for(ctx: "SlackContext") -> Optional[Any]:
    """The durable queue worker that runs this interface's turns; None when they run in this process."""
    # Only Super Agent's turns are queued: company is set exactly when the entity is the AgentOS manager team
    if ctx.company is None or ctx.company.agent_os is None:
        return None
    return getattr(getattr(ctx.app, "state", None), "queue_worker", None)


def turn_payload(
    ctx: "SlackContext", event_context: "EventContext", message_text: str, kwargs: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """The ticket payload of a turn the durable queue runs; None when the turn runs in this process.

    A turn that a running queue cannot take is logged, so it is never taken for a durable one.
    """
    if queue_worker_for(ctx) is None:
        return None
    agent_os = ctx.company.agent_os
    registry = getattr(agent_os, f"{ctx.entity_type}s", None)
    if any(kwargs.get(name) for name in _MEDIA_ARGUMENTS):
        reason = "the message carries files, which a queue ticket cannot hold"
    elif getattr(ctx.entity, "db", None) is None or not component_is_queueable(
        ctx.entity, ctx.entity_id, registry, agent_os.db
    ):
        reason = f"a queue worker cannot resolve {ctx.entity_name}"
    else:
        payload: Dict[str, Any] = {
            "input": message_text,
            "kwargs": {
                name: value
                for name, value in kwargs.items()
                if name not in _TICKET_ARGUMENTS and name not in _MEDIA_ARGUMENTS and value is not None
            },
            "stream": True,
            SLACK_KEY: {
                "team_id": event_context.team_id or "",
                "channel": event_context.channel,
                "thread_ts": event_context.thread_ts,
                "message_ts": event_context.message_ts,
                "owner": event_context.owner,
            },
        }
        if event_context.thread_context is not None:
            payload[SLACK_KEY]["followup"] = True
        if event_context.choice is not None:
            payload[SLACK_KEY]["choice"] = event_context.choice
        if payload_is_queueable(payload):
            payload["scope"] = resolve_queue_scope(
                ctx.entity_id,
                registry,
                agent_os.db,
                None,
                None,
                context_user_id=event_context.user_id,
                session_id=event_context.session_id,
            )
            return payload
        reason = "its run arguments are not plain JSON"
    log_warning(f"Slack turn bypasses the durable queue ({reason}): it runs in this server process and is NOT durable.")
    return None


async def accept_turn(ctx: "SlackContext", event_context: "EventContext", payload: Dict[str, Any]) -> None:
    """Put the turn on the durable queue under its Slack run id, carrying the authority of the caller's scope."""
    result = await aaccept_queued_run(
        queue_worker_for(ctx),
        ctx.entity,
        ctx.entity_type,
        ctx.entity_id,
        run_id=event_context.run_id,
        session_id=event_context.session_id,
        user_id=event_context.user_id,
        payload=payload,
        # A retry runs the turn again from its input, and Super Agent's tools change real things
        max_attempts=1,
        # A second delivery of the same message joins the first one's ticket
        idempotency_key=event_context.run_id,
    )
    if result["reason"] == "queue_full":
        raise RuntimeError("The job queue is full")
    if not result["accepted"] and (result["job"] or {}).get("id") != event_context.run_id:
        raise RuntimeError(f"The job queue did not accept run {event_context.run_id}")


def continue_payload(ctx: "SlackContext", requirements: List["RunRequirement"]) -> Optional[Dict[str, Any]]:
    """The continue block a durable ticket takes for these decisions; None when the entity has no such block."""
    # A Team's ticket rebuilds requirements; an Agent's and a Workflow's take other shapes
    if ctx.entity_type != "team":
        return None
    payload = {"requirements": [requirement.to_dict() for requirement in requirements]}
    return payload if payload_is_queueable(payload) else None


async def cancel_paused_ticket(run_id: str) -> bool:
    """Cancel the durable ticket of a paused run; False when no ticket owns the run, so this process may end it.

    A ticket still running is a worker between its run pausing and parking the ticket, or one on a leg the
    cancel already registered stops: either way it is waited on, for a bounded time, never continued here.
    """
    worker = get_active_queue_worker()
    if worker is None:
        return False
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _PARK_SECONDS
    while True:
        if await worker.acancel_queued(run_id):
            return True
        ticket = await worker.store.get_job(run_id)
        if ticket is None or ticket.get("job_type", "run") != "run":
            return False
        if ticket.get("status") in _ENDED_TICKETS or loop.time() >= deadline:
            return True
        await asyncio.sleep(0.05)


async def cancel_reaches(run_id: str) -> bool:
    """Whether a cancel made in this process reaches the run; False for a ticket only another replica can stop."""
    worker = get_active_queue_worker()
    # The in-memory cancellation manager is seen only by runs of this process
    if worker is None or not isinstance(get_cancellation_manager(), InMemoryRunCancellationManager):
        return True
    ticket = await worker.store.get_job(run_id)
    # A waiting ticket is cancelled in the queue's store, which every replica shares
    return ticket is None or ticket.get("status") != "running" or ticket.get("locked_by") == worker.worker_id


async def steer_reaches(run_id: str) -> bool:
    """Whether a steer held in this process reaches the run; False for a ticket another replica's worker may run."""
    worker = get_active_queue_worker()
    # The in-memory steering manager is read only by runs of this process
    if worker is None or get_steering_manager().reaches_other_processes:
        return True
    ticket = await worker.store.get_job(run_id)
    # A waiting ticket is claimed by a worker of any replica, unless the queue is this process's own
    if ticket is not None and ticket.get("status") == "queued":
        return not getattr(worker.store, "reaches_other_processes", True)
    return ticket is None or ticket.get("status") != "running" or ticket.get("locked_by") == worker.worker_id


async def waits_behind_stop(run_id: str) -> bool:
    """Whether a turn's ticket waits behind a run told to stop, which holds the session until its next step."""
    worker = get_active_queue_worker()
    lookup = getattr(worker.store, "session_blocker", None) if worker is not None else None
    if lookup is None:
        return False
    try:
        blocker = await lookup(run_id)
        return blocker is not None and await ais_cancelled(blocker)
    except Exception:
        # Unread, the turn still waits its turn; only the notice is left out
        return False


def reply_mark(run_id: str, attempt: int) -> Dict[str, Any]:
    """Slack message metadata for the message that ends the reply to one attempt of a turn's ticket."""
    return {"event_type": REPLY_EVENT, "event_payload": {"run_id": run_id, "attempt": attempt}}


async def live_reply_mark(event_context: "EventContext") -> Optional[Dict[str, Any]]:
    """The mark for the outcome this process is about to post; None for a run that is not a queue ticket."""
    worker = get_active_queue_worker()
    if not event_context.queued or worker is None:
        return None
    try:
        ticket = await worker.store.get_job(event_context.run_id)
    except Exception:
        # Unmarked, the outcome may be posted a second time by a sweep, which beats not posting it
        return None
    return reply_mark(event_context.run_id, int(ticket.get("attempt") or 0)) if ticket else None
