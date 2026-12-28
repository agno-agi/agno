"""Resolve a paused agent or team run by asking the MCP client's user, through MCP elicitation."""

import base64
import binascii
import json
import types
from typing import Any, Dict, List, Literal, Optional, Tuple, Union, cast, get_args, get_origin

from agno.db.base import ComponentType
from agno.utils.log import log_debug

# How many times one run tool call asks before it returns the paused result instead.
MAX_ELICITATION_ROUNDS = 5

# Marks the question keys this module writes, so another tool's answers are not read as ours
_KEY_PREFIX = "agno:"
_KEY_VERSION = 1

# How much of a tool call's arguments a confirmation question quotes.
_ARGS_LIMIT = 300

# The components whose paused runs are asked about. A question's key names its component by the enum's value
# ("agent", "team"), the name queue tickets and messages use too: an agent's keys read as they did before teams
_ASKED_COMPONENTS = (ComponentType.AGENT, ComponentType.TEAM)


def path_segment(component_type: ComponentType) -> Literal["agents", "teams", "workflows"]:
    """The component's REST path segment, such as "agents", which scopes and routes use."""
    return cast(Literal["agents", "teams", "workflows"], f"{component_type.value}s")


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
    """The message and form schema that resolve one requirement, or None when it cannot be asked.

    A team member's requirement names the member, so the user knows which part of the team asks.
    """
    found = _question(requirement)
    member = getattr(requirement, "member_agent_name", None) or getattr(requirement, "member_agent_id", None)
    if found is None or not member:
        return found
    message, schema = found
    return f"{member}: {message}", schema


def _question(requirement: Any) -> Optional[Tuple[str, Dict[str, Any]]]:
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
        if action == "decline":
            _decline_form(requirement, content.get("note") or "The user declined to provide this input.")
            return True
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


def _decline_form(requirement: Any, note: str) -> None:
    """Reject a form's tool as a declined confirmation is rejected: it does not run, and the model is told."""
    tool = requirement.tool_execution
    # A form has no decline of its own: no longer asked, and marked for confirmation, the continue rejects the call.
    # The decline is recorded directly: a form a team already holds a decision for cannot be rejected through reject()
    tool.requires_user_input = False
    tool.requires_confirmation = True
    tool.answered = True
    tool.confirmed = False
    tool.confirmation_note = note
    requirement.confirmation = False
    requirement.confirmation_note = note


def answered_requirements(asked: List[Tuple[Any, str, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The asked requirements, serialized as continue_paused_run takes them."""
    # Read from the asked list: active_requirements drops a requirement once it is resolved
    return [requirement.to_dict() for requirement, _, _ in asked]


def answer_key(
    run_output: Any, component_type: ComponentType, component_id: str, round_number: int, requirement_id: str
) -> str:
    """A question's key: names the paused run and its agent or team, so the client's answers find it on any worker.

    The key is echoed back by the client and so is untrusted: the answer is checked as continue_run
    checks a call, against the caller and the stored run, never against what the key claims.
    """
    reference = {
        "v": _KEY_VERSION,
        component_type.value: component_id,
        "run": run_output.run_id,
        "session": run_output.session_id,
        "round": round_number,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(reference, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{_KEY_PREFIX}{encoded}:{requirement_id}"


class InvalidAnswer(Exception):
    """A reply to an AgentOS question whose keys do not name one paused run."""


def read_answers(ctx: Any) -> Optional[Dict[str, Any]]:
    """The paused run a 2026-07-28 client's answers name, its agent or team, and the answers by requirement id.

    None only for a call that carries no reply at all: a fresh run. A run tool asks nothing but these
    questions, so any other reply is one this cannot read, and raises ``InvalidAnswer`` instead
    of being taken for a fresh call that would run the original message again.
    """
    try:
        responses = ctx.input_responses
    except Exception:
        return None
    if responses is None:
        return None
    # An explicit reply with no answers is still a reply, not a fresh call
    if not responses:
        raise InvalidAnswer("This reply carries no answers.")
    reference: Optional[str] = None
    answers: Dict[str, Any] = {}
    for key, response in responses.items():
        if not isinstance(key, str) or not key.startswith(_KEY_PREFIX):
            raise InvalidAnswer("This reply does not answer a question this server asked.")
        encoded, _, requirement_id = key[len(_KEY_PREFIX) :].partition(":")
        if not requirement_id or (reference is not None and encoded != reference):
            raise InvalidAnswer("This reply's answers do not name one paused run.")
        reference = encoded
        answers[requirement_id] = response
    if reference is None:
        raise InvalidAnswer("This reply's answers do not name a paused run.")
    try:
        data = json.loads(base64.urlsafe_b64decode(reference + "=" * (-len(reference) % 4)))
    except (binascii.Error, ValueError, TypeError, UnicodeDecodeError):
        raise InvalidAnswer("This reply's answers do not name a paused run.") from None
    if not isinstance(data, dict) or data.get("v") != _KEY_VERSION:
        raise InvalidAnswer("This reply's answers do not name a paused run.")
    # Exactly one agent or team owns the run
    named = [
        (component_type, data[component_type.value])
        for component_type in _ASKED_COMPONENTS
        if component_type.value in data
    ]
    if len(named) != 1 or not all(isinstance(data.get(name), str) and data[name] for name in ("run", "session")):
        raise InvalidAnswer("This reply's answers do not name a paused run.")
    component_type, component_id = named[0]
    if not isinstance(component_id, str) or not component_id:
        raise InvalidAnswer("This reply's answers do not name a paused run.")
    round_number = data.get("round")
    return {
        "component_type": component_type,
        "component_id": component_id,
        "run_id": data["run"],
        "session_id": data["session"],
        "round": round_number if isinstance(round_number, int) else 0,
        "answers": answers,
    }


def input_required_result(
    asked: List[Tuple[Any, str, Dict[str, Any]]],
    run_output: Any,
    component_type: ComponentType,
    component_id: str,
    round_number: int,
) -> Any:
    """An InputRequiredResult asking every question at once. It carries no request state: the keys name the run."""
    from mcp_types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

    return InputRequiredResult(
        input_requests={
            answer_key(run_output, component_type, component_id, round_number, requirement.id): ElicitRequest(
                params=ElicitRequestFormParams(message=message, requested_schema=schema)
            )
            for requirement, message, schema in asked
        }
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
