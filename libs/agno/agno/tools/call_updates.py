"""Let a running tool call report news about itself, such as its MCP task's status, while the run streams."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Dict, Iterator, Optional

# Set by the async tool loop for each call it runs: hands an update to the loop, which streams it
_report: ContextVar[Optional[Callable[[Dict[str, Any]], None]]] = ContextVar("agno_tool_call_update", default=None)


def report_tool_call_update(mcp_task: Dict[str, Any]) -> None:
    """Report the running call's MCP task. Does nothing outside a call the async tool loop runs."""
    report = _report.get()
    if report is not None:
        report({"mcp_task": dict(mcp_task)})


@contextmanager
def reporting_tool_call_updates(report: Callable[[Dict[str, Any]], None]) -> Iterator[None]:
    """Route the updates of the call run inside this block to ``report``."""
    token = _report.set(report)
    try:
        yield
    finally:
        _report.reset(token)
