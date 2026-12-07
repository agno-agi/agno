"""Resolve a paused agent run by asking the MCP client's user, through MCP elicitation."""

import json
import types
from typing import Any, Dict, List, Optional, Tuple, Union, get_args, get_origin

from agno.utils.log import log_debug

# How many times one run tool call asks before it returns the paused result instead.
MAX_ELICITATION_ROUNDS = 5

# Marks the request_state this module writes, so another tool's state is not read as ours.
_STATE_KIND = "agno_paused_run"

# How much of a tool call's arguments a confirmation question quotes.
_ARGS_LIMIT = 300

_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}
_JSON_TYPE_NAMES = {"str": "string", "int": "integer", "float": "number", "bool": "boolean"}

_CONFIRM_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "confirm": {"type": "boolean", "title": "Allow", "description": "Allow this tool call to run."},
        "note": {"type": "string", "title": "Note", "description": "Optional reason, shown to the agent."},
    },
    "required": ["confirm"],
}


def client_can_elicit(ctx: Any) -> bool:
    """True when the MCP client declared the elicitation capability."""
    try:
        capabilities = ctx.session.client_capabilities
    except Exception:
        return False
    return bool(capabilities is not None and getattr(capabilities, "elicitation", None) is not None)


def is_modern_protocol(ctx: Any) -> bool:
    """True on the 2026-07-28 protocol, where the server asks by returning InputRequiredResult."""
    from mcp_types.version import MODERN_PROTOCOL_VERSIONS

    try:
        request_context = ctx.request_context
    except Exception:
        return False
    return request_context is not None and request_context.protocol_version in MODERN_PROTOCOL_VERSIONS


def _json_type(field_type: Any) -> Optional[str]:
    """The JSON Schema type for a user input field, or None when a form cannot ask for it."""
    if isinstance(field_type, str):
        return _JSON_TYPE_NAMES.get(field_type)
    if get_origin(field_type) in (Union, types.UnionType):
        options = [arg for arg in get_args(field_type) if arg is not type(None)]
        return _json_type(options[0]) if len(options) == 1 else None
    return _JSON_TYPES.get(field_type)


def question(requirement: Any) -> Optional[Tuple[str, Dict[str, Any]]]:
    """The message and form schema that resolve one requirement, or None when it cannot be asked."""
    tool = requirement.tool_execution
    # A pause an admin must approve is never put to the run's own caller
    if tool is None or getattr(tool, "approval_type", None):
        return None
    if requirement.needs_external_execution or requirement.needs_user_feedback:
        return None
    if requirement.needs_user_input and requirement.needs_confirmation:
        return None
    if requirement.needs_user_input:
        properties: Dict[str, Any] = {}
        for field in requirement.user_input_schema or []:
            if field.value is not None:
                continue
            json_type = _json_type(field.field_type)
            if json_type is None:
                return None
            properties[field.name] = {"type": json_type, "title": field.name}
            if field.description:
                properties[field.name]["description"] = field.description
        if not properties:
            return None
        schema = {"type": "object", "properties": properties, "required": list(properties)}
        return f"{tool.tool_name} needs some input to continue.", schema
    if requirement.needs_confirmation:
        arguments = json.dumps(tool.tool_args or {}, ensure_ascii=False, default=str)
        if len(arguments) > _ARGS_LIMIT:
            arguments = arguments[:_ARGS_LIMIT] + "..."
        return f"Allow {tool.tool_name} to run with {arguments}?", _CONFIRM_SCHEMA
    return None


def questions(run_output: Any) -> Optional[List[Tuple[Any, str, Dict[str, Any]]]]:
    """A question for every requirement the paused run waits on, or None if any cannot be asked."""
    if not getattr(run_output, "is_paused", False):
        return None
    requirements = getattr(run_output, "active_requirements", None) or []
    if not requirements:
        return None
    asked = []
    for requirement in requirements:
        found = question(requirement)
        if found is None:
            return None
        asked.append((requirement, *found))
    return asked


def apply_answer(requirement: Any, action: str, content: Optional[Dict[str, Any]]) -> bool:
    """Resolve a requirement from the user's answer. False leaves it unresolved, so the run stays paused."""
    content = content or {}
    if requirement.needs_user_input:
        if action != "accept":
            return False
        fields = {field.name for field in requirement.user_input_schema or []}
        requirement.provide_user_input({name: value for name, value in content.items() if name in fields})
        return not requirement.needs_user_input
    if action == "cancel":
        return False
    if action == "accept" and content.get("confirm") is True:
        requirement.confirm()
    else:
        requirement.reject(note=content.get("note") or None)
    return True


def answered_requirements(asked: List[Tuple[Any, str, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The asked requirements, serialized as continue_paused_run takes them."""
    # Read from the asked list: active_requirements drops a requirement once it is resolved
    return [requirement.to_dict() for requirement, _, _ in asked]


def build_state(run_output: Any, agent_id: str, user_id: Optional[str], round_number: int) -> str:
    """The request_state a 2026-07-28 client echoes back with its answers."""
    return json.dumps(
        {
            "kind": _STATE_KIND,
            "run_id": run_output.run_id,
            "session_id": run_output.session_id,
            "agent_id": agent_id,
            "user_id": user_id,
            "round": round_number,
        }
    )


def read_state(ctx: Any) -> Optional[Dict[str, Any]]:
    """The paused-run state echoed by the client, or None when this call is not an answer to one."""
    try:
        raw = ctx.request_state
    except Exception:
        return None
    if not raw:
        return None
    try:
        state = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(state, dict) or state.get("kind") != _STATE_KIND:
        return None
    if not state.get("run_id") or not state.get("agent_id"):
        return None
    return state


def input_required_result(asked: List[Tuple[Any, str, Dict[str, Any]]], state: str) -> Any:
    """An InputRequiredResult asking every question at once, keyed by requirement id."""
    from mcp_types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

    return InputRequiredResult(
        input_requests={
            requirement.id: ElicitRequest(params=ElicitRequestFormParams(message=message, requested_schema=schema))
            for requirement, message, schema in asked
        },
        request_state=state,
    )


def apply_responses(asked: List[Tuple[Any, str, Dict[str, Any]]], responses: Any) -> bool:
    """Apply a 2026-07-28 client's answers to the asked requirements. False when any stays unresolved."""
    resolved = True
    for requirement, _, _ in asked:
        response = responses.get(requirement.id) if responses else None
        if response is None:
            resolved = False
            continue
        action = getattr(response, "action", None)
        content = getattr(response, "content", None)
        if action is None or not apply_answer(requirement, action, content):
            resolved = False
    log_debug(f"Applied elicitation answers: resolved={resolved}")
    return resolved


def can_ask_now(ctx: Any) -> bool:
    """True when the open call can carry a server request (legacy protocol, not stateless)."""
    try:
        return bool(ctx.session.can_send_request)
    except Exception:
        return False


async def ask_now(ctx: Any, asked: List[Tuple[Any, str, Dict[str, Any]]]) -> bool:
    """Ask each question over the open call (legacy protocol). False when any stays unresolved."""
    for requirement, message, schema in asked:
        result = await ctx.session.elicit(message=message, requested_schema=schema, related_request_id=ctx.request_id)
        if not apply_answer(requirement, result.action, result.content):
            return False
    return True
