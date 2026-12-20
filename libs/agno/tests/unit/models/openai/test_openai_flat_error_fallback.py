import json
from typing import Any

import httpx
import pytest

from agno.agent import Agent
from agno.exceptions import ContextWindowExceededError, ModelProviderError
from agno.models.fallback import FallbackConfig
from agno.models.message import Message
from agno.models.openai import OpenAIChat, OpenAIResponses

OVERFLOW_MSG = "This model's maximum context length is 8192 tokens. However, you requested 9000 tokens."


def _flat_error_transport(calls: list[str], *, code: Any = 400) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model = body.get("model")
        calls.append(model)
        if model == "small":
            return httpx.Response(
                400,
                json={
                    "object": "error",
                    "message": OVERFLOW_MSG,
                    "type": "BadRequestError",
                    "param": None,
                    "code": code,
                },
            )

        if "/responses" in str(request.url):
            if body.get("stream"):
                events = [
                    {
                        "type": "response.created",
                        "sequence_number": 0,
                        "response": {
                            "id": "resp-test",
                            "object": "response",
                            "created_at": 1,
                            "model": "big",
                            "status": "in_progress",
                            "output": [],
                        },
                    },
                    {
                        "type": "response.output_item.added",
                        "sequence_number": 1,
                        "output_index": 0,
                        "item": {
                            "id": "msg-1",
                            "type": "message",
                            "status": "in_progress",
                            "role": "assistant",
                            "content": [],
                        },
                    },
                    {
                        "type": "response.output_text.delta",
                        "sequence_number": 2,
                        "item_id": "msg-1",
                        "output_index": 0,
                        "content_index": 0,
                        "delta": "recovered",
                    },
                    {
                        "type": "response.completed",
                        "sequence_number": 3,
                        "response": {
                            "id": "resp-test",
                            "object": "response",
                            "created_at": 1,
                            "model": "big",
                            "status": "completed",
                            "output": [
                                {
                                    "id": "msg-1",
                                    "type": "message",
                                    "status": "completed",
                                    "role": "assistant",
                                    "content": [{"type": "output_text", "text": "recovered", "annotations": []}],
                                }
                            ],
                        },
                    },
                ]
                stream_bytes = "".join(f"event: {ev['type']}\ndata: {json.dumps(ev)}\n\n" for ev in events).encode()
                return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=stream_bytes)

            return httpx.Response(
                200,
                json={
                    "id": "resp-test",
                    "object": "response",
                    "created_at": 1,
                    "model": "big",
                    "status": "completed",
                    "output": [
                        {
                            "id": "msg-1",
                            "type": "message",
                            "status": "completed",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "recovered", "annotations": []}],
                        }
                    ],
                },
            )

        if body.get("stream"):
            chunks = [
                {
                    "id": "chatcmpl-test",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "big",
                    "choices": [
                        {"index": 0, "delta": {"role": "assistant", "content": "recovered"}, "finish_reason": None}
                    ],
                },
                {
                    "id": "chatcmpl-test",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "big",
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                },
            ]
            stream_bytes = ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=stream_bytes)

        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1,
                "model": "big",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "recovered"}, "finish_reason": "stop"}
                ],
            },
        )

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("model_cls", [OpenAIChat, OpenAIResponses])
def test_flat_error_message_preserved_and_triggers_context_overflow_fallback(model_cls):
    calls: list[str] = []
    transport = _flat_error_transport(calls)
    http_client = httpx.Client(transport=transport)

    primary = model_cls(id="small", api_key="test-key", http_client=http_client)
    fallback = model_cls(id="big", api_key="test-key", http_client=http_client)

    with pytest.raises(ModelProviderError) as exc_info:
        primary.invoke(messages=[Message(role="user", content="hi")], assistant_message=Message(role="assistant"))
    assert OVERFLOW_MSG in str(exc_info.value)

    calls.clear()
    agent = Agent(
        model=primary,
        fallback_config=FallbackConfig(on_context_overflow=[fallback]),
        telemetry=False,
    )
    agent.fallback_config.on_context_overflow[0].http_client = http_client
    out = agent.run("hi")
    assert out.content == "recovered"
    assert calls == ["small", "big"]

    calls.clear()
    chunks = list(agent.run("hi", stream=True))
    assert "".join(c.content or "" for c in chunks if hasattr(c, "content")) == "recovered"
    assert calls == ["small", "big"]


@pytest.mark.asyncio
@pytest.mark.parametrize("model_cls", [OpenAIChat, OpenAIResponses])
async def test_async_flat_error_message_preserved_and_triggers_context_overflow_fallback(model_cls):
    calls: list[str] = []
    transport = _flat_error_transport(calls)
    async_client = httpx.AsyncClient(transport=transport)

    primary = model_cls(id="small", api_key="test-key", http_client=async_client)
    fallback = model_cls(id="big", api_key="test-key", http_client=async_client)

    agent = Agent(
        model=primary,
        fallback_config=FallbackConfig(on_context_overflow=[fallback]),
        telemetry=False,
    )
    agent.fallback_config.on_context_overflow[0].http_client = async_client
    out = await agent.arun("hi")
    assert out.content == "recovered"
    assert calls == ["small", "big"]

    calls.clear()
    collected = []
    async for chunk in agent.arun("hi", stream=True):
        if hasattr(chunk, "content") and chunk.content:
            collected.append(chunk.content)
    assert "".join(collected) == "recovered"
    assert calls == ["small", "big"]


@pytest.mark.parametrize("model_cls", [OpenAIChat, OpenAIResponses])
def test_flat_error_context_length_exceeded_code_raises_context_window_exceeded(model_cls):
    calls: list[str] = []
    transport = _flat_error_transport(calls, code="context_length_exceeded")
    http_client = httpx.Client(transport=transport)
    primary = model_cls(id="small", api_key="test-key", http_client=http_client)

    with pytest.raises(ContextWindowExceededError) as exc_info:
        primary.invoke(messages=[Message(role="user", content="hi")], assistant_message=Message(role="assistant"))
    assert OVERFLOW_MSG in str(exc_info.value)
