from typing import Any, Dict, List, Optional, Union

from ag_ui.core.types import ToolMessage as AGUIToolMessage

from agno.agent import Agent
from agno.run.base import RunContext, RunStatus
from agno.run.requirement import RunRequirement
from agno.run.team import TeamRunOutput
from agno.session.agent import AgentSession
from agno.session.team import TeamSession
from agno.team.team import Team
from agno.utils.log import log_warning
from agno.utils.string import parse_response_dict_str


def _resolve_confirmation(requirement: RunRequirement, payload: Dict[str, Any], error: Optional[str]) -> None:
    if error or payload.get("accepted") is not True:
        requirement.reject(note=payload.get("note") or error)
    else:
        requirement.confirm()


def _resolve_user_input(requirement: RunRequirement, payload: Dict[str, Any]) -> None:
    values = payload.get("values")
    if not isinstance(values, dict):
        raise ValueError("user_input expects {'values': {...}}")
    requirement.provide_user_input(values)


def _resolve_user_feedback(requirement: RunRequirement, payload: Dict[str, Any]) -> None:
    selections = payload.get("selections")
    if not isinstance(selections, dict) or not all(isinstance(v, list) for v in selections.values()):
        raise ValueError("user_feedback expects {'selections': {question: [labels]}}")
    requirement.provide_user_feedback(selections)


def _resolve_external_execution(requirement: RunRequirement, content: str, error: Optional[str]) -> None:
    if error and requirement.tool_execution:
        requirement.tool_execution.tool_call_error = True
    requirement.set_external_execution_result(error or content)


def _tool_message_text(tool_message: AGUIToolMessage) -> str:
    # ag-ui-protocol 1.0 lets a tool result be a list of content parts; only its text can answer a pause.
    content = tool_message.content
    if isinstance(content, str):
        return content
    dropped = sorted({part.type for part in content if part.type != "text"})
    if dropped:
        log_warning(f"Tool result {tool_message.tool_call_id}: ignoring {', '.join(dropped)} parts, using its text")
    return "\n".join(part.text for part in content if part.type == "text")


def resolve_requirements_from_tool_messages(
    requirements: List[RunRequirement],
    tool_messages: List[AGUIToolMessage],
) -> List[RunRequirement]:
    tool_message_by_call_id = {msg.tool_call_id: msg for msg in tool_messages}

    for requirement in requirements:
        if requirement.is_resolved():
            continue

        tool_exec = requirement.tool_execution
        if not tool_exec or not tool_exec.tool_call_id:
            continue

        tool_message = tool_message_by_call_id.get(tool_exec.tool_call_id)
        if tool_message is None:
            continue
        content = _tool_message_text(tool_message)

        # External execution: raw content, no JSON parsing
        if requirement.pause_type == "external_execution":
            _resolve_external_execution(requirement, content, tool_message.error)
            continue

        # Structured pause types: parse JSON payload
        parsed = parse_response_dict_str(content)
        payload: Dict[str, Any] = parsed if isinstance(parsed, dict) else {}

        if requirement.pause_type == "confirmation":
            _resolve_confirmation(requirement, payload, tool_message.error)
        elif requirement.pause_type == "user_input":
            _resolve_user_input(requirement, payload)
        elif requirement.pause_type == "user_feedback":
            _resolve_user_feedback(requirement, payload)

    return requirements


def ensure_requirements_resolved(requirements: List[RunRequirement]) -> None:
    """Guard: raise if any requirement is still unresolved after merging tool messages.

    A partial resume (some tools answered, some not) must fail loud here rather than
    reach dispatch where unanswered confirmation tools are silently rejected.
    """
    unresolved = [r for r in requirements if not r.is_resolved()]
    if unresolved:
        ids = [r.tool_execution.tool_call_id for r in unresolved if r.tool_execution]
        raise ValueError(f"Partial resume: requirements {ids} still unresolved")


def _find_paused_run(
    session: Union[AgentSession, TeamSession],
    tool_messages: List[AGUIToolMessage],
    is_team: bool,
):
    incoming_call_ids = {msg.tool_call_id for msg in tool_messages}

    for run in session.runs or []:
        if is_team and not isinstance(run, TeamRunOutput):
            continue
        if run.status != RunStatus.paused:
            continue
        for req in run.requirements or []:
            if req.tool_execution and req.tool_execution.tool_call_id in incoming_call_ids:
                # The resume flow writes the user's answers into this run's
                # requirements before continuing it. History run objects are
                # shared between session reads, so the resume works on a copy
                # of its own.
                from copy import deepcopy

                return deepcopy(run)

    return None


async def find_resume_target_run_id(
    entity: Any,
    session_id: str,
    tool_messages: List[AGUIToolMessage],
) -> Optional[str]:
    """The id of the paused run these tool results would resume, or None when there is none.

    Read-only lookup for the route's admission gates, which must decide BEFORE the response
    stream opens (a refusal inside the stream is an event, not a 403). Deliberately tolerant:
    a remote entity, a missing db, an unknown session or no matching paused run all answer
    None, and :func:`resume_paused_run` then raises its own precise error inside the stream
    exactly as before."""
    if not isinstance(entity, (Agent, Team)) or not entity.db:
        return None
    session = await entity.aget_session(session_id=session_id)
    if not isinstance(session, (AgentSession, TeamSession)):
        return None
    paused_run = _find_paused_run(session, tool_messages, is_team=isinstance(entity, Team))
    return paused_run.run_id if paused_run else None


async def resume_paused_run(
    entity: Union[Agent, Team],
    session_id: str,
    tool_messages: List[AGUIToolMessage],
    run_context: RunContext,
    run_kwargs: dict,
):
    if not isinstance(entity, (Agent, Team)):
        raise ValueError("Frontend tool resume requires a local Agent or Team")
    if not entity.db:
        raise ValueError("Frontend tool resume requires a database")

    session = await entity.aget_session(session_id=session_id)
    if not session:
        raise ValueError(f"Session {session_id} not found")
    if not isinstance(session, (AgentSession, TeamSession)):
        raise ValueError(f"Session {session_id} is not a valid session type")

    paused_run = _find_paused_run(session, tool_messages, is_team=isinstance(entity, Team))
    if not paused_run:
        raise ValueError(f"No paused run matching the provided tool results found in session {session_id}")
    if not paused_run.requirements:
        raise ValueError(f"Run {paused_run.run_id} has no requirements to resume")
    if isinstance(entity, Team):
        from agno.os.authz.run_context import require_routine_authority
        from agno.run.authorization import current_authorization

        # A team run that a Company Routine started continues only under the Routine's authority.
        require_routine_authority(paused_run, current_authorization())

    requirements = resolve_requirements_from_tool_messages(paused_run.requirements, tool_messages)

    if paused_run.run_id:
        run_context.run_id = paused_run.run_id

    # Inline-door admission gate (see agno.os.job_queue): a durable ticket
    # owns this run's continuation - AG-UI must not execute it inline while
    # an HTTP durable continue CASes the ticket. 409/503 HTTPException raises
    # into the AG-UI route.
    from agno.os.job_queue import araise_if_ticket_owns_continue, get_active_queue_worker

    await araise_if_ticket_owns_continue(
        get_active_queue_worker(),
        paused_run.run_id,
        component_type="team" if isinstance(entity, Team) else "agent",
        component_id=getattr(entity, "id", None),
    )

    inner = entity.acontinue_run(  # type: ignore
        run_id=paused_run.run_id,
        session_id=session_id,
        requirements=requirements,
        stream=True,
        stream_events=True,
        run_context=run_context,
        **run_kwargs,
    )

    run_id = paused_run.run_id

    async def _stream_then_sync():
        # Status-only stream sync after the continue is consumed (parity with
        # the REST continue doors): a formerly-queued/streamed run's stream
        # view must stop saying PAUSED once the continue settles - otherwise
        # every later /resume replays the stale paused snapshot, and on Redis
        # the pausing replica's TTL refresher keeps those keys alive
        # indefinitely. only_if_tracked leaves never-streamed runs alone; a
        # re-paused continue re-parks the stream as PAUSED. Best-effort: a
        # stream-backend failure must not fail the AG-UI response.
        import contextlib

        from agno.os.utils import acomplete_continue_stream

        try:
            async for chunk in inner:
                yield chunk
        finally:
            with contextlib.suppress(Exception):
                await acomplete_continue_stream(entity, run_id, session_id, only_if_tracked=True)

    return _stream_then_sync()
