"""Tests for zero-argument Anthropic tool calls."""

from anthropic.lib.streaming import MessageStopEvent
from anthropic.types import Message, ToolUseBlock, Usage

from agno.models.anthropic.claude import Claude


def _empty_tool_use() -> ToolUseBlock:
    return ToolUseBlock(id="toolu_1", input={}, name="get_status", type="tool_use")


def _message() -> Message:
    return Message(
        id="msg_1",
        content=[_empty_tool_use()],
        model="claude-sonnet-4-5-20250929",
        role="assistant",
        stop_reason="tool_use",
        stop_sequence=None,
        type="message",
        usage=Usage(input_tokens=10, output_tokens=5),
    )


def test_non_streaming_empty_tool_input_is_serialized() -> None:
    result = Claude()._parse_provider_response(_message())

    assert result.tool_calls == [
        {
            "id": "toolu_1",
            "type": "function",
            "function": {"name": "get_status", "arguments": "{}"},
        }
    ]


def test_streaming_empty_tool_input_is_serialized() -> None:
    event = MessageStopEvent(type="message_stop", message=_message())

    result = Claude()._parse_provider_response_delta(event)

    assert result.tool_calls == [
        {
            "id": "toolu_1",
            "type": "function",
            "function": {"name": "get_status", "arguments": "{}"},
        }
    ]
