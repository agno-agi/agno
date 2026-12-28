"""Streamed tool calls follow the turn's stop_reason, as non-streamed ones do.

A turn cut off by max_tokens can end in a tool_use block whose input is incomplete. The stream used to
emit each tool_use block at its content_block_stop, before stop_reason was known, so the agent ran the
tool with whatever part of the arguments had arrived.
"""

import pytest
from anthropic.lib.streaming import MessageStopEvent
from anthropic.types import ContentBlockStopEvent, Message, ToolUseBlock, Usage

from agno.models.anthropic.claude import Claude


def _tool_use(id: str, name: str, input: dict) -> ToolUseBlock:
    return ToolUseBlock(id=id, input=input, name=name, type="tool_use")


def _message(stop_reason: str, content: list) -> Message:
    return Message(
        id="msg_1",
        content=content,
        model="claude-sonnet-4-5-20250929",
        role="assistant",
        stop_reason=stop_reason,
        stop_sequence=None,
        type="message",
        usage=Usage(input_tokens=10, output_tokens=5),
    )


def _stream_tool_calls(message: Message) -> list:
    """Every tool call the stream parser emits for this message's events."""
    model = Claude()
    calls: list = []
    for index, block in enumerate(message.content):
        stop = ContentBlockStopEvent(type="content_block_stop", index=index)
        stop.content_block = block  # type: ignore[attr-defined]  # the SDK's MessageStream attaches it
        calls.extend(model._parse_provider_response_delta(stop).tool_calls)
    calls.extend(
        model._parse_provider_response_delta(MessageStopEvent(type="message_stop", message=message)).tool_calls
    )
    return calls


def test_streamed_tool_use_turn_yields_every_call_once() -> None:
    message = _message(
        "tool_use",
        [_tool_use("toolu_1", "get_weather", {"city": "Paris"}), _tool_use("toolu_2", "get_time", {"tz": "UTC"})],
    )

    assert _stream_tool_calls(message) == [
        {"id": "toolu_1", "type": "function", "function": {"name": "get_weather", "arguments": '{"city": "Paris"}'}},
        {"id": "toolu_2", "type": "function", "function": {"name": "get_time", "arguments": '{"tz": "UTC"}'}},
    ]


@pytest.mark.parametrize("stop_reason", ["max_tokens", "end_turn", "refusal"])
def test_streamed_tool_use_is_not_run_unless_the_turn_stopped_for_it(stop_reason: str) -> None:
    # max_tokens hit while Claude was writing {"city": "Paris", "units": "fahr: the SDK's partial
    # parse keeps only the finished keys.
    message = _message(stop_reason, [_tool_use("toolu_1", "get_weather", {"city": "Paris"})])

    assert _stream_tool_calls(message) == []
    assert Claude()._parse_provider_response(message).tool_calls == []
