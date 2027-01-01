"""Approval record creation and resolution gating for HITL tool runs."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set
from uuid import uuid4

from agno.run.base import RunStatus
from agno.utils.dttm import now_epoch_s
from agno.utils.log import log_debug, log_warning


def _get_pause_type(tool_execution: Any) -> str:
    """Determine the pause type from a tool execution's HITL flags."""
    if getattr(tool_execution, "requires_user_input", False):
        return "user_input"
    if getattr(tool_execution, "external_execution_required", False):
        return "external_execution"
    return "confirmation"


def _get_first_approval_tool(tools: Optional[List[Any]], requirements: Optional[List[Any]] = None) -> Any:
    """Return the first tool execution that has approval_type set."""
    if tools:
        for tool in tools:
            if getattr(tool, "approval_type", None) is not None:
                return tool
    if requirements:
        for req in requirements:
            te = getattr(req, "tool_execution", None)
            if te and getattr(te, "approval_type", None) is not None:
                return te
    return None


def _has_approval_requirement(tools: Optional[List[Any]], requirements: Optional[List[Any]] = None) -> bool:
    """Check if any tool execution has approval_type='required'.

    Checks both run_response.tools (agent-level) and run_response.requirements
    (team-level, where member tools are propagated via requirements).
    """
    candidates = list(tools or []) + [getattr(r, "tool_execution", None) for r in requirements or []]
    # Any required tool counts, not just the first approval tool: an audit tool
    # called earlier in the run must not hide a later required one.
    return any(getattr(t, "approval_type", None) == "required" for t in candidates if t is not None)


def _stamp_approval_id_on_tools(
    tools: Optional[List[Any]], requirements: Optional[List[Any]], approval_id: str
) -> None:
    """Stamp approval_id on every required tool that has none yet.

    Audit tools are left alone: they never resolve through a required record, and
    a shared id would let a lookup by approval_id pick the audit tool instead.
    """
    if tools:
        for tool in tools:
            if getattr(tool, "approval_type", None) == "required" and getattr(tool, "approval_id", None) is None:
                tool.approval_id = approval_id
    if requirements:
        for req in requirements:
            te = getattr(req, "tool_execution", None)
            if te and getattr(te, "approval_type", None) == "required" and getattr(te, "approval_id", None) is None:
                te.approval_id = approval_id


def _unstamped_approval_tools(tools: Optional[List[Any]], requirements: Optional[List[Any]]) -> List[Any]:
    """Required-approval tools that carry no approval_id yet: the tools raised by the current pause.

    run_response.tools and run_response.requirements accumulate across every pause
    of a run, so a tool stamped at an earlier pause (and possibly already approved
    and executed) must not stand in for a tool raised by a later pause.
    """
    result: List[Any] = []
    seen_ids: Set[str] = set()
    candidates = list(tools or []) + [getattr(r, "tool_execution", None) for r in requirements or []]
    for t in candidates:
        if t is None or getattr(t, "approval_type", None) != "required" or getattr(t, "approval_id", None) is not None:
            continue
        tcid = getattr(t, "tool_call_id", None)
        if any(r is t for r in result) or (tcid is not None and tcid in seen_ids):
            continue
        result.append(t)
        if tcid is not None:
            seen_ids.add(tcid)
    return result


def _is_pending_tool(tool_execution: Any, pending_tools: List[Any]) -> bool:
    """Whether the tool execution is one of pending_tools, by identity or by tool_call_id.

    After a DB reload, run_response.tools and the requirements hold distinct
    copies of the same tool call, so identity alone misses the requirement's copy.
    """
    tcid = getattr(tool_execution, "tool_call_id", None)
    return any(
        p is tool_execution or (tcid is not None and getattr(p, "tool_call_id", None) == tcid) for p in pending_tools
    )


def _belongs_to_current_pause(req: Any, pending_tools: List[Any]) -> bool:
    """Whether a requirement belongs in the record created for the current pause.

    That is the pending approval tools, plus HITL tools without approval paused
    in the same turn (still unresolved). Requirements resolved at earlier pauses
    of the run are left out.
    """
    te = getattr(req, "tool_execution", None)
    if te is None:
        return False
    if _is_pending_tool(te, pending_tools):
        return True
    is_resolved = getattr(req, "is_resolved", None)
    return getattr(te, "approval_type", None) is None and callable(is_resolved) and not is_resolved()


def _build_approval_dict(
    run_response: Any,
    agent_id: Optional[str] = None,
    agent_name: Optional[str] = None,
    team_id: Optional[str] = None,
    team_name: Optional[str] = None,
    workflow_id: Optional[str] = None,
    workflow_name: Optional[str] = None,
    user_id: Optional[str] = None,
    schedule_id: Optional[str] = None,
    schedule_run_id: Optional[str] = None,
    pending_tools: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Build the approval record dict from run response and context.

    When pending_tools is given, the record covers only the current pause: the
    pending approval tools and any unresolved HITL tools paused alongside them,
    so a record created at a later pause never describes a tool resolved at an
    earlier one.
    """
    # Determine source type
    source_type = "agent"
    source_name = agent_name
    if team_id:
        source_type = "team"
        source_name = team_name
    elif workflow_id:
        source_type = "workflow"
        source_name = workflow_name

    # Serialize requirements
    requirements_data: Optional[List[Dict[str, Any]]] = None
    if hasattr(run_response, "requirements") and run_response.requirements:
        requirements_data = []
        for req in run_response.requirements:
            if pending_tools is not None and not _belongs_to_current_pause(req, pending_tools):
                continue
            if hasattr(req, "to_dict"):
                requirements_data.append(req.to_dict())
            elif isinstance(req, dict):
                requirements_data.append(req)

    # Find the first approval tool to extract pause_type, tool_name, tool_args
    tools = getattr(run_response, "tools", None)
    requirements = getattr(run_response, "requirements", None)
    first_tool = pending_tools[0] if pending_tools else _get_first_approval_tool(tools, requirements)

    pause_type = _get_pause_type(first_tool) if first_tool else "confirmation"
    tool_name = getattr(first_tool, "tool_name", None) if first_tool else None
    tool_args = getattr(first_tool, "tool_args", None) if first_tool else None

    # Build context with tool names for UI display.
    tool_names: List[str] = []
    if pending_tools:
        tool_names = [t.tool_name for t in pending_tools if getattr(t, "tool_name", None)]
    elif hasattr(run_response, "requirements") and run_response.requirements:
        for req in run_response.requirements:
            te = getattr(req, "tool_execution", None)
            if te and getattr(te, "approval_type", None) is not None:
                name = getattr(te, "tool_name", None)
                if name:
                    tool_names.append(name)
    # Fallback: extract from run_response.tools
    if not tool_names and tools:
        for t in tools:
            if hasattr(t, "tool_name") and t.tool_name:
                tool_names.append(t.tool_name)

    context: Dict[str, Any] = {}
    if tool_names:
        context["tool_names"] = tool_names
    if source_name:
        context["source_name"] = source_name
    from agno.db.schemas.scheduler import COMPANY_TASK_METADATA_KEY

    task_id = (getattr(run_response, "metadata", None) or {}).get(COMPANY_TASK_METADATA_KEY)
    if task_id:
        context["company_task_id"] = task_id

    return {
        "id": str(uuid4()),
        "run_id": getattr(run_response, "run_id", None) or str(uuid4()),
        "session_id": getattr(run_response, "session_id", None) or "",
        "status": "pending",
        "approval_type": "required",
        "pause_type": pause_type,
        "tool_name": tool_name,
        "tool_args": tool_args,
        "source_type": source_type,
        "agent_id": agent_id,
        "team_id": team_id,
        "workflow_id": workflow_id,
        "user_id": user_id,
        "schedule_id": schedule_id,
        "schedule_run_id": schedule_run_id,
        "source_name": source_name,
        "requirements": requirements_data,
        "context": context if context else None,
        "resolved_by": None,
        "resolved_at": None,
        "created_at": now_epoch_s(),
        "updated_at": None,
        # Run status is PAUSED when the approval is created (run is paused waiting for approval)
        "run_status": RunStatus.paused.value,
    }


def create_approval_from_pause(
    db: Any,
    run_response: Any,
    agent_id: Optional[str] = None,
    agent_name: Optional[str] = None,
    team_id: Optional[str] = None,
    team_name: Optional[str] = None,
    workflow_id: Optional[str] = None,
    workflow_name: Optional[str] = None,
    user_id: Optional[str] = None,
    schedule_id: Optional[str] = None,
    schedule_run_id: Optional[str] = None,
) -> Optional[str]:
    """Create an approval record when a run pauses for a tool with approval_type set.

    Returns the approval_id if a record was created, None otherwise.
    Silently returns None if no approval requirement is found or if DB doesn't support approvals.
    """
    if db is None:
        return None

    tools = getattr(run_response, "tools", None)
    requirements = getattr(run_response, "requirements", None)
    if not _has_approval_requirement(tools, requirements):
        return None

    # Every required tool already carries a record (the pause hook fired twice):
    # nothing new to approve. A tool raised by a later pause of the same run has
    # no approval_id yet and gets a record of its own.
    pending_tools = _unstamped_approval_tools(tools, requirements)
    if not pending_tools:
        for t in reversed(tools or []):
            if getattr(t, "approval_type", None) == "required" and getattr(t, "approval_id", None) is not None:
                return getattr(t, "approval_id", None)
        return None

    try:
        approval_data = _build_approval_dict(
            run_response,
            agent_id=agent_id,
            agent_name=agent_name,
            team_id=team_id,
            team_name=team_name,
            workflow_id=workflow_id,
            workflow_name=workflow_name,
            user_id=user_id,
            schedule_id=schedule_id,
            schedule_run_id=schedule_run_id,
            pending_tools=pending_tools,
        )
        db.create_approval(approval_data)
        approval_id: str = approval_data["id"]
        # Stamp the approval_id on all tools with approval_type
        _stamp_approval_id_on_tools(tools, requirements, approval_id)
        log_debug(f"Created approval {approval_id} for run {approval_data['run_id']}")
        return approval_id
    except NotImplementedError:
        pass
    except Exception as e:
        log_warning(f"Error creating approval record (sync): {str(e)}")
    return None


async def acreate_approval_from_pause(
    db: Any,
    run_response: Any,
    agent_id: Optional[str] = None,
    agent_name: Optional[str] = None,
    team_id: Optional[str] = None,
    team_name: Optional[str] = None,
    workflow_id: Optional[str] = None,
    workflow_name: Optional[str] = None,
    user_id: Optional[str] = None,
    schedule_id: Optional[str] = None,
    schedule_run_id: Optional[str] = None,
) -> Optional[str]:
    """Async variant of create_approval_from_pause.

    Returns the approval_id if a record was created, None otherwise.
    """
    if db is None:
        return None

    tools = getattr(run_response, "tools", None)
    requirements = getattr(run_response, "requirements", None)
    if not _has_approval_requirement(tools, requirements):
        return None

    # Every required tool already carries a record (the pause hook fired twice):
    # nothing new to approve. A tool raised by a later pause of the same run has
    # no approval_id yet and gets a record of its own.
    pending_tools = _unstamped_approval_tools(tools, requirements)
    if not pending_tools:
        for t in reversed(tools or []):
            if getattr(t, "approval_type", None) == "required" and getattr(t, "approval_id", None) is not None:
                return getattr(t, "approval_id", None)
        return None

    try:
        approval_data = _build_approval_dict(
            run_response,
            agent_id=agent_id,
            agent_name=agent_name,
            team_id=team_id,
            team_name=team_name,
            workflow_id=workflow_id,
            workflow_name=workflow_name,
            user_id=user_id,
            schedule_id=schedule_id,
            schedule_run_id=schedule_run_id,
            pending_tools=pending_tools,
        )
        # Try async first, fall back to sync
        create_fn = getattr(db, "create_approval", None)
        if create_fn is None:
            return None
        from inspect import iscoroutinefunction

        if iscoroutinefunction(create_fn):
            await create_fn(approval_data)
        else:
            create_fn(approval_data)
        approval_id: str = approval_data["id"]
        # Stamp the approval_id on all tools with approval_type
        _stamp_approval_id_on_tools(tools, requirements, approval_id)
        log_debug(f"Created approval {approval_id} for run {approval_data['run_id']}")
        return approval_id
    except NotImplementedError:
        pass
    except Exception as e:
        log_warning(f"Error creating approval record (async): {str(e)}")
    return None


def create_audit_approval(
    db: Any,
    tool_execution: Any,
    run_response: Any,
    status: str,  # "approved" or "rejected"
    agent_id: Optional[str] = None,
    agent_name: Optional[str] = None,
    team_id: Optional[str] = None,
    team_name: Optional[str] = None,
    user_id: Optional[str] = None,
) -> None:
    """Create an audit approval record AFTER a HITL interaction resolves.

    Unlike create_approval_from_pause (which creates a 'pending' record before resolution),
    this creates a completed record (status='approved'/'rejected') for audit logging.
    Only called for tools with approval_type='audit'.
    """
    if db is None:
        return
    try:
        source_type = "agent"
        source_name = agent_name
        if team_id:
            source_type = "team"
            source_name = team_name

        tool_name = getattr(tool_execution, "tool_name", None)
        tool_args = getattr(tool_execution, "tool_args", None)
        pause_type = _get_pause_type(tool_execution)

        context: Dict[str, Any] = {}
        if tool_name:
            context["tool_names"] = [tool_name]
        if source_name:
            context["source_name"] = source_name

        approval_data = {
            "id": str(uuid4()),
            "run_id": getattr(run_response, "run_id", None) or str(uuid4()),
            "session_id": getattr(run_response, "session_id", None) or "",
            "status": status,
            "approval_type": "audit",
            "pause_type": pause_type,
            "tool_name": tool_name,
            "tool_args": tool_args,
            "source_type": source_type,
            "agent_id": agent_id,
            "team_id": team_id,
            "user_id": user_id,
            "source_name": source_name,
            "context": context if context else None,
            "resolved_at": now_epoch_s(),
            "created_at": now_epoch_s(),
            "updated_at": None,
        }
        db.create_approval(approval_data)
        log_debug(f"Audit approval {approval_data['id']} for tool {tool_name}")
    except NotImplementedError:
        pass
    except Exception as e:
        log_warning(f"Error creating audit approval record (sync): {str(e)}")


# ---------------------------------------------------------------------------
# Approval gate: enforce external resolution before continue
# ---------------------------------------------------------------------------


def _refuse_rejected_call(tool: Any) -> None:
    """Refuse a rejected user-input or external-execution call."""
    tool.confirmed = False
    # A call paused mid-call is declined by its own tool, which resumes to tell its server
    if getattr(tool, "pause_source", None):
        return
    tool.answered = True
    tool.requires_user_input = False
    tool.external_execution_required = False
    tool.requires_confirmation = True


# Where an approver's edited arguments sit in resolution_data: {tool_call_id: {argument: value}}.
EDITED_TOOL_ARGS_KEY = "tool_args"


def _tool_value(tool: Any, name: str) -> Any:
    return tool.get(name) if isinstance(tool, dict) else getattr(tool, name, None)


def _takes_edited_args(tool: Any) -> bool:
    """Only an approval that waits on a plain confirmation: user input and external results have their own data."""
    return bool(
        _tool_value(tool, "approval_type") == "required"
        and _tool_value(tool, "requires_confirmation")
        and not _tool_value(tool, "requires_user_input")
        and not _tool_value(tool, "external_execution_required")
    )


def edited_tool_args(tool: Any, resolution_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The arguments an approver changed for this tool call, as stored on its approval.

    Only the arguments the call already has are taken: anything else in the edit is left out.
    The tool is a ToolExecution or its stored dict.
    """
    edits = (resolution_data or {}).get(EDITED_TOOL_ARGS_KEY)
    call_id = _tool_value(tool, "tool_call_id")
    if not isinstance(edits, dict) or call_id is None or not isinstance(edits.get(call_id), dict):
        return {}
    if not _takes_edited_args(tool):
        return {}
    current = _tool_value(tool, "tool_args") or {}
    return {name: value for name, value in edits[call_id].items() if name in current}


def check_edited_tool_args(
    approval: Dict[str, Any], status: str, resolution_data: Optional[Dict[str, Any]]
) -> Optional[str]:
    """Why the edited arguments in resolution_data cannot be taken for this approval, or None."""
    edits = (resolution_data or {}).get(EDITED_TOOL_ARGS_KEY)
    if edits is None:
        return None
    tools = [(requirement or {}).get("tool_execution") or {} for requirement in approval.get("requirements") or []]
    # A user-input field with the same name takes its flat answer under this key: that is an answer, not an edit.
    if any(
        tool.get("requires_user_input")
        and any(
            isinstance(field, dict) and field.get("name") == EDITED_TOOL_ARGS_KEY
            for field in tool.get("user_input_schema") or []
        )
        for tool in tools
    ):
        return None
    if not isinstance(edits, dict) or not all(isinstance(args, dict) for args in edits.values()):
        return "tool_args must map a tool call id to the arguments to change"
    if not edits:
        return None
    if status != "approved":
        return "Arguments can only be edited when the approval is approved"
    calls = {tool["tool_call_id"]: tool for tool in tools if tool.get("tool_call_id")}
    for call_id, args in edits.items():
        if call_id not in calls:
            return f"Tool call '{call_id}' is not part of this approval"
        if not _takes_edited_args(calls[call_id]):
            return f"Tool call '{call_id}' waits on more than a confirmation, so its arguments cannot be edited"
        unknown = sorted(set(args) - set(calls[call_id].get("tool_args") or {}))
        if unknown:
            return f"Tool call '{call_id}' has no argument named {', '.join(unknown)}"
    return None


def _apply_approval_to_tools(tools: List[Any], approval_status: str, resolution_data: Optional[Dict[str, Any]]) -> None:
    """Apply approval resolution status to tools that require approval.

    For 'approved': sets confirmed=True, applies resolution_data to user_input/external_execution fields.
    For 'rejected': sets confirmed=False, and refuses a user-input or external-execution call.
    """
    for tool in tools:
        if getattr(tool, "approval_type", None) != "required":
            continue

        if approval_status == "approved":
            # An admin approval cannot override the caller's explicit rejection.
            if getattr(tool, "requires_confirmation", False) and getattr(tool, "confirmed", None) is not False:
                tool.confirmed = True
                edits = edited_tool_args(tool, resolution_data)
                if edits:
                    # A null edit removes the argument: an optional one takes its default, and a required one
                    # fails the call instead of running it with None.
                    merged = {**(tool.tool_args or {}), **edits}
                    tool.tool_args = {
                        name: value for name, value in merged.items() if value is not None or name not in edits
                    }

            # User input tools: apply resolution_data values to user_input_schema
            if getattr(tool, "requires_user_input", False) and resolution_data:
                values = resolution_data.get("values", resolution_data)
                for ufield in tool.user_input_schema or []:
                    if ufield.name in values:
                        ufield.value = values[ufield.name]

            # External execution tools: apply resolution_data result
            if getattr(tool, "external_execution_required", False) and resolution_data:
                if "result" in resolution_data:
                    tool.result = resolution_data["result"]

        elif approval_status == "rejected":
            if getattr(tool, "requires_confirmation", False):
                tool.confirmed = False
            if getattr(tool, "requires_user_input", False) or getattr(tool, "external_execution_required", False):
                _refuse_rejected_call(tool)


def _get_approval_for_run(db: Any, run_id: str) -> Optional[Dict[str, Any]]:
    """Look up the most recent 'required' approval for a run_id (sync)."""
    try:
        approvals, _ = db.get_approvals(run_id=run_id, approval_type="required", limit=1)
        return approvals[0] if approvals else None
    except (NotImplementedError, Exception):
        return None


async def _aget_approval_for_run(db: Any, run_id: str) -> Optional[Dict[str, Any]]:
    """Look up the most recent 'required' approval for a run_id (async)."""
    try:
        get_fn = getattr(db, "get_approvals", None)
        if get_fn is None:
            return None
        from inspect import iscoroutinefunction

        if iscoroutinefunction(get_fn):
            approvals, _ = await get_fn(run_id=run_id, approval_type="required", limit=1)
        else:
            approvals, _ = get_fn(run_id=run_id, approval_type="required", limit=1)
        return approvals[0] if approvals else None
    except (NotImplementedError, Exception):
        return None


def _collect_all_run_ids(run_id: str, run_response: Any) -> List[str]:
    """Gather all candidate run_ids when looking up an approval record.

    Approvals may be stored under the team's run_id (team-level tools) or a
    member agent's run_id (member-level tools where the agent created the
    approval before the team propagated the pause). This returns the team
    run_id first, followed by any member_run_id values from the requirements,
    so the lookup can try each until a match is found.
    """
    ids = [run_id]
    for req in getattr(run_response, "requirements", None) or []:
        mid = getattr(req, "member_run_id", None)
        if mid and mid not in ids:
            ids.append(mid)
    return ids


def _collect_all_approval_tools(run_response: Any) -> List[Any]:
    """Collect all tool executions that carry an approval_type from the run response.

    Searches both run_response.tools (team-level tools) and
    run_response.requirements[*].tool_execution (member-level tools propagated
    via _propagate_member_pause). Deduplicates by tool_call_id.
    """
    result: List[Any] = []
    for t in getattr(run_response, "tools", None) or []:
        if getattr(t, "approval_type", None) is not None:
            result.append(t)
    for req in getattr(run_response, "requirements", None) or []:
        te = getattr(req, "tool_execution", None)
        if te and getattr(te, "approval_type", None) is not None:
            # Dedupe by object identity: after a DB reload, run_response.tools
            # and the requirement hold DISTINCT copies of the same tool call,
            # and the resolution must land on both.
            if not any(r is te for r in result):
                result.append(te)
    return result


_AMBIGUOUS_OWNER = "__ambiguous_owner__"


def _member_run_id_for_tool(run_response: Any, tool: Any) -> Optional[str]:
    """The member run_id that owns this tool execution, if it came in via a requirement.

    An identity match is authoritative. A value match (tool_call_id + tool_name)
    that fits requirements of MORE THAN ONE member is ambiguous and returns
    _AMBIGUOUS_OWNER, so the tool resolves no record and the continue blocks:
    provider-local tool_call_ids can collide across members, and a wrong owner
    would let one member's approval execute another member's tool."""
    value_matches: List[str] = []
    for req in getattr(run_response, "requirements", None) or []:
        te = getattr(req, "tool_execution", None)
        if te is None:
            continue
        if te is tool:
            return getattr(req, "member_run_id", None)
        if (
            getattr(te, "tool_call_id", None) is not None
            and getattr(te, "tool_call_id", None) == getattr(tool, "tool_call_id", None)
            and getattr(te, "tool_name", None) == getattr(tool, "tool_name", None)
        ):
            mid = getattr(req, "member_run_id", None)
            if mid:
                value_matches.append(mid)
    distinct = set(value_matches)
    if len(distinct) > 1:
        return _AMBIGUOUS_OWNER
    if value_matches:
        return value_matches[0]
    return None


def _record_names_other_tools(record: Optional[Dict[str, Any]], tool: Any) -> bool:
    """True when the record lists the tool calls it covers and this tool is not among them."""
    tcid = getattr(tool, "tool_call_id", None)
    if record is None or tcid is None:
        return False
    named = [
        (r.get("tool_execution") or {}).get("tool_call_id")
        for r in record.get("requirements") or []
        if isinstance(r, dict) and isinstance(r.get("tool_execution"), dict)
    ]
    named = [n for n in named if n is not None]
    return bool(named) and tcid not in named


def _group_tools_by_approval(db: Any, run_id: str, run_response: Any, tools: List[Any]) -> List[tuple]:
    """Pair every approval tool with ITS OWN approval record.

    Each paused member creates its own approval record, so one record must not
    speak for another member's tool. Resolution order per tool:
      1. the approval_id stamped on the tool execution at pause time,
      2. the owning member_run_id,
      3. the run-level lookup (team run_id first, then any member run_id),
         which serves tools carrying no approval_id and no owning member run.
    """
    cache: Dict[str, Optional[Dict[str, Any]]] = {}
    fallback_used = False
    fallback: Optional[Dict[str, Any]] = None
    pairs: List[tuple] = []
    for tool in tools:
        record: Optional[Dict[str, Any]] = None
        aid = getattr(tool, "approval_id", None)
        if aid:
            if aid not in cache:
                try:
                    cache[aid] = db.get_approval(aid)
                except (NotImplementedError, Exception):
                    cache[aid] = None
            record = cache[aid]
        mid: Optional[str] = None
        if record is None:
            mid = _member_run_id_for_tool(run_response, tool)
            if mid == _AMBIGUOUS_OWNER:
                # No record can be paired safely; the continue blocks.
                pairs.append((tool, None))
                continue
            if mid:
                key = f"run:{mid}"
                if key not in cache:
                    cache[key] = _get_approval_for_run(db, mid)
                # The member run's latest record covers only the calls it names:
                # once a later call's own record is gone, an earlier call's
                # approval must not execute it.
                record = None if _record_names_other_tools(cache[key], tool) else cache[key]
        if record is None and aid and not mid:
            # A tool whose stamped record is gone and that owns no member run
            # resolves within its own run only: a record re-issued under this
            # run id counts, a sibling member's record never does.
            key = f"run:{run_id}"
            if key not in cache:
                cache[key] = _get_approval_for_run(db, run_id)
            record = None if _record_names_other_tools(cache[key], tool) else cache[key]
        if record is None and not aid and not mid:
            # The run-level lookup serves only tools with no scoped identity.
            # A tool whose own record is gone stays unresolved: pairing it with
            # a sibling's record would let that sibling's approval execute it.
            if not fallback_used:
                fallback_used = True
                for rid in _collect_all_run_ids(run_id, run_response):
                    fallback = _get_approval_for_run(db, rid)
                    if fallback is not None:
                        break
            # A record that names its tool calls covers only those calls: an
            # approval for one call never executes a different call.
            record = None if _record_names_other_tools(fallback, tool) else fallback
        pairs.append((tool, record))
    return pairs


async def _agroup_tools_by_approval(db: Any, run_id: str, run_response: Any, tools: List[Any]) -> List[tuple]:
    """Async variant of _group_tools_by_approval."""
    from inspect import iscoroutinefunction

    cache: Dict[str, Optional[Dict[str, Any]]] = {}
    fallback_used = False
    fallback: Optional[Dict[str, Any]] = None
    pairs: List[tuple] = []
    get_one = getattr(db, "get_approval", None)
    for tool in tools:
        record: Optional[Dict[str, Any]] = None
        aid = getattr(tool, "approval_id", None)
        if aid and get_one is not None:
            if aid not in cache:
                try:
                    cache[aid] = await get_one(aid) if iscoroutinefunction(get_one) else get_one(aid)
                except (NotImplementedError, Exception):
                    cache[aid] = None
            record = cache[aid]
        mid: Optional[str] = None
        if record is None:
            mid = _member_run_id_for_tool(run_response, tool)
            if mid == _AMBIGUOUS_OWNER:
                # No record can be paired safely; the continue blocks.
                pairs.append((tool, None))
                continue
            if mid:
                key = f"run:{mid}"
                if key not in cache:
                    cache[key] = await _aget_approval_for_run(db, mid)
                # The member run's latest record covers only the calls it names:
                # once a later call's own record is gone, an earlier call's
                # approval must not execute it.
                record = None if _record_names_other_tools(cache[key], tool) else cache[key]
        if record is None and aid and not mid:
            # A tool whose stamped record is gone and that owns no member run
            # resolves within its own run only: a record re-issued under this
            # run id counts, a sibling member's record never does.
            key = f"run:{run_id}"
            if key not in cache:
                cache[key] = await _aget_approval_for_run(db, run_id)
            record = None if _record_names_other_tools(cache[key], tool) else cache[key]
        if record is None and not aid and not mid:
            # The run-level lookup serves only tools with no scoped identity.
            # A tool whose own record is gone stays unresolved: pairing it with
            # a sibling's record would let that sibling's approval execute it.
            if not fallback_used:
                fallback_used = True
                for rid in _collect_all_run_ids(run_id, run_response):
                    fallback = await _aget_approval_for_run(db, rid)
                    if fallback is not None:
                        break
            # A record that names its tool calls covers only those calls: an
            # approval for one call never executes a different call.
            record = None if _record_names_other_tools(fallback, tool) else fallback
        pairs.append((tool, record))
    return pairs


def _sync_requirements_after_approval(run_response: Any, approval_status: str, only_tool: Any = None) -> None:
    """Mirror an applied approval resolution onto the RunRequirement objects.

    _apply_approval_to_tools writes ToolExecution fields only, while a
    requirement's needs_* properties read `answered`, `confirmation` and
    `external_execution_result`. A requirement counts as answered only when
    every user-input field carries a value, the same rule as
    RunRequirement.provide_user_input.
    """
    for req in getattr(run_response, "requirements", None) or []:
        te = getattr(req, "tool_execution", None)
        if te is None or getattr(te, "approval_type", None) != "required":
            continue
        if only_tool is not None and te is not only_tool:
            continue
        if approval_status == "approved":
            if getattr(te, "requires_confirmation", False) and te.confirmed is True:
                req.confirmation = True
            if getattr(te, "requires_user_input", False):
                fields = te.user_input_schema or []
                if req.user_input_schema is not None and req.user_input_schema is not fields:
                    by_name = {f.name: f.value for f in fields}
                    for rf in req.user_input_schema:
                        if rf.name in by_name:
                            rf.value = by_name[rf.name]
                if all(f.is_filled for f in fields):
                    te.answered = True
            if getattr(te, "external_execution_required", False) and te.result is not None:
                req.external_execution_result = te.result
        elif approval_status == "rejected":
            if getattr(te, "requires_user_input", False) or getattr(te, "external_execution_required", False):
                _refuse_rejected_call(te)
            if te.confirmed is False:
                req.confirmation = False


def _calls_that_already_ran(run_response: Any) -> List[Any]:
    """The run's own tool calls that ran at an earlier pause.

    A call counts only when it has a result AND the run's stored messages hold a
    tool message for it. A continue payload can put a result on a tool execution,
    but it cannot add a tool message, so a call cannot skip the gate by claiming
    it ran. External-execution calls never count: a client-supplied result is how
    they run, so it must still pass the gate.
    """
    tool_message_ids = {
        getattr(m, "tool_call_id", None)
        for m in getattr(run_response, "messages", None) or []
        if getattr(m, "role", None) == "tool" and getattr(m, "tool_call_id", None)
    }
    return [
        t
        for t in getattr(run_response, "tools", None) or []
        if getattr(t, "result", None) is not None
        and not getattr(t, "external_execution_required", False)
        and getattr(t, "tool_call_id", None) in tool_message_ids
    ]


def _is_copy_of(tool: Any, other: Any) -> bool:
    """Same tool call by id, name and arguments: ids alone can repeat across turns."""
    return (
        getattr(tool, "tool_call_id", None) is not None
        and getattr(tool, "tool_call_id", None) == getattr(other, "tool_call_id", None)
        and getattr(tool, "tool_name", None) == getattr(other, "tool_name", None)
        and getattr(tool, "tool_args", None) == getattr(other, "tool_args", None)
    )


def _tools_to_gate(run_response: Any) -> List[Any]:
    """Required tools this continue still has to resolve.

    Audit tools never get a required record: their record is written after the
    HITL interaction resolves. Calls that already ran are skipped: there is
    nothing left to approve, and their record may since have been deleted. That
    covers the requirement's out-of-date copy of such a call (no result), matched
    by id, name and arguments. A member's call stays gated, as provider-local
    tool_call_ids can collide across members.
    """
    ran = _calls_that_already_ran(run_response)
    run_tools = getattr(run_response, "tools", None) or []
    gated: List[Any] = []
    for t in _collect_all_approval_tools(run_response):
        if getattr(t, "approval_type", None) != "required":
            continue
        if any(t is r for r in ran):
            continue
        is_requirement_copy = not any(t is r for r in run_tools)
        if (
            is_requirement_copy
            and _member_run_id_for_tool(run_response, t) is None
            and any(_is_copy_of(t, r) for r in ran)
        ):
            continue
        gated.append(t)
    return gated


def _refuse_rejected_calls(run_response: Any, pairs: List[tuple]) -> None:
    for tool, record in pairs:
        if record is not None and record.get("status") == "rejected":
            _apply_approval_to_tools([tool], "rejected", None)
            _sync_requirements_after_approval(run_response, "rejected", only_tool=tool)


def apply_approval_rejections(db: Any, run_id: str, run_response: Any) -> None:
    """Refuse the calls whose approval was rejected; every other call stays as the caller set it.

    For a continue that carries the caller's own decisions (requirements or a run object):
    a rejection always wins, while an approved or pending record leaves the caller's decision alone.
    """
    if db is None:
        return
    required_tools = _tools_to_gate(run_response)
    if not required_tools:
        return
    _refuse_rejected_calls(run_response, _group_tools_by_approval(db, run_id, run_response, required_tools))


async def aapply_approval_rejections(db: Any, run_id: str, run_response: Any) -> None:
    """Async variant of apply_approval_rejections."""
    if db is None:
        return
    required_tools = _tools_to_gate(run_response)
    if not required_tools:
        return
    _refuse_rejected_calls(run_response, await _agroup_tools_by_approval(db, run_id, run_response, required_tools))


def _attach_resolved_approval(run_response: Any, approval: Dict[str, Any]) -> None:
    """Expose the resolved approval record to post-hooks via run_response.metadata["approval"]."""
    if run_response.metadata is None:
        run_response.metadata = {}
    run_response.metadata["approval"] = approval


def apply_approval_record(run_response: Any, tool: Any, record: Dict[str, Any]) -> None:
    """Apply one approval record's decision to its tool and to the requirement that holds it."""
    status = record.get("status", "pending")
    _apply_approval_to_tools([tool], status, record.get("resolution_data"))
    _sync_requirements_after_approval(run_response, status, only_tool=tool)


def check_and_apply_approval_resolution(db: Any, run_id: str, run_response: Any) -> None:
    """Gate: if any tool has approval_type='required', verify the approval is resolved before continuing.

    Checks both run_response.tools AND requirements' tool_execution objects so that
    member-level approvals (where run_response.tools = [delegate_task_to_member]) are found.

    Raises RuntimeError if the approval is still pending or not found.
    No-op if no tools require approval or if db is None.
    """
    if db is None:
        return

    required_tools = _tools_to_gate(run_response)
    if not required_tools:
        return

    pairs = _group_tools_by_approval(db, run_id, run_response, required_tools)
    if any(record is None for _, record in pairs):
        raise RuntimeError(
            "No approval record found for this run. Cannot continue a run that requires external approval."
        )
    if any((record or {}).get("status", "pending") == "pending" for _, record in pairs):
        raise RuntimeError("Approval is still pending. Resolve the approval before continuing this run.")

    for tool, record in pairs:
        assert record is not None
        apply_approval_record(run_response, tool, record)

    # pairs holds only calls this continue runs, so pairs[0] is the current call's record.
    _attach_resolved_approval(run_response, pairs[0][1])


async def acheck_and_apply_approval_resolution(db: Any, run_id: str, run_response: Any) -> None:
    """Async variant of check_and_apply_approval_resolution."""
    if db is None:
        return

    required_tools = _tools_to_gate(run_response)
    if not required_tools:
        return

    pairs = await _agroup_tools_by_approval(db, run_id, run_response, required_tools)
    if any(record is None for _, record in pairs):
        raise RuntimeError(
            "No approval record found for this run. Cannot continue a run that requires external approval."
        )
    if any((record or {}).get("status", "pending") == "pending" for _, record in pairs):
        raise RuntimeError("Approval is still pending. Resolve the approval before continuing this run.")

    for tool, record in pairs:
        assert record is not None
        apply_approval_record(run_response, tool, record)

    # pairs holds only calls this continue runs, so pairs[0] is the current call's record.
    _attach_resolved_approval(run_response, pairs[0][1])


async def acreate_audit_approval(
    db: Any,
    tool_execution: Any,
    run_response: Any,
    status: str,  # "approved" or "rejected"
    agent_id: Optional[str] = None,
    agent_name: Optional[str] = None,
    team_id: Optional[str] = None,
    team_name: Optional[str] = None,
    user_id: Optional[str] = None,
) -> None:
    """Async variant of create_audit_approval."""
    if db is None:
        return
    try:
        source_type = "agent"
        source_name = agent_name
        if team_id:
            source_type = "team"
            source_name = team_name

        tool_name = getattr(tool_execution, "tool_name", None)
        tool_args = getattr(tool_execution, "tool_args", None)
        pause_type = _get_pause_type(tool_execution)

        context: Dict[str, Any] = {}
        if tool_name:
            context["tool_names"] = [tool_name]
        if source_name:
            context["source_name"] = source_name

        approval_data = {
            "id": str(uuid4()),
            "run_id": getattr(run_response, "run_id", None) or str(uuid4()),
            "session_id": getattr(run_response, "session_id", None) or "",
            "status": status,
            "approval_type": "audit",
            "pause_type": pause_type,
            "tool_name": tool_name,
            "tool_args": tool_args,
            "source_type": source_type,
            "agent_id": agent_id,
            "team_id": team_id,
            "user_id": user_id,
            "source_name": source_name,
            "context": context if context else None,
            "resolved_at": now_epoch_s(),
            "created_at": now_epoch_s(),
            "updated_at": None,
        }
        create_fn = getattr(db, "create_approval", None)
        if create_fn is None:
            return
        from inspect import iscoroutinefunction

        if iscoroutinefunction(create_fn):
            await create_fn(approval_data)
        else:
            create_fn(approval_data)
        log_debug(f"Audit approval {approval_data['id']} for tool {tool_name}")
    except NotImplementedError:
        pass
    except Exception as e:
        log_warning(f"Error creating audit approval record (async): {str(e)}")


# ---------------------------------------------------------------------------
# Update approval run_status when run completes
# ---------------------------------------------------------------------------


def update_approval_run_status(db: Any, run_id: str, run_status: RunStatus) -> None:
    """Update run_status on all approvals for a given run_id.

    Called when a run completes, errors, or is cancelled after being paused.
    This allows the UI to know if the run has already been continued.

    Args:
        db: Database adapter instance.
        run_id: The run ID to match.
        run_status: The new run status.
    """
    if db is None:
        return

    try:
        update_fn = getattr(db, "update_approval_run_status", None)
        if update_fn is None:
            return
        count = update_fn(run_id, run_status)
        if count > 0:
            log_debug(f"Updated run_status to {run_status} for {count} approval(s) on run {run_id}")
    except NotImplementedError:
        pass
    except Exception as e:
        log_warning(f"Error updating approval run_status (sync): {str(e)}")


async def aupdate_approval_run_status(db: Any, run_id: str, run_status: RunStatus) -> None:
    """Async variant of update_approval_run_status.

    Called when a run completes, errors, or is cancelled after being paused.
    This allows the UI to know if the run has already been continued.

    Args:
        db: Database adapter instance.
        run_id: The run ID to match.
        run_status: The new run status.
    """
    if db is None:
        return

    try:
        update_fn = getattr(db, "update_approval_run_status", None)
        if update_fn is None:
            return
        from inspect import iscoroutinefunction

        if iscoroutinefunction(update_fn):
            count = await update_fn(run_id, run_status)
        else:
            count = update_fn(run_id, run_status)
        if count > 0:
            log_debug(f"Updated run_status to {run_status} for {count} approval(s) on run {run_id}")
    except NotImplementedError:
        pass
    except Exception as e:
        log_warning(f"Error updating approval run_status (async): {str(e)}")


# ---------------------------------------------------------------------------
# Resolve approval record (for interface HITL resume)
# ---------------------------------------------------------------------------


async def aresolve_approval(
    db: Any,
    approval_id: str,
    status: str,
    resolved_by: Optional[str],
    resolved_at: int,
    resolution_data: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Resolve an approval record by stamping status and resolution fields.

    Called by interface HITL handlers (Slack, etc.) when a user approves or
    rejects a paused tool. Completes the audit trail for the approval record.

    Args:
        db: Database adapter instance.
        approval_id: The approval record ID.
        status: New status ("approved" or "rejected").
        resolved_by: User ID of the resolver.
        resolved_at: Unix timestamp of resolution.
        resolution_data: Optional dict with note/values/result/feedback.
    """
    if db is None or not hasattr(db, "update_approval"):
        return None

    from agno.db.base import AsyncBaseDb

    kwargs: Dict[str, Any] = {
        "status": status,
        "resolved_by": resolved_by,
        "resolved_at": resolved_at,
    }
    if resolution_data:
        kwargs["resolution_data"] = resolution_data

    try:
        if isinstance(db, AsyncBaseDb):
            result = await db.update_approval(approval_id, expected_status="pending", **kwargs)
        else:
            result = db.update_approval(approval_id, expected_status="pending", **kwargs)
        if result is None:
            log_debug(f"Approval {approval_id} already resolved or missing")
        return result
    except NotImplementedError:
        return None
    except Exception as e:
        log_warning(f"Error resolving approval {approval_id}: {str(e)}")
        return None
