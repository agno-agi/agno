"""Slack turns on the durable job queue: accepted as a ticket, run by a queue worker, read from its event stream."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional

from agno.os.job_queue import (
    aaccept_queued_run,
    component_is_queueable,
    payload_is_queueable,
    resolve_queue_scope,
)
from agno.utils.log import log_warning

if TYPE_CHECKING:
    from agno.os.interfaces.slack.context import EventContext, SlackContext
    from agno.run.requirement import RunRequirement

# Run arguments that hold a message's attachments, which a ticket cannot carry yet
_MEDIA_ARGUMENTS = ("files", "images", "videos", "audio")
# Run arguments the ticket names itself, or the worker sets for every run it executes
_TICKET_ARGUMENTS = ("run_id", "session_id", "user_id", "stream", "stream_events", "background")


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
        }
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
