import json
from datetime import datetime, timezone
from itertools import count

import pytest
from pydantic import BaseModel

from agno.models.message import Message
from agno.models.response import ToolExecution
from agno.os.interfaces.vercel import (
    async_stream_agno_response_as_ui_message_parts,
    sse_encode,
    stream_agno_response_as_ui_message_parts,
)
from agno.reasoning.step import ReasoningStep
from agno.run import agent, team


@pytest.fixture(params=[agent, team], ids=["agent", "team"])
def events(request):
    return request.param


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def translate(request, monkeypatch):
    async def collect(chunks, message_id="message-1"):
        ids = count(1)
        monkeypatch.setattr("agno.os.interfaces.vercel.handlers.uuid4", lambda: f"part-{next(ids)}")
        if request.param:

            async def source():
                for chunk in chunks:
                    yield chunk

            return [part async for part in async_stream_agno_response_as_ui_message_parts(source(), message_id)]
        return list(stream_agno_response_as_ui_message_parts(iter(chunks), message_id))

    return collect


START = [{"type": "start", "messageId": "message-1"}, {"type": "start-step"}]
END = [{"type": "finish-step"}, {"type": "finish"}]


def text_parts(text, part_id="part-1"):
    return [
        {"type": "text-start", "id": part_id},
        {"type": "text-delta", "id": part_id, "delta": text},
        {"type": "text-end", "id": part_id},
    ]


def tool_input(tool_id):
    return [
        {"type": "finish-step"},
        {"type": "start-step"},
        {"type": "tool-input-start", "toolCallId": tool_id, "toolName": "lookup"},
        {"type": "tool-input-available", "toolCallId": tool_id, "toolName": "lookup", "input": {"query": tool_id}},
    ]


def assert_stream(parts):
    """Check lifecycle IDs and the exact SSE envelope, including the final marker."""
    assert parts[0]["type"] == "start"
    assert parts[-1] == {"type": "finish"}
    assert sum(part["type"] == "finish" for part in parts) == 1
    open_spans = set()
    step_open = False
    for part in parts:
        kind = part["type"]
        if kind == "start-step":
            assert not step_open
            step_open = True
        elif kind == "finish-step":
            assert step_open
            assert not open_spans
            step_open = False
        elif kind in ("text-start", "reasoning-start"):
            assert step_open
            key = (kind.removesuffix("-start"), part["id"])
            assert key not in open_spans
            open_spans.add(key)
        elif kind in ("text-delta", "reasoning-delta"):
            assert (kind.removesuffix("-delta"), part["id"]) in open_spans
        elif kind in ("text-end", "reasoning-end"):
            open_spans.remove((kind.removesuffix("-end"), part["id"]))
    assert not open_spans
    assert not step_open
    wire = "".join(sse_encode(part) for part in parts) + sse_encode()
    frames = wire.split("\n\n")
    assert frames[-2:] == ["data: [DONE]", ""]
    assert [json.loads(frame.removeprefix("data: ")) for frame in frames[:-2]] == parts


@pytest.mark.asyncio
async def test_text_only(events, translate):
    parts = await translate(
        [
            events.RunStartedEvent(),
            events.RunContentEvent(content="Hello"),
            events.RunContentEvent(content=" world"),
            events.RunCompletedEvent(content="Hello world"),
        ]
    )
    assert (
        parts
        == START
        + [
            {"type": "text-start", "id": "part-1"},
            {"type": "text-delta", "id": "part-1", "delta": "Hello"},
            {"type": "text-delta", "id": "part-1", "delta": " world"},
            {"type": "text-end", "id": "part-1"},
        ]
        + END
    )
    assert_stream(parts)


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit_end", [False, True])
async def test_reasoning_then_text(events, translate, explicit_end):
    chunks = [events.ReasoningStartedEvent(), events.ReasoningContentDeltaEvent(reasoning_content="Think")]
    if explicit_end:
        chunks.append(events.ReasoningCompletedEvent())
    chunks.extend([events.RunContentEvent(content="Answer"), events.RunCompletedEvent()])
    parts = await translate(chunks)
    assert (
        parts
        == START
        + [
            {"type": "reasoning-start", "id": "part-1"},
            {"type": "reasoning-delta", "id": "part-1", "delta": "Think"},
            {"type": "reasoning-end", "id": "part-1"},
        ]
        + text_parts("Answer", "part-2")
        + END
    )
    assert_stream(parts)


@pytest.mark.asyncio
async def test_reasoning_step(events, translate):
    step = ReasoningStep(title="Compare", reasoning="Read data", action="Search", result="Found", confidence=0.8)
    parts = await translate([events.ReasoningStepEvent(content=step)])
    assert (
        parts
        == START
        + [
            {"type": "reasoning-start", "id": "part-1"},
            {
                "type": "reasoning-delta",
                "id": "part-1",
                "delta": "## Step 1: Compare\nRead data\nAction: Search\nResult: Found\nConfidence: 0.8\n\n",
            },
            {"type": "reasoning-end", "id": "part-1"},
        ]
        + END
    )
    assert_stream(parts)


@pytest.mark.asyncio
@pytest.mark.parametrize("parallel", [False, True])
async def test_two_tool_calls(events, translate, parallel):
    tools = [
        ToolExecution(tool_call_id=key, tool_name="lookup", tool_args={"query": key}, result=key)
        for key in ("one", "two")
    ]
    chunks = [events.RunContentEvent(content="Searching")]
    expected = START + text_parts("Searching")
    for tool in tools:
        chunks.append(events.ToolCallStartedEvent(tool=tool))
        expected += tool_input(tool.tool_call_id)
        if not parallel:
            chunks.append(events.ToolCallCompletedEvent(tool=tool))
            expected.append({"type": "tool-output-available", "toolCallId": tool.tool_call_id, "output": tool.result})
    if parallel:
        for tool in tools:
            chunks.append(events.ToolCallCompletedEvent(tool=tool))
            expected.append({"type": "tool-output-available", "toolCallId": tool.tool_call_id, "output": tool.result})
    chunks.extend([events.RunContentEvent(content="Done"), events.RunCompletedEvent()])
    parts = await translate(chunks)
    assert parts == expected + text_parts("Done", "part-2") + END
    assert_stream(parts)


@pytest.mark.asyncio
@pytest.mark.parametrize("error_event", [False, True])
async def test_tool_error(events, translate, error_event):
    tool = ToolExecution(
        tool_call_id="one", tool_name="lookup", tool_args={"query": "one"}, result="Failed", tool_call_error=True
    )
    completed = (
        events.ToolCallErrorEvent(tool=tool, error="Failed")
        if error_event
        else events.ToolCallCompletedEvent(tool=tool)
    )
    parts = await translate(
        [events.ToolCallStartedEvent(tool=tool), completed, events.RunContentEvent(content="Try again")]
    )
    assert (
        parts
        == START
        + tool_input("one")
        + [
            {"type": "tool-output-error", "toolCallId": "one", "errorText": "Failed"},
        ]
        + text_parts("Try again")
        + END
    )
    assert_stream(parts)


@pytest.mark.asyncio
@pytest.mark.parametrize("reasoning", [False, True])
async def test_mid_stream_error(events, translate, reasoning):
    chunk = (
        events.ReasoningContentDeltaEvent(reasoning_content="Partial")
        if reasoning
        else events.RunContentEvent(content="Partial")
    )
    parts = await translate(
        [
            chunk,
            events.RunErrorEvent(content="Unavailable"),
            events.RunContentEvent(content="Ignored"),
            events.RunCompletedEvent(),
        ]
    )
    prefix = "reasoning" if reasoning else "text"
    assert (
        parts
        == START
        + [
            {"type": f"{prefix}-start", "id": "part-1"},
            {"type": f"{prefix}-delta", "id": "part-1", "delta": "Partial"},
            {"type": f"{prefix}-end", "id": "part-1"},
            {"type": "error", "errorText": "Unavailable"},
        ]
        + END
    )
    assert_stream(parts)


@pytest.mark.asyncio
@pytest.mark.parametrize("terminal", [None, "RunCompletedEvent", "RunPausedEvent", "RunCancelledEvent"])
async def test_terminal_paths(events, translate, terminal):
    chunks = [events.RunContentEvent(content="Partial")]
    if terminal:
        chunks.append(getattr(events, terminal)())
    parts = await translate(chunks)
    assert parts == START + text_parts("Partial") + END
    assert_stream(parts)


@pytest.mark.asyncio
async def test_empty_stream(translate):
    parts = await translate([])
    assert parts == START + END
    assert_stream(parts)


@pytest.mark.asyncio
async def test_content_extraction(events, translate):
    chunk = events.RunContentEvent(content="Fallback")
    chunk.messages = [
        Message(role="assistant", content="Old"),
        Message(
            role="assistant",
            content=[
                {"type": "text", "text": "Selected"},
                {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
            ],
        ),
        Message(role="user", content="Ignored"),
    ]
    parts = await translate([events.RunContentEvent(content=None), chunk])
    assert parts == START + text_parts("Selected") + END
    assert_stream(parts)


@pytest.mark.asyncio
async def test_custom_event(events, translate):
    chunk = events.CustomEvent(content={"progress": 1})
    parts = await translate([chunk])
    assert parts == START + [{"type": "data-agno-custom", "data": {"content": {"progress": 1}}}] + END
    assert_stream(parts)


@pytest.mark.asyncio
async def test_custom_event_with_non_json_value(events, translate):
    timestamp = datetime(2026, 12, 8, tzinfo=timezone.utc)
    parts = await translate([events.CustomEvent(content={"timestamp": timestamp})])
    wire = "".join(sse_encode(part) for part in parts) + sse_encode()
    decoded = [json.loads(frame[6:]) for frame in wire.split("\n\n")[:-2]]
    assert decoded == START + [{"type": "data-agno-custom", "data": {"content": {"timestamp": str(timestamp)}}}] + END
    assert wire.endswith('data: {"type":"finish"}\n\ndata: [DONE]\n\n')
    assert_stream(decoded)


@pytest.mark.asyncio
async def test_member_with_output_schema(events, translate):
    class ResearchResult(BaseModel):
        summary: str
        price: float

    result = ResearchResult(summary="Research complete", price=42.0)
    identity = (
        {"agent_id": "finance", "agent_name": "Finance"}
        if events is agent
        else {"team_id": "finance", "team_name": "Finance"}
    )
    parts = await translate(
        [
            team.RunStartedEvent(run_id="leader"),
            events.RunContentEvent(
                content=result,
                **identity,
                run_id="member-1",
                parent_run_id="leader",
            ),
            team.RunContentEvent(content="Answer"),
            team.RunCompletedEvent(),
        ]
    )
    assert (
        parts
        == START
        + [
            {
                "type": "data-agno-member",
                "data": {
                    "agent_id": "finance",
                    "agent_name": "Finance",
                    "run_id": "member-1",
                    "status": "content",
                    "content": result.model_dump_json(indent=2, exclude_none=True),
                },
                "transient": True,
            }
        ]
        + text_parts("Answer")
        + END
    )
    assert_stream(parts)


@pytest.mark.asyncio
async def test_duplicate_tools_and_missing_start(events, translate):
    tool = ToolExecution(tool_call_id="one", tool_name="lookup", tool_args={"query": "one"})
    parts = await translate(
        [
            events.ToolCallStartedEvent(),
            events.ToolCallCompletedEvent(tool=tool),
            events.ToolCallStartedEvent(tool=tool),
            events.ToolCallCompletedEvent(tool=tool),
        ]
    )
    assert (
        parts
        == START + tool_input("one") + [{"type": "tool-output-available", "toolCallId": "one", "output": None}] + END
    )
    assert_stream(parts)


@pytest.mark.asyncio
async def test_run_id_used_as_message_id(events, translate):
    parts = await translate([events.RunStartedEvent(run_id="run-1")], message_id=None)
    assert parts == [{"type": "start", "messageId": "run-1"}, {"type": "start-step"}] + END
    assert_stream(parts)


def test_sse_escaping():
    part = {"type": "text-delta", "id": "text", "delta": 'Line 1\nLine 2 "quoted" café'}
    encoded = sse_encode(part)
    assert len(encoded.splitlines()) == 2
    assert json.loads(encoded[6:]) == part
    assert sse_encode() == "data: [DONE]\n\n"


@pytest.mark.asyncio
async def test_interleaved_members_do_not_close_leader(translate):
    first = {"agent_id": "finance", "agent_name": "Finance", "run_id": "member-1", "parent_run_id": "leader"}
    second = {"agent_id": "web", "agent_name": "Web", "run_id": "member-2", "parent_run_id": "leader"}
    tool = ToolExecution(tool_call_id="member-tool", tool_name="lookup", tool_args={"ticker": "NVDA"}, result="42")
    chunks = [
        team.RunStartedEvent(run_id="leader"),
        team.RunContentEvent(content="Comparing "),
        agent.RunStartedEvent(**first),
        agent.RunStartedEvent(**second),
        agent.ToolCallStartedEvent(tool=tool, **first),
        agent.RunContentEvent(content="member answer", **second),
        agent.ReasoningContentDeltaEvent(reasoning_content="member thinking", **first),
        agent.ToolCallCompletedEvent(tool=tool, **first),
        agent.RunCompletedEvent(**first),
        agent.RunErrorEvent(content="search failed", **second),
        team.RunContentEvent(content="results"),
        team.RunCompletedEvent(),
    ]
    parts = await translate(chunks)
    member_parts = [p for p in parts if p["type"] == "data-agno-member"]
    assert [p["data"]["status"] for p in member_parts] == [
        "started",
        "started",
        "tool-started",
        "content",
        "reasoning",
        "tool-completed",
        "completed",
        "error",
    ]
    assert all(p["transient"] is True for p in member_parts)
    assert member_parts[0]["data"]["agent_id"] == "finance"
    assert member_parts[1]["data"]["agent_name"] == "Web"
    assert member_parts[2]["data"]["tool"]["tool_call_id"] == "member-tool"
    assert member_parts[3]["data"]["content"] == "member answer"
    assert [p for p in parts if p["type"] != "data-agno-member"] == START + [
        {"type": "text-start", "id": "part-1"},
        {"type": "text-delta", "id": "part-1", "delta": "Comparing "},
        {"type": "text-delta", "id": "part-1", "delta": "results"},
        {"type": "text-end", "id": "part-1"},
    ] + END
    assert_stream(parts)


@pytest.mark.asyncio
@pytest.mark.parametrize("requirements_only", [False, True])
async def test_pause_exposes_unresolved_tools(events, translate, requirements_only):
    from agno.run.requirement import RunRequirement

    tools = [
        ToolExecution(
            tool_call_id="confirm", tool_name="lookup", tool_args={"query": "confirm"}, requires_confirmation=True
        ),
        ToolExecution(
            tool_call_id="external",
            tool_name="lookup",
            tool_args={"query": "external"},
            external_execution_required=True,
        ),
    ]
    pause = events.RunPausedEvent(
        tools=None if requirements_only else tools,
        requirements=[RunRequirement(tool_execution=t) for t in tools],
    )
    parts = await translate([events.RunStartedEvent(), events.ReasoningStartedEvent(), pause])
    assert [p["toolCallId"] for p in parts if p["type"] == "tool-input-available"] == ["confirm", "external"]
    assert not any(p["type"].startswith("tool-output-") for p in parts)
    assert_stream(parts)
