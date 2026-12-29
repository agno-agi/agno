"""Let a running tool call report its progress while the run streams, such as a step it reached or its MCP task's status."""

from contextlib import contextmanager
from copy import deepcopy
from contextvars import ContextVar
from typing import Any, Callable, Dict, Iterator, Optional

# Set by the async tool loop for each call it runs: hands an update to the loop, which streams it
_report: ContextVar[Optional[Callable[[Dict[str, Any]], None]]] = ContextVar("agno_tool_call_update", default=None)


def report_tool_progress(
    status: Optional[str] = None, message: Optional[str] = None, data: Optional[Dict[str, Any]] = None
) -> None:
    """Report the running tool call's progress: a status, a message for the person, and any extra data.

    The run streams it as a ``ToolCallUpdated`` event, and the call keeps the last one as ``progress``.
    That is only the last report, kept after the call ends: a status such as "working" can remain on a finished
    call, so a client goes by ``ToolCallCompleted`` to know the call ended.
    Works in an async tool an agent runs, a coroutine or an async generator. Does nothing anywhere else, such
    as in a sync tool.
    """
    # A copy of the data as it is now: the tool changing it later must not rewrite an update already sent
    _send({"progress": {"status": status, "message": message, "data": deepcopy(data) if data else None}})


def report_mcp_task(mcp_task: Dict[str, Any]) -> None:
    """Report the running call's MCP task: its status as the call's progress, with the task's details beside it."""
    progress = {"status": mcp_task.get("status"), "message": mcp_task.get("status_message"), "data": None}
    _send({"progress": progress, "mcp_task": dict(mcp_task)})


def _send(fields: Dict[str, Any]) -> None:
    report = _report.get()
    if report is not None:
        report(fields)


@contextmanager
def reporting_tool_call_updates(report: Callable[[Dict[str, Any]], None]) -> Iterator[None]:
    """Route the updates of the call run inside this block to ``report``."""
    token = _report.set(report)
    try:
        yield
    finally:
        _report.reset(token)
