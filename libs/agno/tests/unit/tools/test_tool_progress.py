"""Any async tool reports its progress with report_tool_progress: streamed as ToolCallUpdated, kept on the call."""

import asyncio
import json
from typing import Any, AsyncIterator, Iterator, List

import pytest

from agno.agent import Agent
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse, ToolExecution
from agno.run.agent import RunOutput, ToolCallCompletedEvent, ToolCallStartedEvent, ToolCallUpdatedEvent
from agno.tools import report_tool_progress


class CallsThenAnswers(Model):
    """Calls the given tools in one turn, then answers with their results."""

    def __init__(self, tool_names: List[str]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._tool_names = tool_names

    def _next(self, messages: Any = None) -> ModelResponse:
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        results = [m.content for m in messages or [] if getattr(m, "role", None) == "tool"]
        if results:
            response.content = "done: " + ", ".join(str(result) for result in results)
        else:
            response.tool_calls = [
                {"id": f"call-{name}", "type": "function", "function": {"name": name, "arguments": json.dumps({})}}
                for name in self._tool_names
            ]
        return response

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(kwargs.get("messages"))

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(kwargs.get("messages"))

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._next(kwargs.get("messages"))

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self._next(kwargs.get("messages"))

    def parse_args(self, *args: Any, **kwargs: Any) -> dict:
        return {}

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return self._next()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._next()


async def resize_images() -> str:
    """Resize the images."""
    report_tool_progress(status="working", message="Resizing 1 of 2", data={"done": 0, "total": 2})
    await asyncio.sleep(0.01)
    report_tool_progress(status="working", message="Resizing 2 of 2", data={"done": 1, "total": 2})
    await asyncio.sleep(0.01)
    return "2 images resized"


async def _stream(agent: Agent) -> List[Any]:
    return [event async for event in agent.arun("go", stream=True, stream_events=True, yield_run_output=True)]


@pytest.mark.asyncio
async def test_a_plain_async_tool_streams_its_progress_and_keeps_the_last():
    events = await _stream(Agent(model=CallsThenAnswers(["resize_images"]), tools=[resize_images], telemetry=False))

    tool_events = [
        e for e in events if isinstance(e, (ToolCallStartedEvent, ToolCallUpdatedEvent, ToolCallCompletedEvent))
    ]
    assert [type(e).__name__ for e in tool_events] == [
        "ToolCallStartedEvent",
        "ToolCallUpdatedEvent",
        "ToolCallUpdatedEvent",
        "ToolCallCompletedEvent",
    ]
    assert [e.tool.progress["message"] for e in tool_events[1:3]] == ["Resizing 1 of 2", "Resizing 2 of 2"]
    assert tool_events[1].tool.progress == {
        "status": "working",
        "message": "Resizing 1 of 2",
        "data": {"done": 0, "total": 2},
    }
    # Progress is not an MCP task, and it never reaches the result the model reads
    assert tool_events[1].tool.mcp_task is None
    completed = tool_events[-1].tool
    assert completed.result == "2 images resized"
    assert completed.progress["message"] == "Resizing 2 of 2"

    # The run's tool call keeps the last progress, and it is saved with the run
    [run] = [e for e in events if isinstance(e, RunOutput)]
    [tool] = run.tools
    assert tool.progress["message"] == "Resizing 2 of 2"
    assert ToolExecution.from_dict(tool.to_dict()).progress == tool.progress


@pytest.mark.asyncio
async def test_concurrent_calls_get_their_own_progress_before_they_complete():
    async def fetch_a() -> str:
        """Fetch A."""
        for step in range(3):
            report_tool_progress(message=f"a {step}", data={"source": "a"})
            await asyncio.sleep(0.01)
        return "a"

    async def fetch_b() -> str:
        """Fetch B."""
        for step in range(3):
            await asyncio.sleep(0.01)
            report_tool_progress(message=f"b {step}", data={"source": "b"})
        await asyncio.sleep(0.05)
        return "b"

    agent = Agent(model=CallsThenAnswers(["fetch_a", "fetch_b"]), tools=[fetch_a, fetch_b], telemetry=False)
    events = await _stream(agent)

    updates = [e for e in events if isinstance(e, ToolCallUpdatedEvent)]
    # The two calls ran at once: their updates interleave
    sources = [e.tool.progress["data"]["source"] for e in updates]
    assert sorted(sources) == ["a", "a", "a", "b", "b", "b"] and sources != sorted(sources)
    # Each update names the call that reported it
    for update in updates:
        source = update.tool.progress["data"]["source"]
        assert update.tool.tool_call_id == f"call-fetch_{source}" and update.tool.tool_name == f"fetch_{source}"
    # And arrives before that call completes
    for name in ("fetch_a", "fetch_b"):
        positions = [
            i for i, e in enumerate(events) if isinstance(e, ToolCallUpdatedEvent) and e.tool.tool_name == name
        ]
        [completed_at] = [
            i for i, e in enumerate(events) if isinstance(e, ToolCallCompletedEvent) and e.tool.tool_name == name
        ]
        assert positions and max(positions) < completed_at
        assert [
            e.tool.progress["message"]
            for e in events
            if isinstance(e, ToolCallUpdatedEvent) and e.tool.tool_name == name
        ] == [f"{name[-1]} {step}" for step in range(3)]


@pytest.mark.asyncio
async def test_an_async_generator_tool_streams_its_progress_as_it_is_iterated():
    async def export_rows():
        """Export the rows."""
        for batch in range(2):
            report_tool_progress(status="working", message=f"Batch {batch + 1} of 2")
            await asyncio.sleep(0.01)
            yield f"batch {batch + 1} exported. "

    events = await _stream(Agent(model=CallsThenAnswers(["export_rows"]), tools=[export_rows], telemetry=False))

    tool_events = [
        e for e in events if isinstance(e, (ToolCallStartedEvent, ToolCallUpdatedEvent, ToolCallCompletedEvent))
    ]
    assert [type(e).__name__ for e in tool_events] == [
        "ToolCallStartedEvent",
        "ToolCallUpdatedEvent",
        "ToolCallUpdatedEvent",
        "ToolCallCompletedEvent",
    ]
    assert [e.tool.progress["message"] for e in tool_events[1:3]] == ["Batch 1 of 2", "Batch 2 of 2"]
    assert all(e.tool.tool_call_id == "call-export_rows" for e in tool_events)
    # The yielded output is the result, without the progress; the call keeps the last progress
    completed = tool_events[-1].tool
    assert completed.result == "batch 1 exported. batch 2 exported. "
    assert completed.progress["message"] == "Batch 2 of 2"
    [run] = [e for e in events if isinstance(e, RunOutput)]
    assert run.tools[0].progress["message"] == "Batch 2 of 2"


@pytest.mark.asyncio
async def test_each_update_keeps_the_data_as_it_was_reported():
    async def collect() -> str:
        """Collect the files."""
        found: dict = {"files": []}
        report_tool_progress(message="Started", data=found)
        found["files"].append("a.txt")
        report_tool_progress(message="Found one", data=found)
        found["files"].append("b.txt")
        return "2 files"

    events = await _stream(Agent(model=CallsThenAnswers(["collect"]), tools=[collect], telemetry=False))

    updates = [e.tool.progress["data"] for e in events if isinstance(e, ToolCallUpdatedEvent)]
    assert updates == [{"files": []}, {"files": ["a.txt"]}]
    [run] = [e for e in events if isinstance(e, RunOutput)]
    assert run.tools[0].progress["data"] == {"files": ["a.txt"]}


@pytest.mark.asyncio
async def test_a_run_that_does_not_stream_keeps_the_last_progress():
    run = await Agent(model=CallsThenAnswers(["resize_images"]), tools=[resize_images], telemetry=False).arun("go")
    [tool] = run.tools
    assert tool.progress["message"] == "Resizing 2 of 2" and tool.result == "2 images resized"


def test_a_sync_tool_or_a_call_outside_a_run_reports_nothing():
    def count() -> str:
        """Count."""
        report_tool_progress(message="counting")
        return "counted"

    # Outside any tool call, reporting does nothing
    report_tool_progress(message="nobody listens")

    run = Agent(model=CallsThenAnswers(["count"]), tools=[count], telemetry=False).run("go")
    [tool] = run.tools
    assert tool.result == "counted" and tool.progress is None
