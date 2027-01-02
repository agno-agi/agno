"""Collect usage produced inside a tool, including tools executed concurrently."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, AsyncIterator, Dict, Iterator, List, Optional, Tuple, TypeVar, Union

from agno.metrics import RunMetrics, accumulate_eval_metrics, accumulate_model_metrics

if TYPE_CHECKING:
    from agno.metrics import MessageMetrics
    from agno.models.base import Model
    from agno.models.decision.base import DecisionModel
    from agno.models.response import ModelResponse
    from agno.run.agent import RunOutput
    from agno.run.team import TeamRunOutput

_T = TypeVar("_T")


class _ToolUsage:
    def __init__(self) -> None:
        self.requests: Dict[int, Tuple["ModelResponse", Union["Model", "DecisionModel"]]] = {}
        # A helper can claim the request through its assistant message instead of
        # the raw response. Retain the object until the tool exits to prevent id reuse.
        self.message_requests: Dict[int, Tuple["MessageMetrics", int]] = {}
        self.children: Dict[int, Union["RunOutput", "TeamRunOutput"]] = {}
        self.embeddings: List[RunMetrics] = []

    def merge(self, target: RunMetrics) -> None:
        from agno.metrics import merge_background_metrics

        for response, model in self.requests.values():
            accumulate_model_metrics(response, model, "tool_model", target)
        for child in self.children.values():
            # Teams already include their members. Workflow steps are collected here
            # and belong to the workflow row, which may live in another database.
            if child.metrics is target or (child.parent_run_id and not child.workflow_step_id):
                continue
            owner = child.parent_run_id or child.run_id
            accumulate_eval_metrics(child.metrics, target, prefix="tool", child_run_id=owner)
        merge_background_metrics(target, self.embeddings)


_active: ContextVar[Optional[_ToolUsage]] = ContextVar("tool_usage", default=None)


@contextmanager
def _track_retrieval(metrics: Optional[RunMetrics]) -> Iterator[None]:
    """Bill context retrieval to its own run, including when nested inside a tool."""
    if metrics is None:
        yield
        return
    usage = _ToolUsage()
    token = _active.set(usage)
    try:
        yield
    finally:
        _active.reset(token)
        usage.merge(metrics)


def _track_tool_calls(calls: Iterator[_T], metrics: Optional[RunMetrics]) -> Iterator[_T]:
    if metrics is None:
        yield from calls
        return
    usage = _ToolUsage()
    try:
        while True:
            # Reset before yielding to avoid capturing work done by the consumer of a stream.
            token = _active.set(usage)
            try:
                event = next(calls)
            except StopIteration:
                return
            finally:
                _active.reset(token)
            yield event
    finally:
        usage.merge(metrics)


async def _atrack_tool_calls(calls: AsyncIterator[_T], metrics: Optional[RunMetrics]) -> AsyncIterator[_T]:
    if metrics is None:
        async for event in calls:
            yield event
        return
    usage = _ToolUsage()
    try:
        while True:
            token = _active.set(usage)
            try:
                event = await calls.__anext__()
            except StopAsyncIteration:
                return
            finally:
                _active.reset(token)
            yield event
    finally:
        usage.merge(metrics)
