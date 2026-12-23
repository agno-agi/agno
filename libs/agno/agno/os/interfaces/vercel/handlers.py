from typing import Any, Callable, Dict, List
from uuid import uuid4

from agno.os.interfaces.vercel.state import StreamState
from agno.reasoning.step import ReasoningStep
from agno.run.agent import RunEvent, ToolCallStartedEvent
from agno.run.base import BaseRunOutputEvent
from agno.utils.message import get_text_from_message

EventHandler = Callable[[BaseRunOutputEvent, StreamState], List[Dict[str, Any]]]


def _normalize_event(event: str) -> str:
    """Strip 'Team' prefix so agent and team events share handlers."""
    return event.removeprefix("Team")


def _close_text(state: StreamState) -> List[Dict[str, Any]]:
    if state.text_id is None:
        return []
    parts = [{"type": "text-end", "id": state.text_id}]
    state.text_id = None
    return parts


def _close_reasoning(state: StreamState) -> List[Dict[str, Any]]:
    if state.reasoning_id is None:
        return []
    parts = [{"type": "reasoning-end", "id": state.reasoning_id}]
    state.reasoning_id = None
    state.reasoning_step_count = 0
    return parts


def on_run_started(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    if state.started:
        return []
    state.message_id = state.message_id or getattr(chunk, "run_id", None) or str(uuid4())
    state.started = True
    state.step_open = True
    return [{"type": "start", "messageId": state.message_id}, {"type": "start-step"}]


def on_run_content(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    # Prefer the latest assistant message, as in the AG-UI content extractor.
    content = getattr(chunk, "content", None)
    for message in reversed(getattr(chunk, "messages", None) or []):
        if getattr(message, "role", None) == "assistant" and getattr(message, "content", None):
            content = message.content
            break
    delta = get_text_from_message(content) if content is not None else ""
    if not delta:
        return []
    parts = _close_reasoning(state)
    if state.text_id is None:
        state.text_id = str(uuid4())
        parts.append({"type": "text-start", "id": state.text_id})
    parts.append({"type": "text-delta", "id": state.text_id, "delta": delta})
    return parts


def on_reasoning_started(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    parts = _close_text(state)
    if state.reasoning_id is None:
        state.reasoning_id = str(uuid4())
        parts.append({"type": "reasoning-start", "id": state.reasoning_id})
    return parts


def on_reasoning_content_delta(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    delta = getattr(chunk, "reasoning_content", None)
    if not delta:
        return []
    parts = on_reasoning_started(chunk, state)
    parts.append({"type": "reasoning-delta", "id": state.reasoning_id, "delta": delta})
    return parts


def on_reasoning_step(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    step = getattr(chunk, "content", None)
    if not isinstance(step, ReasoningStep):
        return on_reasoning_content_delta(chunk, state)
    parts = on_reasoning_started(chunk, state)
    state.reasoning_step_count += 1
    lines = [f"## Step {state.reasoning_step_count}: {step.title or 'Thinking'}"]
    if step.reasoning:
        lines.append(step.reasoning)
    if step.action:
        lines.append(f"Action: {step.action}")
    if step.result:
        lines.append(f"Result: {step.result}")
    if step.confidence is not None:
        lines.append(f"Confidence: {step.confidence}")
    parts.append({"type": "reasoning-delta", "id": state.reasoning_id, "delta": "\n".join(lines) + "\n\n"})
    return parts


def on_reasoning_completed(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    return _close_reasoning(state)


def on_tool_call_started(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    tool = getattr(chunk, "tool", None)
    if tool is None or not tool.tool_call_id or not tool.tool_name or tool.tool_call_id in state.tool_call_ids:
        return []
    parts = _close_text(state) + _close_reasoning(state)
    if state.step_open:
        parts.append({"type": "finish-step"})
    parts.append({"type": "start-step"})
    state.step_open = True
    state.tool_call_ids.add(tool.tool_call_id)
    parts.extend(
        [
            {"type": "tool-input-start", "toolCallId": tool.tool_call_id, "toolName": tool.tool_name},
            {
                "type": "tool-input-available",
                "toolCallId": tool.tool_call_id,
                "toolName": tool.tool_name,
                "input": tool.tool_args or {},
            },
        ]
    )
    return parts


def on_tool_call_completed(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    tool = getattr(chunk, "tool", None)
    if tool is None or not tool.tool_call_id or tool.tool_call_id in state.ended_tool_call_ids:
        return []
    parts = on_tool_call_started(chunk, state)
    if tool.tool_call_id not in state.tool_call_ids:
        return parts
    state.ended_tool_call_ids.add(tool.tool_call_id)
    if _normalize_event(getattr(chunk, "event", "")) == RunEvent.tool_call_error.value or tool.tool_call_error:
        parts.append(
            {
                "type": "tool-output-error",
                "toolCallId": tool.tool_call_id,
                "errorText": getattr(chunk, "error", None) or tool.result or "Tool execution failed",
            }
        )
    else:
        parts.append({"type": "tool-output-available", "toolCallId": tool.tool_call_id, "output": tool.result})
    return parts


def on_run_paused(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    parts: List[Dict[str, Any]] = []
    tools = list(getattr(chunk, "tools", None) or [])
    tools.extend(
        requirement.tool_execution
        for requirement in getattr(chunk, "requirements", None) or []
        if not requirement.is_resolved() and requirement.tool_execution
    )
    for tool in tools:
        if (
            tool.requires_confirmation
            or tool.external_execution_required
            or tool.requires_user_input
            or tool.user_feedback_schema
        ):
            parts.extend(on_tool_call_started(ToolCallStartedEvent(tool=tool), state))
    parts.extend(on_run_completed(chunk, state))
    return parts


def on_member_event(chunk: BaseRunOutputEvent) -> List[Dict[str, Any]]:
    """Keep nested member activity separate from the leader's message lifecycle."""
    event = _normalize_event(getattr(chunk, "event", ""))
    statuses = {
        RunEvent.run_started.value: "started",
        RunEvent.run_content.value: "content",
        RunEvent.reasoning_started.value: "reasoning",
        RunEvent.reasoning_content_delta.value: "reasoning",
        RunEvent.tool_call_started.value: "tool-started",
        RunEvent.tool_call_completed.value: "tool-completed",
        RunEvent.tool_call_error.value: "tool-error",
        RunEvent.run_completed.value: "completed",
        RunEvent.run_error.value: "error",
        RunEvent.run_cancelled.value: "cancelled",
        RunEvent.run_paused.value: "paused",
    }
    if event not in statuses:
        return []
    data = {
        "agent_id": getattr(chunk, "agent_id", None) or getattr(chunk, "team_id", None),
        "agent_name": getattr(chunk, "agent_name", None) or getattr(chunk, "team_name", None),
        "run_id": getattr(chunk, "run_id", None),
        "status": statuses[event],
    }
    if event == RunEvent.run_content.value:
        content = getattr(chunk, "content", None)
        data["content"] = get_text_from_message(content) if content is not None else ""
    tool = getattr(chunk, "tool", None)
    if tool is not None:
        data["tool"] = tool.to_dict()
    return [{"type": "data-agno-member", "data": data, "transient": True}]


def on_custom_event(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    try:
        data = chunk.to_dict()
    except (AttributeError, TypeError):
        # CustomEvent accepts arbitrary attributes without initializing dataclass defaults.
        data = vars(chunk).copy()
    return [{"type": "data-agno-custom", "data": data}]


def on_run_completed(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    parts = _close_text(state) + _close_reasoning(state)
    if _normalize_event(getattr(chunk, "event", "")) == RunEvent.run_error.value:
        parts.append({"type": "error", "errorText": getattr(chunk, "content", None) or "Run failed"})
    if state.step_open:
        parts.append({"type": "finish-step"})
        state.step_open = False
    parts.append({"type": "finish"})
    state.finished = True
    return parts


HANDLERS: Dict[str, EventHandler] = {
    RunEvent.run_started.value: on_run_started,
    RunEvent.run_content.value: on_run_content,
    RunEvent.reasoning_started.value: on_reasoning_started,
    RunEvent.reasoning_content_delta.value: on_reasoning_content_delta,
    RunEvent.reasoning_step.value: on_reasoning_step,
    RunEvent.reasoning_completed.value: on_reasoning_completed,
    RunEvent.tool_call_started.value: on_tool_call_started,
    RunEvent.tool_call_completed.value: on_tool_call_completed,
    RunEvent.tool_call_error.value: on_tool_call_completed,
    RunEvent.custom_event.value: on_custom_event,
    RunEvent.run_completed.value: on_run_completed,
    RunEvent.run_error.value: on_run_completed,
    RunEvent.run_cancelled.value: on_run_completed,
    RunEvent.run_paused.value: on_run_paused,
}


def process_event(chunk: BaseRunOutputEvent, state: StreamState) -> List[Dict[str, Any]]:
    """Translate an event, ignoring unsupported events and events after termination."""
    if state.finished:
        return []
    if getattr(chunk, "parent_run_id", None):
        return on_member_event(chunk)
    parts = on_run_started(chunk, state)
    handler = HANDLERS.get(_normalize_event(getattr(chunk, "event", "")))
    if handler is not None:
        parts.extend(handler(chunk, state))
    return parts
