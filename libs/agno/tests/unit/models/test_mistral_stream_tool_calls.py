"""Regression tests for streamed Mistral tool-call argument fragments (#12356).

Mistral streams one tool call across several deltas: the first delta carries the
call id and function name, and the following deltas carry argument fragments
while repeating the stream index and sending the id as the string "null".
Agno used to hand every fragment to the executor as its own call, so a single
call was never assembled. These tests pin the assembly by index.
"""

import json
from typing import Any, Dict, List, Tuple

import pytest

pytest.importorskip("mistralai")
pytest.importorskip("httpx2")

import httpx2 as httpx
from mistralai.client import Mistral
from mistralai.client.models import CompletionChunk, CompletionEvent

from agno.agent import Agent
from agno.models.mistral import MistralChat

FRAGMENTS: List[Dict[str, Any]] = [
    {"index": 0, "id": "call12345", "function": {"name": "weather", "arguments": ""}},
    {"index": 0, "function": {"name": "", "arguments": '{"city"'}},
    {"index": 0, "function": {"name": "", "arguments": ':"Paris"}'}},
]


def _completion_events(parts: List[Dict[str, Any]]) -> List[CompletionEvent]:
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
    return [CompletionEvent(data=CompletionChunk.model_validate(event)) for event in events]


def _parse_streamed(parts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    model = MistralChat()
    fragments: List[Dict[str, Any]] = []
    for event in _completion_events(parts):
        for tool_call in model._parse_provider_response_delta(event).tool_calls or []:
            fragments.append(tool_call)

    # Every delta keeps the stream index, including continuations with id "null".
    assert [fragment["index"] for fragment in fragments] == [part["index"] for part in parts]
    return model.parse_tool_calls(fragments)


def test_streamed_argument_fragments_merge_into_one_call():
    parsed = _parse_streamed(FRAGMENTS)

    assert parsed == [
        {
            "id": "call12345",
            "type": "function",
            "function": {"name": "weather", "arguments": '{"city":"Paris"}'},
        }
    ]


def test_complete_single_delta_call_is_unchanged():
    parsed = _parse_streamed(
        [{"index": 0, "id": "call12345", "function": {"name": "weather", "arguments": '{"city":"Paris"}'}}]
    )

    assert parsed == [
        {
            "id": "call12345",
            "type": "function",
            "function": {"name": "weather", "arguments": '{"city":"Paris"}'},
        }
    ]


def test_calls_with_different_indices_stay_separate():
    parsed = _parse_streamed(
        [
            {"index": 0, "id": "call_0", "function": {"name": "get_weather", "arguments": '{"city":'}},
            {"index": 1, "id": "call_1", "function": {"name": "search_web", "arguments": '{"q":'}},
            {"index": 0, "function": {"name": "", "arguments": '"Paris"}'}},
            {"index": 1, "function": {"name": "", "arguments": '"agno"}'}},
        ]
    )

    assert parsed == [
        {
            "id": "call_0",
            "type": "function",
            "function": {"name": "get_weather", "arguments": '{"city":"Paris"}'},
        },
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "search_web", "arguments": '{"q":"agno"}'},
        },
    ]


def test_fragment_without_index_is_not_merged():
    parsed = MistralChat().parse_tool_calls(
        [
            {"id": "call_0", "function": {"name": "get_weather", "arguments": '{"city":"Paris"}'}},
            {"id": "call_1", "function": {"name": "get_weather", "arguments": '{"city":"Tokyo"}'}},
        ]
    )

    assert [tool_call["id"] for tool_call in parsed] == ["call_0", "call_1"]


def test_parallel_calls_without_index_stay_separate():
    """Parallel calls sent without a stream index must not be merged into one.

    ``mistralai.client.models.ToolCall`` defaults a missing ``index`` to 0, so the full
    stream path emits index 0 for every unindexed call. A different id under the same
    index starts a new call instead of overwriting the previous one, and following
    fragments with the id ``"null"`` attach to that new call.
    """
    parts = [
        {"id": "call_0", "function": {"name": "get_weather", "arguments": '{"city":"Paris"}'}},
        {"id": "call_1", "function": {"name": "get_weather", "arguments": '{"city":'}},
        {"function": {"name": "", "arguments": '"Tokyo"}'}},
    ]

    model = MistralChat()
    fragments = [
        tool_call
        for event in _completion_events(parts)
        for tool_call in model._parse_provider_response_delta(event).tool_calls or []
    ]
    # The SDK fills in the missing index and id, which hides the continuation behind the
    # same key as call_1: only the arrival order tells them apart.
    assert [fragment["index"] for fragment in fragments] == [0, 0, 0]
    assert [fragment["id"] for fragment in fragments] == ["call_0", "call_1", "null"]

    parsed = model.parse_tool_calls(fragments)

    assert [tool_call["id"] for tool_call in parsed] == ["call_0", "call_1"]
    assert [tool_call["function"]["name"] for tool_call in parsed] == ["get_weather", "get_weather"]
    assert [json.loads(tool_call["function"]["arguments"]) for tool_call in parsed] == [
        {"city": "Paris"},
        {"city": "Tokyo"},
    ]


def _stream_body(events: List[Dict[str, Any]]) -> str:
    return "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n"


def _fragment_events() -> List[Dict[str, Any]]:
    return [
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
        for part in FRAGMENTS
    ] + [
        {
            "id": "local",
            "created": 1,
            "model": "mistral-small-2603",
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "delta": {"content": None}}],
        }
    ]


def _final_body() -> str:
    return _stream_body(
        [
            {
                "id": "local",
                "created": 1,
                "model": "mistral-small-2603",
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "finish_reason": "stop", "delta": {"role": "assistant", "content": "done"}}],
            }
        ]
    )


def _handler(bodies: List[str]) -> Tuple[Any, List[Dict[str, Any]]]:
    requests: List[Dict[str, Any]] = []

    def handler(request: Any) -> Any:
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=bodies[min(len(requests) - 1, len(bodies) - 1)],
        )

    return handler, requests


def _weather_tool(recorded: List[str]) -> Any:
    def weather(city: str) -> str:
        """Get the weather for a city."""
        recorded.append(city)
        return f"sunny in {city}"

    return weather


def _assert_single_tool_result(request: Dict[str, Any]) -> None:
    tool_messages = [message for message in request["messages"] if message.get("role") == "tool"]
    assert len(tool_messages) == 1


def test_fragmented_call_executes_once_sync():
    recorded: List[str] = []
    handler, requests = _handler([_stream_body(_fragment_events()), _final_body()])

    with httpx.Client(transport=httpx.MockTransport(handler), trust_env=False) as transport:
        sdk = Mistral(api_key="offline", client=transport, server_url="https://mistral.invalid")
        agent = Agent(model=MistralChat(mistral_client=sdk), tools=[_weather_tool(recorded)], telemetry=False)
        list(agent.run("Weather?", stream=True))

    assert recorded == ["Paris"]
    assert len(requests) == 2
    _assert_single_tool_result(requests[1])


@pytest.mark.asyncio
async def test_fragmented_call_executes_once_async():
    recorded: List[str] = []
    handler, requests = _handler([_stream_body(_fragment_events()), _final_body()])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False) as transport:
        sdk = Mistral(api_key="offline", async_client=transport, server_url="https://mistral.invalid")
        agent = Agent(model=MistralChat(mistral_client=sdk), tools=[_weather_tool(recorded)], telemetry=False)
        async for _ in agent.arun("Weather?", stream=True):
            pass

    assert recorded == ["Paris"]
    assert len(requests) == 2
    _assert_single_tool_result(requests[1])
