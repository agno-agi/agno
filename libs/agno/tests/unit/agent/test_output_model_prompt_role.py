"""The output model prompt replaces the instructions, whichever role carries them."""

import json

import httpx
import pytest
from openai import AsyncOpenAI, OpenAI

from agno.agent import Agent
from agno.models.openai.responses import OpenAIResponses
from agno.team import Team


def _transport(requests):
    def handle(request):
        requests.append(json.loads(request.content))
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
                    "content": [{"type": "output_text", "text": "Hola", "annotations": []}],
                }
            ],
        }
        return httpx.Response(200, json=response)

    return httpx.MockTransport(handle)


def _model(requests):
    transport = _transport(requests)
    return OpenAIResponses(
        id="gpt-5.6-luna",
        client=OpenAI(api_key="test", http_client=httpx.Client(transport=transport)),
        async_client=AsyncOpenAI(api_key="test", http_client=httpx.AsyncClient(transport=transport)),
    )


def _runner(kind, output_requests, system_message_role):
    options = dict(
        model=_model([]),
        output_model=_model(output_requests),
        output_model_prompt="Rewrite in French",
        instructions="Reply only in Spanish",
        system_message_role=system_message_role,
        telemetry=False,
    )
    return Agent(**options) if kind == "agent" else Team(members=[], **options)


@pytest.mark.parametrize("kind", ["agent", "team"])
@pytest.mark.parametrize("system_message_role", ["system", "developer"])
@pytest.mark.parametrize("mode", ["sync", "async"])
async def test_output_model_gets_the_prompt_in_place_of_the_instructions(kind, system_message_role, mode):
    output_requests = []
    runner = _runner(kind, output_requests, system_message_role)

    if mode == "sync":
        runner.run("Hello")
    else:
        await runner.arun("Hello")

    # The model chains responses, so the leading message is sent as the request's instructions
    assert output_requests[0]["instructions"] == "Rewrite in French"
    assert output_requests[0]["input"] == [{"role": "user", "content": "Hello"}]
