"""A message with the developer role is sent to the Chat Completions API."""

import json

import httpx
import pytest
from openai import AsyncOpenAI, OpenAI

from agno.agent import Agent
from agno.models.message import Message
from agno.models.openai.chat import OpenAIChat
from agno.models.openai.like import OpenAILike


@pytest.fixture
def chat_client():
    requests = []
    completion = {
        "id": "chatcmpl_1",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-5.6-luna",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hi"}}],
    }
    chunk = {
        "id": "chatcmpl_1",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": "gpt-5.6-luna",
        "choices": [{"index": 0, "finish_reason": "stop", "delta": {"role": "assistant", "content": "Hi"}}],
    }

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if payload.get("stream"):
            body = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=completion)

    return requests, httpx.MockTransport(handle)


@pytest.mark.parametrize("mode", ["sync", "async", "sync_stream", "async_stream"])
@pytest.mark.parametrize(
    "model_class, developer_role, system_role",
    [(OpenAIChat, "developer", "developer"), (OpenAILike, "system", "system")],
)
async def test_developer_message_reaches_the_request(chat_client, mode, model_class, developer_role, system_role):
    requests, transport = chat_client
    messages = [
        Message(role="developer", content="Reply in one word."),
        Message(role="system", content="Use British spelling."),
        Message(role="user", content="Hello"),
    ]

    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        async with AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)) as async_client:
            model = model_class(id="gpt-5.6-luna", client=client, async_client=async_client)
            assistant = Message(role="assistant")
            if mode == "sync":
                model.invoke(messages, assistant)
            elif mode == "async":
                await model.ainvoke(messages, assistant)
            elif mode == "sync_stream":
                list(model.invoke_stream(messages, assistant))
            else:
                [chunk async for chunk in model.ainvoke_stream(messages, assistant)]

    assert requests[0]["messages"] == [
        {"role": developer_role, "content": "Reply in one word."},
        {"role": system_role, "content": "Use British spelling."},
        {"role": "user", "content": "Hello"},
    ]


@pytest.mark.parametrize("model_class", [OpenAIChat, OpenAILike])
def test_developer_message_is_sent_with_a_role_map_that_does_not_name_it(model_class):
    role_map = {"system": "system", "user": "user", "assistant": "assistant", "tool": "tool"}
    model = model_class(id="gpt-5.6-luna", role_map=role_map)

    formatted = [
        model._format_message(message)
        for message in [Message(role="developer", content="Reply in one word."), Message(role="system", content="Hi")]
    ]

    assert formatted == [
        {"role": "developer", "content": "Reply in one word."},
        {"role": "system", "content": "Hi"},
    ]


def test_agent_with_developer_system_message_role_sends_its_instructions(chat_client):
    requests, transport = chat_client

    with OpenAI(api_key="test", http_client=httpx.Client(transport=transport)) as client:
        agent = Agent(
            model=OpenAIChat(id="gpt-5.6-luna", client=client),
            instructions="Reply in one word.",
            system_message_role="developer",
            telemetry=False,
        )
        response = agent.run("Hello")

    assert response.content == "Hi"
    assert requests[0]["messages"][0] == {"role": "developer", "content": "Reply in one word."}
