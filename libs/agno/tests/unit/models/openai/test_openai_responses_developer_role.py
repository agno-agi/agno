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
            model = OpenAIResponses(id="gpt-5.6-luna", store=False, client=client, async_client=async_client)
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


def test_messages_are_sent_with_a_role_map_that_does_not_name_their_role():
    model = OpenAIResponses(id="gpt-5.6-luna", store=False, role_map={"system": "system"})

    formatted = model._format_messages(
        [
            Message(role="developer", content="Reply in one word."),
            Message(role="system", content="Be brief."),
            Message(role="user", content="Hello"),
            Message(role="assistant", content="Hi"),
        ]
    )

    assert formatted == [
        {"role": "developer", "content": "Reply in one word."},
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi"},
    ]


def test_role_map_that_names_only_some_roles_formats_every_message():
    model = OpenAIResponses(id="gpt-5.6-luna", store=False, role_map={"system": "developer"})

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


def test_role_map_that_names_only_some_roles_formats_commentary_sent_with_tool_calls():
    model = OpenAIResponses(id="gpt-5.6-luna", store=False, role_map={"system": "developer"})
    tool_call = {"id": "fc_1", "call_id": "call_1", "function": {"name": "lookup", "arguments": "{}"}}

    formatted = model._format_messages(
        [
            Message(role="user", content="Hello"),
            Message(
                role="assistant",
                content="Looking it up.",
                tool_calls=[tool_call],
                provider_data={"phase": "commentary"},
            ),
            Message(role="tool", tool_call_id="call_1", content="42"),
        ]
    )

    assert formatted[1] == {"role": "assistant", "content": "Looking it up.", "phase": "commentary"}


def test_developer_message_without_content_is_left_out():
    model = OpenAIResponses(id="gpt-5.6-luna", store=False)

    formatted = model._format_messages([Message(role="developer"), Message(role="user", content="Hello")])

    assert formatted == [{"role": "user", "content": "Hello"}]
