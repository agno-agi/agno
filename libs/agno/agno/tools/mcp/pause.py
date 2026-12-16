"""Pause an agent's run when an MCP tool asks the user for input, and resume the call with the answers."""

import math
import re
from collections import Counter
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple, Union
from uuid import uuid4
from urllib.parse import urlparse

from mcp.types import ElicitRequestFormParams, ElicitRequestURLParams, ElicitResult, InputRequiredResult

from agno.tools.function import UserInputField
from agno.tools.input_required import ToolInputRequired, ToolResume

# Marks the resume record this module writes, so another tool's record is never read as ours
_STATE_KIND = "mcp_input_required"

# Marks a pause an MCP server's question made: the same tool call can pause again once answered
PAUSE_SOURCE = "mcp_elicitation"

_FIELD_TYPES: Dict[str, type] = {"string": str, "integer": int, "number": float, "boolean": bool}

# The limits an MCP form can put on a field, kept with the paused call and checked before answering
_CONSTRAINTS = ("enum", "minLength", "maxLength", "minimum", "maximum", "format")

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def can_pause(run_context: Any, agent: Any, team: Any) -> bool:
    """True for an agent's or a team's run, a team member's included: their acontinue_run resumes the call.

    In a workflow, only a step's agent can pause: the workflow's continue routes the answer back to it,
    but not to a step inside a Parallel. A team in a workflow step cannot yet. A member's run does not
    carry the workflow in its context, but the step marks the team and its members.
    """
    from agno.workflow.parallel import running_in_parallel

    if agent is None and team is None:
        return False
    if all(getattr(owner, "workflow_id", None) is None for owner in (run_context, agent, team)):
        return True
    return team is None and not getattr(agent, "team_id", None) and not running_in_parallel()


def input_required(
    tool_name: str, arguments: Dict[str, Any], result: InputRequiredResult
) -> Union[ToolInputRequired, str]:
    """The pause for a server's questions, or why they cannot be asked."""
    requests = {request_id: getattr(request, "params", None) for request_id, request in (result.input_requests or {}).items()}
    links = {request_id: params for request_id, params in requests.items() if isinstance(params, ElicitRequestURLParams)}
    if links:
        if len(links) != len(requests):
            return "asked for a link and other input in the same step, which is not supported yet"
        return _url_pause(tool_name, arguments, result, links)
    forms: List[Tuple[str, str, Dict[str, Any], List[str]]] = []
    for request_id, params in requests.items():
        if not isinstance(params, ElicitRequestFormParams):
            return "asked for input that cannot be shown as a form"
        schema = params.requested_schema or {}
        properties = schema.get("properties") or {}
        if not properties:
            return "asked for input that cannot be shown as a form"
        forms.append((request_id, params.message, properties, list(schema.get("required") or [])))

    field_names = _field_names(forms)
    fields: List[UserInputField] = []
    mapping: Dict[str, Dict[str, Any]] = {}
    for request_id, message, properties, required in forms:
        for name, spec in properties.items():
            json_type = spec.get("type") if isinstance(spec, dict) else None
            if json_type not in _FIELD_TYPES:
                return "asked for input that cannot be shown as a form"
            field_name = field_names[(request_id, name)]
            constraints, choices = _constraints(spec)
            # A field whose id differs from its name keeps the name, or the form's title, as its label
            label = f"[{spec.get('title') or name}]" if field_name != name else None
            choice_text = f"(one of: {', '.join(choices)})" if choices else None
            description = " ".join(part for part in (message, label, spec.get("description"), choice_text) if part)
            fields.append(
                UserInputField(
                    name=field_name,
                    field_type=_FIELD_TYPES[json_type],
                    description=description,
                    required=name in required,
                )
            )
            mapping[field_name] = {
                "request": request_id,
                "name": name,
                "type": json_type,
                "required": name in required,
                "description": description,
                "constraints": constraints,
            }

    pause_id = str(uuid4())
    state = {
        "kind": _STATE_KIND,
        "pause_id": pause_id,
        "tool": tool_name,
        "arguments": arguments,
        "request_state": result.request_state,
        "fields": mapping,
    }
    return ToolInputRequired(user_input_schema=fields, resume_state=state, source=PAUSE_SOURCE, pause_id=pause_id)


def _url_pause(
    tool_name: str, arguments: Dict[str, Any], result: InputRequiredResult, links: Dict[str, ElicitRequestURLParams]
) -> Union[ToolInputRequired, str]:
    """The pause asking the user to open the server's links, then to continue or decline."""
    # Only a web link is offered to the user: any other scheme could open a local file or an app
    if any(urlparse(params.url).scheme not in ("http", "https") for params in links.values()):
        return "asked the user to open a link that is not an http(s) URL"
    url_requests = [{"url": params.url, "message": params.message} for params in links.values()]
    pause_id = str(uuid4())
    state = {
        "kind": _STATE_KIND,
        "pause_id": pause_id,
        "tool": tool_name,
        "arguments": arguments,
        "request_state": result.request_state,
        "urls": list(links),
        "url_requests": url_requests,
    }
    return ToolInputRequired(
        user_input_schema=[], resume_state=state, source=PAUSE_SOURCE, pause_id=pause_id, url_requests=url_requests
    )


def _field_names(forms: List[Tuple[str, str, Dict[str, Any], List[str]]]) -> Dict[Tuple[str, str], str]:
    """A unique field id for every (request id, property name), so no two answers share a destination."""
    counts = Counter(name for _, _, properties, _ in forms for name in properties)
    pairs = [(request_id, name) for request_id, _, properties, _ in forms for name in properties]
    ids: Dict[Tuple[str, str], str] = {}
    used: set = set()
    # Names asked once keep their name; they are placed first, so a prefixed id cannot take one
    for request_id, name in pairs:
        if counts[name] == 1:
            ids[(request_id, name)] = name
            used.add(name)
    for request_id, name in pairs:
        if (request_id, name) in ids:
            continue
        candidate = f"{request_id}.{name}"
        suffix = 2
        while candidate in used:
            candidate = f"{request_id}.{name}_{suffix}"
            suffix += 1
        ids[(request_id, name)] = candidate
        used.add(candidate)
    return ids


def _constraints(spec: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """A field's checkable limits, and the choices to show the user, from its form schema."""
    constraints = {key: spec[key] for key in _CONSTRAINTS if spec.get(key) is not None}
    values: List[Any] = list(constraints.get("enum") or [])
    labels: List[Any] = list(values)
    # A titled single-select lists each choice as {"const": value, "title": label}
    options = [option for option in spec.get("oneOf") or spec.get("anyOf") or [] if isinstance(option, dict)]
    if options and all("const" in option for option in options):
        values = [option["const"] for option in options]
        labels = [option.get("title") or option["const"] for option in options]
        constraints["enum"] = values
    elif values and len(spec.get("enumNames") or []) == len(values):
        labels = list(spec["enumNames"])
    if not values:
        return constraints, []
    # A label stands for its value only when it names one choice and is not itself another choice's value
    counts = Counter(str(label) for label in labels)
    constraints["labels"] = {
        str(label): value
        for label, value in zip(labels, values)
        if str(label) != str(value) and counts[str(label)] == 1 and label not in values
    }
    choices = [str(value) if str(label) == str(value) else f"{label} ({value})" for label, value in zip(labels, values)]
    return constraints, choices


def _check(value: Any, constraints: Dict[str, Any]) -> Any:
    """The answer to send, a choice's label read as its value. Raises ValueError when it breaks a limit."""
    allowed = constraints.get("enum")
    if allowed is not None and value not in allowed:
        value = (constraints.get("labels") or {}).get(str(value), value)
        if value not in allowed:
            raise ValueError(f"{value!r} is not one of {', '.join(map(str, allowed))}")
    if isinstance(value, str):
        if "minLength" in constraints and len(value) < constraints["minLength"]:
            raise ValueError(f"must be at least {constraints['minLength']} characters")
        if "maxLength" in constraints and len(value) > constraints["maxLength"]:
            raise ValueError(f"must be at most {constraints['maxLength']} characters")
        _check_format(value, constraints.get("format"))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in constraints and value < constraints["minimum"]:
            raise ValueError(f"must be at least {constraints['minimum']}")
        if "maximum" in constraints and value > constraints["maximum"]:
            raise ValueError(f"must be at most {constraints['maximum']}")
    return value


def _check_format(value: str, string_format: Optional[str]) -> None:
    """Raise ValueError when a string does not match the format an MCP form can ask for."""
    try:
        if string_format == "date":
            date.fromisoformat(value)
        elif string_format == "date-time":
            # Before Python 3.11, fromisoformat does not read a trailing Z
            datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        elif string_format == "email" and not _EMAIL.match(value):
            raise ValueError
        elif string_format == "uri" and not urlparse(value).scheme:
            raise ValueError
    except ValueError:
        raise ValueError(f"{value!r} is not a valid {string_format}") from None


def _coerce(value: Any, json_type: str) -> Any:
    """An answer as the server's form types it. Raises ValueError rather than guess or lose part of it."""
    # bool is an int in Python: never let True pass as 1, or 1 as True
    if json_type == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
    elif json_type == "integer":
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                pass
    elif json_type == "number":
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return value
        if isinstance(value, str):
            try:
                number = float(value.strip())
            except ValueError:
                number = math.nan
            if math.isfinite(number):
                return number
    elif isinstance(value, str):
        return value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    raise ValueError(f"{value!r} is not a valid {json_type}")


def resume_call(
    tool_name: str, resume: ToolResume
) -> Tuple[Dict[str, Any], Dict[str, ElicitResult], Optional[str]]:
    """The original arguments, the answers keyed by request id, and the server's request state.

    Raises ToolInputRequired, asking the same questions again, when an answer is missing or invalid:
    nothing reaches the server until every answer is one its form accepts.
    """
    state = resume.state
    if state.get("kind") != _STATE_KIND or state.get("tool") != tool_name:
        raise ValueError(f"No paused call of MCP tool '{tool_name}' to resume")
    if "urls" in state:
        return _resume_url_call(state, "decline" if resume.declined else resume.answers.get("action"))
    if resume.declined:
        # Every question of the round is declined; the server decides what follows
        request_ids = dict.fromkeys(field["request"] for field in state["fields"].values())
        declined = {request_id: ElicitResult(action="decline") for request_id in request_ids}
        return state["arguments"], declined, state.get("request_state")
    contents: Dict[str, Dict[str, Any]] = {field["request"]: {} for field in state["fields"].values()}
    problems: Dict[str, str] = {}
    for field_name, field in state["fields"].items():
        value = resume.answers.get(field_name)
        if value is None or (value == "" and not field["required"]):
            # An optional field left empty is left out of the answer, as the form allows
            if field["required"]:
                problems[field_name] = "an answer is required"
            continue
        try:
            typed = _check(_coerce(value, field["type"]), field.get("constraints") or {})
        except ValueError as e:
            problems[field_name] = str(e)
            continue
        contents[field["request"]][field["name"]] = typed
    if problems:
        raise _ask_again(state, problems)
    responses = {request_id: ElicitResult(action="accept", content=content) for request_id, content in contents.items()}
    return state["arguments"], responses, state.get("request_state")


def _ask_again(state: Dict[str, Any], problems: Dict[str, str]) -> ToolInputRequired:
    """The same questions, each rejected answer explained, under a new record so the run pauses again."""
    fields = [
        UserInputField(
            name=field_name,
            field_type=_FIELD_TYPES[field["type"]],
            description=f"{field['description']} ({problems[field_name]})"
            if field_name in problems
            else field["description"],
            required=field["required"],
        )
        for field_name, field in state["fields"].items()
    ]
    # The same round, asked again: it keeps its pause id
    return ToolInputRequired(
        user_input_schema=fields, resume_state=dict(state), source=PAUSE_SOURCE, pause_id=state.get("pause_id")
    )


def _resume_url_call(
    state: Dict[str, Any], action: Any
) -> Tuple[Dict[str, Any], Dict[str, ElicitResult], Optional[str]]:
    """Retry a call that asked the user to open links with the user's reply: "accept" or "decline"."""
    if action not in ("accept", "decline"):
        # No reply yet: the same links are asked again, under the same pause id
        raise ToolInputRequired(
            user_input_schema=[],
            resume_state=dict(state),
            source=PAUSE_SOURCE,
            pause_id=state.get("pause_id"),
            url_requests=state.get("url_requests"),
        )
    responses = {request_id: ElicitResult(action=action) for request_id in state["urls"]}
    return state["arguments"], responses, state.get("request_state")
