"""A message with the developer role is sent to the Responses API."""

import json

import httpx
import pytest
from openai import AsyncOpenAI, OpenAI

from agno.models.message import Message
from agno.models.openai.responses import OpenAIResponses


@pytest.fixture
def response_client():
    requests = []
    response = {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": "gpt-5.6-luna",
        "status": "completed",
        "error": None,
        "usage": None,
        "output": [
            {
                "type": "message",
                "id": "msg_1",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": "Hi", "annotations": []}],
            }
        ],
    }

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if payload.get("stream"):
            events = [
                {"type": "response.created", "response": response},
                {"type": "response.completed", "response": response},
            ]
            body = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=response)

    return requests, httpx.MockTransport(handle)


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
async def test_developer_message_reaches_the_request(response_client, mode):
    requests, transport = response_client
    messages = [
        Message(role="developer", content="Reply in one word."),
        Message(role="system", content="Use British spelling."),
        Message(role="user", content="Hello"),
    ]

    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = OpenAIResponses(id="gpt-5.6-luna", client=client, async_client=async_client)
            assistant = Message(role="assistant")
            if mode == "sync":
                model.invoke(messages, assistant)
            elif mode == "async":
                await model.ainvoke(messages, assistant)
            elif mode == "sync_stream":
                list(model.invoke_stream(messages, assistant))
            else:
                [chunk async for chunk in model.ainvoke_stream(messages, assistant)]

    assert requests[0]["input"] == [
        {"role": "developer", "content": "Reply in one word."},
        {"role": "developer", "content": "Use British spelling."},
        {"role": "user", "content": "Hello"},
    ]


def test_developer_message_is_sent_with_a_role_map_that_does_not_name_it():
    role_map = {"system": "system", "user": "user", "assistant": "assistant", "tool": "tool"}
    model = OpenAIResponses(id="gpt-5.6-luna", role_map=role_map)

    formatted = model._format_messages(
        [Message(role="developer", content="Reply in one word."), Message(role="system", content="Be brief.")]
    )

    assert formatted == [
        {"role": "developer", "content": "Reply in one word."},
        {"role": "system", "content": "Be brief."},
    ]


def test_role_map_that_names_only_some_roles_formats_every_message():
    model = OpenAIResponses(id="gpt-5.6-luna", role_map={"system": "developer"})

    formatted = model._format_messages(
        [
            Message(role="system", content="Be brief."),
            Message(role="user", content="Hello"),
            Message(role="assistant", content="Hi"),
            Message(role="user", content="Again"),
        ]
    )

    assert formatted == [
        {"role": "developer", "content": "Be brief."},
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi"},
        {"role": "user", "content": "Again"},
    ]
