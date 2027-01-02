"""Shared serialization helpers for run outputs.

The AgentOS MCP result layer and the Studio runner toolkit both build their
run-status and paused-requirement payloads from these helpers.
"""

from typing import Any, Dict, List, Optional


def run_status_string(run_output: Any) -> str:
    """The run's status as its string value, defaulting to COMPLETED."""
    status = getattr(run_output, "status", None)
    value = getattr(status, "value", status)
    return str(value) if value is not None else "COMPLETED"


# A tool call's server-only fields: the record a call paused mid-call resumes from. It stays in storage, so
# any worker can resume the call, but clients never need it and it holds the server's sealed request state.
_SERVER_ONLY_TOOL_FIELDS = ("resume_state",)


def public_tool(tool: Any) -> Any:
    """A serialized tool call without its server-only fields."""
    if not isinstance(tool, dict):
        return tool
    return {key: value for key, value in tool.items() if key not in _SERVER_ONLY_TOOL_FIELDS}


def public_requirement(requirement: Any) -> Any:
    """A serialized requirement whose tool calls have no server-only fields.

    A workflow step requirement's paused executor requirements are cleaned too: each holds a tool call.
    """
    if not isinstance(requirement, dict):
        return requirement
    public = dict(requirement)
    if isinstance(public.get("tool_execution"), dict):
        public["tool_execution"] = public_tool(public["tool_execution"])
    if isinstance(public.get("executor_requirements"), list):
        public["executor_requirements"] = [public_requirement(inner) for inner in public["executor_requirements"]]
    return public


def public_run_payload(data: Any) -> Any:
    """A serialized run or run event, or a list of them, as clients see it. Returns a copy.

    Only known tool call places are cleaned: tools, requirements, a tool call event's tool, a workflow
    step's executor requirements, and the events, member runs and step executor runs nested in a run.
    Other data, such as metadata or tool results, is kept as is.
    """
    if isinstance(data, list):
        return [public_run_payload(item) for item in data]
    if not isinstance(data, dict):
        return data
    public = dict(data)
    if isinstance(public.get("tools"), list):
        public["tools"] = [public_tool(tool) for tool in public["tools"]]
    if isinstance(public.get("requirements"), list):
        public["requirements"] = [public_requirement(requirement) for requirement in public["requirements"]]
    # A workflow step's paused executor: its requirements ride on the step requirement and the pause event
    if isinstance(public.get("executor_requirements"), list):
        public["executor_requirements"] = [
            public_requirement(requirement) for requirement in public["executor_requirements"]
        ]
    if isinstance(public.get("step_requirements"), list):
        public["step_requirements"] = [public_run_payload(requirement) for requirement in public["step_requirements"]]
    # An agent's tool call events (ToolCallStarted) and a team's (TeamToolCallStarted)
    if str(public.get("event", "")).startswith(("ToolCall", "TeamToolCall")) and isinstance(public.get("tool"), dict):
        public["tool"] = public_tool(public["tool"])
    for key in ("events", "member_responses", "step_executor_runs"):
        if isinstance(public.get(key), list):
            public[key] = [public_run_payload(item) for item in public[key]]
    return public


def serialized_paused_requirements(run_output: Any) -> Optional[List[Dict[str, Any]]]:
    """Serialized unresolved requirements when the run is paused, else None."""
    if not getattr(run_output, "is_paused", False):
        return None
    # Agents/teams expose active_requirements; workflows expose active_step_requirements.
    requirements = (
        getattr(run_output, "active_requirements", None) or getattr(run_output, "active_step_requirements", None) or []
    )
    serialized: List[Dict[str, Any]] = []
    for requirement in requirements:
        if hasattr(requirement, "to_dict"):
            serialized.append(public_requirement(requirement.to_dict()))
        elif isinstance(requirement, dict):
            serialized.append(public_requirement(requirement))
    return serialized or None
