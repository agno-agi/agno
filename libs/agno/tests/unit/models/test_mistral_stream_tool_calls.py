"""Unit tests for Mistral streamed tool calls: a call split across several SSE
deltas has to come back as one call, not one call per fragment.

Mistral sends the id and function name in the first delta and appends the
argument fragments in the following ones, so the fragments are merged by tool
call index, the same way the Mistral SDK's own accumulator does it.
"""

import json

import pytest

pytest.importorskip("mistralai")
httpx = pytest.importorskip("httpx2")

from mistralai.client import Mistral as MistralClient

from agno.models.message import Message
from agno.models.mistral.mistral import MistralChat


def _stream_body(parts):
    events = [
        {
            "id": "local",
            "created": 1,
            "model": "mistral-small-2603",
            "object": "chat.completion.chunk",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": None,
                    "delta": {"role": "assistant", "content": None, "tool_calls": [part]},
                }
            ],
        }
        for part in parts
    ]
    events.append(
        {
            "id": "local",
            "created": 1,
            "model": "mistral-small-2603",
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "delta": {"content": None}}],
        }
    )
    return "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n"


def _parse_streamed(parts):
    body = _stream_body(parts)

    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    with httpx.Client(transport=httpx.MockTransport(handler), trust_env=False) as transport:
        sdk = MistralClient(api_key="offline", client=transport, server_url="https://mistral.invalid")
        model = MistralChat(mistral_client=sdk)
        chunks = list(
            model.invoke_stream(
                messages=[Message(role="user", content="Weather?")],
                assistant_message=Message(role="assistant"),
            )
        )
        return model.parse_tool_calls([call for chunk in chunks for call in chunk.tool_calls or []])


def test_streamed_tool_call_fragments_merge_into_one_call():
    parsed = _parse_streamed(
        [
            {"index": 0, "id": "call12345", "function": {"name": "weather", "arguments": ""}},
            {"index": 0, "function": {"name": "", "arguments": '{"city"'}},
            {"index": 0, "function": {"name": "", "arguments": ':"Paris"}'}},
        ]
    )

    assert len(parsed) == 1
    assert parsed[0]["id"] == "call12345"
    assert parsed[0]["type"] == "function"
    assert parsed[0]["function"]["name"] == "weather"
    assert parsed[0]["function"]["arguments"] == '{"city":"Paris"}'


def test_streamed_tool_call_fragments_keep_parallel_calls_apart():
    parsed = _parse_streamed(
        [
            {"index": 0, "id": "call_a", "function": {"name": "weather", "arguments": ""}},
            {"index": 1, "id": "call_b", "function": {"name": "time", "arguments": ""}},
            {"index": 0, "function": {"name": "", "arguments": '{"city":"Paris"}'}},
            {"index": 1, "function": {"name": "", "arguments": '{"zone":"IST"}'}},
        ]
    )

    assert [call["id"] for call in parsed] == ["call_a", "call_b"]
    assert [call["function"]["name"] for call in parsed] == ["weather", "time"]
    assert [call["function"]["arguments"] for call in parsed] == [
        '{"city":"Paris"}',
        '{"zone":"IST"}',
    ]


def test_parse_tool_calls_without_index_continues_the_current_call():
    parsed = MistralChat.parse_tool_calls(
        [
            {"id": "call12345", "type": "function", "function": {"name": "weather", "arguments": ""}},
            {"id": "null", "type": "function", "function": {"name": "", "arguments": '{"city"'}},
            {"id": "null", "type": "function", "function": {"name": "", "arguments": ':"Paris"}'}},
        ]
    )

    assert len(parsed) == 1
    assert parsed[0]["id"] == "call12345"
    assert parsed[0]["function"]["arguments"] == '{"city":"Paris"}'


def test_parse_tool_calls_drops_the_index_key():
    parsed = MistralChat.parse_tool_calls(
        [
            {"index": 0, "id": "call12345", "type": "function", "function": {"name": "weather", "arguments": "{}"}},
        ]
    )

    assert parsed == [
        {"id": "call12345", "type": "function", "function": {"name": "weather", "arguments": "{}"}}
    ]
