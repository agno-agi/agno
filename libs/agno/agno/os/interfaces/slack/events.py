"""
Slack Streaming Event Handlers
==============================

Processes streaming events from agents, teams, and workflows,
translating them into Slack task cards and buffered content.

Key concepts:
- Events are normalized (Team prefix stripped) for unified handling
- Workflow mode suppresses inner agent events to reduce noise
- Task cards track progress; content is buffered for streaming
- Factory pattern generates simple paired handlers (Started/Completed)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Awaitable, Callable, Dict, Union, cast

from agno.agent import RunEvent
from agno.os.interfaces.slack.helpers import member_name, task_id
from agno.os.interfaces.slack.state import StreamState
from agno.run.workflow import WorkflowRunEvent

if TYPE_CHECKING:
    from agno.os.interfaces.slack.stream import SlackStream
    from agno.run.agent import RunPausedEvent as AgentRunPausedEvent
    from agno.run.base import BaseRunOutputEvent
    from agno.run.team import RunPausedEvent as TeamRunPausedEvent

STOPPED_TEXT = "_Stopped._"
WORKFLOW_PAUSED_TEXT = "_Run paused — please resolve it in AgentOS. The result shows there, not in this thread._"


# =============================================================================
# Type Aliases
# =============================================================================

# Event handlers return True on terminal events to break the stream loop
_EventHandler = Callable[
    ["BaseRunOutputEvent", StreamState, "SlackStream"],
    Awaitable[bool],
]


# =============================================================================
# Helper Functions
# =============================================================================


def _normalize_event(event: str) -> str:
    """Strip 'Team' prefix so agent and team events use the same handlers."""
    return event.removeprefix("Team")


def _is_member_event(chunk: BaseRunOutputEvent, state: StreamState) -> bool:
    """A member's event (no team_id) or a nested Team's (parent_run_id); only the leader's own event ends the run."""
    if state.entity_type != "team":
        return False
    return getattr(chunk, "team_id", None) is None or getattr(chunk, "parent_run_id", None) is not None


@dataclass
class _ToolRef:
    """Reference to a tool call for task card tracking."""

    tid: str | None  # Slack task card ID (None when tool_call_id is missing)
    label: str  # Display title, e.g. "Researcher: web_search"
    errored: bool
    denied: bool = False  # The user denied this call on an approval card
    interrupted: bool = False  # A steer stopped this call before it returned


def _extract_tool_ref(chunk: BaseRunOutputEvent, state: StreamState, *, fallback_id: str | None = None) -> _ToolRef:
    """Build unique (tid, label) for each tool call's Slack task card."""
    tool = getattr(chunk, "tool", None)
    tool_name = (tool.tool_name if tool else None) or "tool"
    call_id = (tool.tool_call_id if tool else None) or fallback_id
    member = member_name(chunk, state.entity_name)
    label = f"{member}: {tool_name}" if member else tool_name
    tid = task_id(member, call_id) if call_id else None  # type: ignore[arg-type]
    errored = bool(tool.tool_call_error) if tool else False
    interrupted = bool(tool.interrupted) if tool else False
    return _ToolRef(
        tid=tid, label=label, errored=errored, denied=call_id in state.denied_tool_call_ids, interrupted=interrupted
    )


async def _emit_task(
    stream: SlackStream,
    card_id: str,
    title: str,
    status: str,
    *,
    output: str | None = None,
) -> None:
    """Send a task card update to the Slack stream."""
    chunk: dict = {"type": "task_update", "id": card_id, "title": title, "status": status}
    if output:
        chunk["output"] = output[:200]  # Slack truncates longer task output
    await stream.append(markdown_text="", chunks=[chunk])


async def _wf_task(
    chunk: BaseRunOutputEvent,
    state: StreamState,
    stream: SlackStream,
    prefix: str,
    label: str = "",
    *,
    started: bool,
    name_attr: str = "step_name",
) -> None:
    """Emit a workflow task card for paired events (Started/Completed)."""
    name = getattr(chunk, name_attr, None) or prefix
    sid = getattr(chunk, "step_id", None) or name
    key = f"wf_{prefix}_{sid}"
    title = f"{label}: {name}" if label else name
    if started:
        state.track_task(key, title)
        await _emit_task(stream, key, title, "in_progress")
    else:
        state.complete_task(key)
        await _emit_task(stream, key, title, "complete")


# =============================================================================
# Suppression Set
# =============================================================================

# Workflows orchestrate multiple agents via steps/loops/conditions. Without
# suppression, each inner agent's tool calls and reasoning events would flood
# the Slack stream with low-level noise. We only show step-level progress.
# Values are NORMALIZED (no "Team" prefix) so one set covers agent + team events.
_SUPPRESSED_IN_WORKFLOW: frozenset[str] = frozenset(
    {
        # Reasoning: internal chain-of-thought, not actionable for Slack users
        RunEvent.reasoning_started.value,
        RunEvent.reasoning_completed.value,
        # Tool calls: workflow steps already emit their own progress cards
        RunEvent.tool_call_started.value,
        RunEvent.tool_call_completed.value,
        RunEvent.tool_call_error.value,
        # Memory: background housekeeping, no user-facing impact
        RunEvent.memory_update_started.value,
        RunEvent.memory_update_completed.value,
        # Content: workflow consolidates final output in WorkflowCompleted
        RunEvent.run_content.value,
        RunEvent.run_intermediate_content.value,
        # Lifecycle: workflow-level events handle start/end, not inner runs
        RunEvent.run_completed.value,
        RunEvent.run_error.value,
        RunEvent.run_cancelled.value,
    }
)


# =============================================================================
# Handler Factory
# =============================================================================


def _make_wf_handler(
    prefix: str,
    label: str,
    *,
    started: bool,
    name_attr: str = "step_name",
) -> _EventHandler:
    """
    Factory to create workflow event handlers for simple paired events.

    This eliminates boilerplate for events that just call _wf_task with
    different parameters (e.g., ParallelStarted, ConditionCompleted, etc.).
    """

    async def handler(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
        await _wf_task(chunk, state, stream, prefix, label, started=started, name_attr=name_attr)
        return False

    return handler


# =============================================================================
# Agent/Team Event Handlers (require custom logic)
# =============================================================================


async def _on_reasoning_started(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    key = f"reasoning_{state.reasoning_round}"
    state.track_task(key, "Reasoning")
    await _emit_task(stream, key, "Reasoning", "in_progress")
    return False


async def _on_reasoning_completed(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    key = f"reasoning_{state.reasoning_round}"
    state.complete_task(key)
    state.reasoning_round += 1
    await _emit_task(stream, key, "Reasoning", "complete")
    return False


async def _on_tool_call_started(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    # Fallback when SDK chunks omit tool_call_id so cards still render
    ref = _extract_tool_ref(chunk, state, fallback_id=str(len(state.task_cards)))
    if ref.tid:
        state.track_task(ref.tid, ref.label)
        await _emit_task(stream, ref.tid, ref.label, "in_progress")
    return False


async def _on_tool_call_completed(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    state.tool_results.append(getattr(getattr(chunk, "tool", None), "result", None))
    ref = _extract_tool_ref(chunk, state)
    if ref.tid:
        # Backfill card when Completed arrives without a prior Started event
        if ref.tid not in state.task_cards:
            state.track_task(ref.tid, ref.label)
        if ref.denied:
            # A denied call did not fail: its card closes as complete
            state.complete_task(ref.tid)
            await _emit_task(stream, ref.tid, f"{ref.label}: denied", "complete")
            return False
        if ref.interrupted:
            # A call a steer stopped did not fail either: its card closes as complete
            state.complete_task(ref.tid)
            await _emit_task(stream, ref.tid, f"{ref.label}: stopped", "complete")
            return False
        if ref.errored:
            state.error_task(ref.tid)
        else:
            state.complete_task(ref.tid)
        await _emit_task(stream, ref.tid, ref.label, "error" if ref.errored else "complete")
    return False


async def _on_tool_call_error(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    ref = _extract_tool_ref(chunk, state, fallback_id=f"tool_error_{state.error_count}")
    error_msg = getattr(chunk, "error", None) or "Tool call failed"
    state.error_count += 1
    if ref.tid:
        if ref.tid not in state.task_cards:
            state.track_task(ref.tid, ref.label)
        if ref.denied:
            state.complete_task(ref.tid)
            await _emit_task(stream, ref.tid, f"{ref.label}: denied", "complete")
            return False
        if ref.interrupted:
            state.complete_task(ref.tid)
            await _emit_task(stream, ref.tid, f"{ref.label}: stopped", "complete")
            return False
        state.error_task(ref.tid)
        await _emit_task(stream, ref.tid, ref.label, "error", output=str(error_msg))
    return False


async def _on_run_content(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    # In team mode, members (agents and nested Teams) stream their own content before
    # the leader synthesizes its TeamRunContent. Showing both would duplicate content.
    if _is_member_event(chunk, state):
        return False
    content = getattr(chunk, "content", None)
    if content is not None:
        state.content_streamed = True
        # The final answer replaces the draft an output model was given
        state.intermediate_buffer = ""
        state.append_content(content)
    return False


async def _on_run_steered(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    if _is_member_event(chunk, state):
        return False
    if getattr(chunk, "interrupt", False):
        # A member's call that the steer cancelled sends no completed event: its card closes as stopped
        chunks = state.resolve_all_pending("complete", suffix="stopped")
        if chunks:
            await stream.append(markdown_text="", chunks=chunks)
    # What was shown stays above the steer; the answer to it opens a new message below it
    if state.has_content():
        await stream.append(markdown_text=state.flush())
    await stream.continue_below()
    state.sent_text = False
    return False


async def _on_run_intermediate_content(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    # Teams emit intermediate content from each member as they finish. Showing
    # these would interleave partial outputs in the stream. The team leader
    # emits a single consolidated RunContent at the end — that's what we show.
    # An Agent with an output model streams its draft here; it is shown only if no RunContent follows.
    if state.entity_type != "team":
        content = getattr(chunk, "content", None)
        if content is not None:
            state.append_intermediate(content)
    return False


async def _on_memory_update_started(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    state.track_task("memory_update", "Updating memory")
    await _emit_task(stream, "memory_update", "Updating memory", "in_progress")
    return False


async def _on_memory_update_completed(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    state.complete_task("memory_update")
    await _emit_task(stream, "memory_update", "Updating memory", "complete")
    return False


async def _on_run_completed(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    if _is_member_event(chunk, state):
        return False
    # A continuation replays stored events without content, so its answer is only on RunCompleted
    content = str(getattr(chunk, "content", None) or "")
    if state.paused_content and content.startswith(state.paused_content):
        content = content[len(state.paused_content) :].lstrip()
    if state.entity_type in ("agent", "team") and content and not state.content_streamed:
        state.intermediate_buffer = ""
        state.append_content(content)
    elif state.lossy_events and content:
        state.append_content(state.missing_content(content))
    else:
        draft = state.take_intermediate()
        if draft:
            state.append_content(draft)
    return False  # Finalization handled by caller after stream ends


async def _on_run_error(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    if _is_member_event(chunk, state):
        return False
    state.error_count += 1
    error_msg = getattr(chunk, "content", None) or "An error occurred"
    state.append_error(error_msg)
    state.terminal_status = "error"
    return True


async def _on_run_cancelled(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    if _is_member_event(chunk, state):
        return False
    state.append_content(f"\n{STOPPED_TEXT}")
    state.terminal_status = "cancelled"
    return True


async def _on_run_paused(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    # A workflow step's agent pausing pauses the workflow
    if state.entity_type == "workflow":
        return await _on_workflow_paused(chunk, state, stream)
    # For Teams: only stop on the Team's own TeamRunPausedEvent, not a member's or a nested Team's.
    # HITL card must carry Team's run_id — aget_run_output(member_run_id) fails at approval.
    if _is_member_event(chunk, state):
        return False

    state.paused_event = cast(Union["AgentRunPausedEvent", "TeamRunPausedEvent"], chunk)
    state.terminal_status = "paused"

    if not state.has_content() and not state.content_streamed and not state.task_cards:
        await stream.append(markdown_text="_Reviewing request…_")

    # Don't break early — let generator drain naturally to avoid GeneratorExit.
    # The generator returns immediately after RunPausedEvent, so no extra events arrive.
    return False


# =============================================================================
# Workflow Event Handlers (require custom logic)
# =============================================================================


async def _on_step_output(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    # StepOutput is workflow-only (agents/teams never emit it).
    # Capture but don't stream — WorkflowCompleted uses this as fallback.
    content = getattr(chunk, "content", None)
    if content is not None:
        state.workflow_final_content = str(content)
    return False


async def _on_workflow_started(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    wf_name = getattr(chunk, "workflow_name", None) or state.entity_name or "Workflow"
    run_id = getattr(chunk, "run_id", None) or "run"
    key = f"wf_run_{run_id}"
    state.track_task(key, f"Workflow: {wf_name}")
    await _emit_task(stream, key, f"Workflow: {wf_name}", "in_progress")
    return False


async def _on_workflow_completed(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    run_id = getattr(chunk, "run_id", None) or "run"
    wf_name = getattr(chunk, "workflow_name", None) or state.entity_name or "Workflow"
    key = f"wf_run_{run_id}"
    state.complete_task(key)
    await _emit_task(stream, key, f"Workflow: {wf_name}", "complete")
    final = getattr(chunk, "content", None)
    if final is None:
        final = state.workflow_final_content
    if final:
        state.append_content(final)
    return False


async def _on_workflow_error(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    state.error_count += 1
    error_msg = getattr(chunk, "error", None) or getattr(chunk, "content", None) or "Workflow failed"
    state.append_error(error_msg)
    state.terminal_status = "error"
    return True


async def _on_workflow_paused(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    # Slack has no approval cards for workflow steps yet, so the user is sent to AgentOS
    if state.terminal_status != "workflow_paused":
        state.append_content(f"\n{WORKFLOW_PAUSED_TEXT}")
        state.terminal_status = "workflow_paused"
    return False


async def _on_step_error(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    step_name = getattr(chunk, "step_name", None) or "step"
    sid = getattr(chunk, "step_id", None) or step_name
    key = f"wf_step_{sid}"
    error_msg = getattr(chunk, "error", None) or "Step failed"
    if key not in state.task_cards:
        state.track_task(key, step_name)
    state.error_task(key)
    await _emit_task(stream, key, step_name, "error", output=str(error_msg))
    return False


# =============================================================================
# Loop Event Handlers (custom logic for iteration tracking)
# =============================================================================


async def _on_loop_execution_started(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    step_name = getattr(chunk, "step_name", None) or "loop"
    loop_key = getattr(chunk, "step_id", None) or step_name
    max_iter = getattr(chunk, "max_iterations", None)
    title = f"Loop: {step_name}" + (f" (max {max_iter})" if max_iter else "")
    key = f"wf_loop_{loop_key}"
    state.track_task(key, title)
    await _emit_task(stream, key, title, "in_progress")
    return False


async def _on_loop_iteration_started(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    loop_key = getattr(chunk, "step_id", None) or getattr(chunk, "step_name", None) or "loop"
    iteration = getattr(chunk, "iteration", 0)
    max_iter = getattr(chunk, "max_iterations", None)
    title = f"Iteration {iteration}" + (f"/{max_iter}" if max_iter else "")
    key = f"wf_loop_{loop_key}_iter_{iteration}"
    state.track_task(key, title)
    await _emit_task(stream, key, title, "in_progress")
    return False


async def _on_loop_iteration_completed(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    loop_key = getattr(chunk, "step_id", None) or getattr(chunk, "step_name", None) or "loop"
    iteration = getattr(chunk, "iteration", 0)
    key = f"wf_loop_{loop_key}_iter_{iteration}"
    state.complete_task(key)
    await _emit_task(stream, key, f"Iteration {iteration}", "complete")
    return False


async def _on_loop_execution_completed(chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    step_name = getattr(chunk, "step_name", None) or "loop"
    loop_key = getattr(chunk, "step_id", None) or step_name
    key = f"wf_loop_{loop_key}"
    state.complete_task(key)
    await _emit_task(stream, key, f"Loop: {step_name}", "complete")
    return False


# =============================================================================
# Dispatch Table
# =============================================================================

# Single dispatch table — keys are normalized (no "Team" prefix).
# Workflow event names never start with "Team" so normalization is a no-op for them.
HANDLERS: Dict[str, _EventHandler] = {
    # -------------------------------------------------------------------------
    # Agent/Team Events (normalized - use RunEvent values)
    # -------------------------------------------------------------------------
    RunEvent.reasoning_started.value: _on_reasoning_started,
    RunEvent.reasoning_completed.value: _on_reasoning_completed,
    RunEvent.tool_call_started.value: _on_tool_call_started,
    RunEvent.tool_call_completed.value: _on_tool_call_completed,
    RunEvent.tool_call_error.value: _on_tool_call_error,
    RunEvent.run_content.value: _on_run_content,
    RunEvent.run_intermediate_content.value: _on_run_intermediate_content,
    RunEvent.run_steered.value: _on_run_steered,
    RunEvent.memory_update_started.value: _on_memory_update_started,
    RunEvent.memory_update_completed.value: _on_memory_update_completed,
    RunEvent.run_completed.value: _on_run_completed,
    RunEvent.run_error.value: _on_run_error,
    RunEvent.run_cancelled.value: _on_run_cancelled,
    # HITL pause — the executor posts the approval card separately since appendStream rejects Block Kit
    RunEvent.run_paused.value: _on_run_paused,
    # -------------------------------------------------------------------------
    # Workflow Lifecycle Events
    # -------------------------------------------------------------------------
    WorkflowRunEvent.step_output.value: _on_step_output,
    WorkflowRunEvent.workflow_started.value: _on_workflow_started,
    WorkflowRunEvent.workflow_completed.value: _on_workflow_completed,
    WorkflowRunEvent.workflow_error.value: _on_workflow_error,
    WorkflowRunEvent.workflow_cancelled.value: _on_run_cancelled,
    WorkflowRunEvent.workflow_paused.value: _on_workflow_paused,
    WorkflowRunEvent.step_paused.value: _on_workflow_paused,
    WorkflowRunEvent.step_executor_paused.value: _on_workflow_paused,
    WorkflowRunEvent.step_output_review.value: _on_workflow_paused,
    WorkflowRunEvent.condition_paused.value: _on_workflow_paused,
    WorkflowRunEvent.router_paused.value: _on_workflow_paused,
    # -------------------------------------------------------------------------
    # Workflow Step Events
    # -------------------------------------------------------------------------
    WorkflowRunEvent.step_started.value: _make_wf_handler("step", "", started=True),
    WorkflowRunEvent.step_completed.value: _make_wf_handler("step", "", started=False),
    WorkflowRunEvent.step_error.value: _on_step_error,
    # -------------------------------------------------------------------------
    # Workflow Loop Events
    # -------------------------------------------------------------------------
    WorkflowRunEvent.loop_execution_started.value: _on_loop_execution_started,
    WorkflowRunEvent.loop_iteration_started.value: _on_loop_iteration_started,
    WorkflowRunEvent.loop_iteration_completed.value: _on_loop_iteration_completed,
    WorkflowRunEvent.loop_execution_completed.value: _on_loop_execution_completed,
    # -------------------------------------------------------------------------
    # Workflow Structural Events (factory-generated)
    # -------------------------------------------------------------------------
    WorkflowRunEvent.parallel_execution_started.value: _make_wf_handler("parallel", "Parallel", started=True),
    WorkflowRunEvent.parallel_execution_completed.value: _make_wf_handler("parallel", "Parallel", started=False),
    WorkflowRunEvent.condition_execution_started.value: _make_wf_handler("cond", "Condition", started=True),
    WorkflowRunEvent.condition_execution_completed.value: _make_wf_handler("cond", "Condition", started=False),
    WorkflowRunEvent.router_execution_started.value: _make_wf_handler("router", "Router", started=True),
    WorkflowRunEvent.router_execution_completed.value: _make_wf_handler("router", "Router", started=False),
    WorkflowRunEvent.workflow_agent_started.value: _make_wf_handler(
        "agent", "Running", started=True, name_attr="agent_name"
    ),
    WorkflowRunEvent.workflow_agent_completed.value: _make_wf_handler(
        "agent", "Running", started=False, name_attr="agent_name"
    ),
    WorkflowRunEvent.steps_execution_started.value: _make_wf_handler("steps", "Steps", started=True),
    WorkflowRunEvent.steps_execution_completed.value: _make_wf_handler("steps", "Steps", started=False),
}


async def process_event(ev_raw: str, chunk: BaseRunOutputEvent, state: StreamState, stream: SlackStream) -> bool:
    """
    Process a streaming event and update Slack accordingly.

    Args:
        ev_raw: Raw event name (e.g., "ToolCallStarted", "TeamRunContent")
        chunk: Stream chunk containing event data
        state: StreamState tracking session state
        stream: SlackStream for sending updates

    Returns:
        True if this is a terminal event and the stream loop should break.
    """
    ev = _normalize_event(ev_raw)

    # Suppress nested agent internals in workflow mode
    if state.entity_type == "workflow" and ev in _SUPPRESSED_IN_WORKFLOW:
        return False

    handler = HANDLERS.get(ev)
    if handler:
        return await handler(chunk, state, stream)

    return False
