"""Tracing for the execution path shared by external agents.

Only setup_tracing imports the optional instrumentation. Each invocation owns its
spans, including when the same agent is running in several sessions at once.
"""

import asyncio
import json
import re
from contextlib import suppress
from time import time_ns
from typing import Any, AsyncIterator, Dict, Optional, Set

from agno.exceptions import redact_secrets
from agno.models.response import ToolExecution
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunErrorEvent,
    RunOutput,
    RunPausedEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)
from agno.run.base import RunStatus

SCOPE = "agno.agents.external"
_tracer: Any = None
_provider: Any = None


def configure(provider: Any) -> None:
    from openinference.instrumentation import OITracer, TraceConfig  # type: ignore[import-not-found]

    global _provider, _tracer
    _tracer = OITracer(provider.get_tracer(SCOPE), config=TraceConfig())
    _provider = provider


def _text(value: Any) -> str:
    # Don't serialize message histories, attachments or arbitrary SDK objects.
    if not isinstance(value, str):
        return f"[{type(value).__name__}]"
    return redact_secrets(value[:8192].replace("\x00", "")) + ("… [truncated]" if len(value) > 8192 else "")


def _tool_input(tool: ToolExecution) -> str:
    # Commands may contain inline credentials, heredocs or entire files. Record
    # the executable, file names and operation, never arbitrary argument values.
    args = tool.tool_args or {}
    summary: Dict[str, Any] = {}
    name = tool.tool_name or ""
    if name in ("Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "NotebookEdit", "imageView"):
        for key in ("path", "file_path", "notebook_path"):
            if isinstance(args.get(key), str):
                summary[key] = _text(args[key][:512])
    if name in ("web_search", "WebSearch") and isinstance(args.get("query"), str):
        summary["query"] = _text(args["query"][:512])
    if name in ("Agent", "Task") and isinstance(args.get("subagent_type"), str):
        summary["subagent_type"] = _text(args["subagent_type"][:128])
    command = args.get("command")
    if name in ("shell", "Bash") and isinstance(command, str):
        # Codex wraps commands in a login shell. Skip its prefix.
        command = re.sub(r"""^(?:/[^ ]*/)?(?:bash|sh|zsh) -[lc]+ ['"]?""", "", command[:512].strip())
        match = re.match(r"""(?:[\w./-]*/)?([a-zA-Z][\w.-]{0,40})(?:\s|['"]?$)""", command)
        if match:
            executable = match.group(1)
            parts = command[match.end() :].split()
            subcommands = ("status", "diff", "show", "log", "test", "run", "build", "-m", "-c")
            if executable in ("git", "uv", "npm", "pnpm", "python", "python3") and parts and parts[0] in subcommands:
                executable += " " + parts[0]
            summary["command"] = _text(executable)
    # Both summaries come from the harness's structured file operations.
    field = "changes" if name == "apply_patch" else "actions"
    changes = args.get(field)
    if name in ("apply_patch", "shell") and isinstance(changes, list):
        summary[field] = [
            {key: _text(change[key][:256]) for key in ("path", "kind") if isinstance(change.get(key), str)}
            for change in changes[:10]
            if isinstance(change, dict)
        ]
    if not summary and args:
        summary["argument_count"] = len(args)
    return json.dumps(summary, ensure_ascii=False)


def start(agent: Any, prompt: Any, kwargs: Dict[str, Any]) -> Optional["RunTrace"]:
    if _tracer is None:
        return None
    # An instrumentor or exporter failure must never prevent execution.
    with suppress(Exception):
        from opentelemetry import trace

        from agno.db.schemas.scheduler import REQUESTED_FROM_METADATA_KEY

        if trace.get_tracer_provider() is not _provider:
            return None
        name = agent.name or agent.get_id()
        continuation = kwargs.get("continuation")
        model, provider = agent._run_model()
        metadata = kwargs.get("metadata")
        requested = metadata.get(REQUESTED_FROM_METADATA_KEY) if isinstance(metadata, dict) else None
        parent_id = kwargs.get("_parent_run_id")
        if not parent_id and isinstance(requested, dict):
            parent_id = requested.get("run_id")
        attributes = {
            "llm.model_name": model,
            "llm.provider": provider,
            "openinference.span.kind": "AGENT",
            "agno.agent.id": agent.get_id(),
            "agent.name": name,
            "agno.agent.sdk": agent.sdk,
            "agno.run.id": kwargs["run_id"],
            "session.id": kwargs["session_id"],
            "user.id": kwargs.get("user_id"),
            "agno.parent.run.id": parent_id,
            "agno.parent.team.id": kwargs.get("_team_id"),
            "agno.parent.workflow.id": kwargs.get("_workflow_id"),
            "agno.run.source_id": getattr(continuation, "source_run_id", None),
            "input.value": _text(agent._input_text(prompt)),
        }
        span = _tracer.start_span(f"{name}.run", attributes={k: v for k, v in attributes.items() if v is not None})
        if span.is_recording():
            return RunTrace(span, kwargs, trace)
    return None


class RunTrace:
    def __init__(self, span: Any, kwargs: Dict[str, Any], trace: Any):
        self.span = span
        self.trace = trace
        self.tools: Dict[str, Any] = {}
        self.seen: Set[str] = set()
        self.identity = {"agno.run.id": kwargs["run_id"], "session.id": kwargs["session_id"]}
        if kwargs.get("user_id"):
            self.identity["user.id"] = kwargs["user_id"]
        self.prefix = len(getattr(kwargs.get("continuation"), "tools", None) or [])
        self.finished = False
        self.streamed = False
        self.batch: Dict[Any, Any] = {}

    def _end(self, span: Any, end_ns: Optional[int] = None) -> None:
        from agno.tracing.exporter import _async_batch

        token = _async_batch.set(self.batch)
        try:
            span.end(end_time=end_ns)
        finally:
            _async_batch.reset(token)

    async def flush(self) -> None:
        for exporter, spans in self.batch.items():
            with suppress(Exception):
                await exporter._do_async_export(spans)
        self.batch.clear()

    def active(self) -> Any:
        # Don't let OTel record raw exceptions (which can include credentials).
        return self.trace.use_span(self.span, record_exception=False, set_status_on_exception=False)

    def tool(
        self,
        tool: ToolExecution,
        *,
        completed: bool,
        start_ns: Optional[int] = None,
        end_ns: Optional[int] = None,
        outcome: Optional[str] = None,
    ) -> None:
        with suppress(Exception):
            key = tool.tool_call_id or str(id(tool))
            if key in self.seen or self.finished:
                return
            span = self.tools.get(key)
            if span is None:
                name = _text(tool.tool_name or "tool")
                if tool.requires_confirmation:
                    name = f"Approve {name}"
                elif tool.requires_user_input:
                    name = f"Answer {name}"
                parent = self.tools.get(tool.parent_tool_call_id or "", self.span)
                attributes = {
                    **self.identity,
                    "openinference.span.kind": "TOOL",
                    "tool.name": _text(tool.tool_name or "tool"),
                    "input.value": _tool_input(tool),
                }
                if tool.tool_call_id:
                    attributes["tool.call.id"] = tool.tool_call_id
                if completed and start_ns is None:
                    # Result-only harnesses report an observation, not an interval.
                    start_ns = end_ns = end_ns or time_ns()
                    attributes["agno.tool.timing"] = "observed"
                span = _tracer.start_span(
                    name, context=self.trace.set_span_in_context(parent), attributes=attributes, start_time=start_ns
                )
                self.tools[key] = span
            if not completed:
                return
            self.seen.add(key)
            del self.tools[key]
            try:
                if outcome:
                    span.set_attribute("output.value", outcome)
                elif tool.result is not None:
                    # Even successful stdout, patches and MCP responses can be secrets.
                    size = len(tool.result)
                    span.set_attribute("output.value", f"{size} characters" if size else "Empty result")
                if tool.tool_call_error:
                    span.set_status(self.trace.StatusCode.ERROR, "Tool failed")
                else:
                    span.set_status(self.trace.StatusCode.OK)
            finally:
                self._end(span, end_ns)

    def approval(self, tool: ToolExecution) -> None:
        outcome = "answered" if tool.requires_user_input else ("approved" if tool.confirmed else "denied")
        self.tool(tool, completed=True, outcome=outcome)

    def event(self, item: Any) -> None:
        with suppress(Exception):
            if isinstance(item, (ToolCallStartedEvent, ToolCallCompletedEvent)) and item.tool:
                self.streamed = True
                self.tool(item.tool, completed=isinstance(item, ToolCallCompletedEvent))
            elif isinstance(item, RunPausedEvent):
                for requirement in item.requirements or []:
                    if requirement.tool_execution:
                        self.tool(requirement.tool_execution, completed=False)
            elif isinstance(item, (RunCompletedEvent, RunErrorEvent, RunCancelledEvent)):
                status = RunStatus.completed
                if isinstance(item, RunErrorEvent):
                    status = RunStatus.error
                elif isinstance(item, RunCancelledEvent):
                    status = RunStatus.cancelled
                self.finish(status, item)

    def finish(self, status: RunStatus, result: Any = None) -> None:
        if self.finished:
            return
        with suppress(Exception):
            # Don't replay a stream's saved tool copies or a fork's retained transcript.
            if isinstance(result, RunOutput) and not self.streamed:
                for tool in (result.tools or [])[self.prefix :]:
                    if tool.tool_call_id not in self.tools:
                        self.tool(tool, completed=True)
            self.span.set_attribute("agno.run.status", status.value)
            if status == RunStatus.completed:
                self.span.set_status(self.trace.StatusCode.OK)
                if result.content is not None:
                    self.span.set_attribute("output.value", _text(result.content))
            else:
                # SDK failures may echo an entire request, local paths or credentials.
                message = "Run cancelled" if status == RunStatus.cancelled else "Run failed"
                error_type = getattr(result, "error_type", None) or (getattr(result, "metadata", None) or {}).get(
                    "error_type"
                )
                if isinstance(error_type, str) and error_type.isidentifier():
                    self.span.set_attribute("error.type", error_type)
                    message += f" ({error_type})"
                self.span.set_status(self.trace.StatusCode.ERROR, message)
            for key, value in (
                ("llm.model_name", getattr(result, "model", None)),
                ("llm.provider", getattr(result, "model_provider", None)),
            ):
                if value:
                    self.span.set_attribute(key, value)
            metrics = getattr(result, "metrics", None)
            if metrics:
                for key, value in (
                    ("prompt", metrics.input_tokens),
                    ("completion", metrics.output_tokens),
                    ("total", metrics.total_tokens),
                    ("prompt_details.cache_read", metrics.cache_read_tokens),
                    ("prompt_details.cache_write", metrics.cache_write_tokens),
                    ("completion_details.reasoning", metrics.reasoning_tokens),
                ):
                    if value:
                        self.span.set_attribute("llm.token_count." + key, value)
        self.finished = True
        for span in reversed(list(self.tools.values())):
            with suppress(Exception):
                span.set_status(self.trace.StatusCode.ERROR, "Tool interrupted")
                self._end(span)
        self.tools.clear()
        with suppress(Exception):
            self._end(self.span)


async def stream(agent: Any, prompt: Any, kwargs: Dict[str, Any]) -> AsyncIterator[Any]:
    """Activate the run only while advancing the producer, never in the consumer."""
    run = start(agent, prompt, kwargs)
    # Some sandbox coordinators supply the final result without a terminal event.
    hide_result = run is not None and agent.sandbox is not None and not kwargs.get("yield_run_output")
    if hide_result:
        kwargs["yield_run_output"] = True
    events = agent._execute_stream(prompt, _trace=run, **kwargs)
    try:
        while True:
            try:
                if run is None:
                    item = await events.__anext__()
                else:
                    with run.active():
                        item = await events.__anext__()
                    if isinstance(item, RunOutput):
                        run.finish(item.status, item)
                    else:
                        run.event(item)
                    if run.finished and run.batch:
                        await run.flush()
                    if hide_result and isinstance(item, RunOutput):
                        continue
            except StopAsyncIteration:
                break
            yield item
    except (GeneratorExit, asyncio.CancelledError):
        if run:
            run.finish(RunStatus.cancelled)
        raise
    finally:
        try:
            await events.aclose()
        finally:
            if run:
                run.finish(RunStatus.error)
                await run.flush()
