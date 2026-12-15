"""
Regression tests for the non-streaming Step paths calling a streaming executor.

When an Agent or Team is built with ``stream=True`` and used as a Step in a
workflow that runs without streaming (``workflow.run()`` / ``await
workflow.arun()``), the step used to fail: ``Step.execute`` and
``Step.aexecute`` called ``executor.run()`` / ``executor.arun()`` without a
``stream`` argument, so the executor fell back to its own ``stream=True`` and
returned a generator instead of a ``RunOutput``. The step then retried
``max_retries + 1`` times and was skipped with ``success=False``, while the
workflow still reported ``COMPLETED``.

The fix passes ``stream=False`` from the non-streaming Step paths, so a
streaming executor still produces a ``RunOutput`` for a non-streaming step.
"""

import asyncio
import json

import httpx
import pytest

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.run.base import RunStatus
from agno.workflow import Step, Workflow

TEXT = "Hello from the model"


def _make_handler(requests: list):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        if body.get("stream"):
            chunk = {
                "id": "c1",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": "m",
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": TEXT}, "finish_reason": "stop"}],
            }
            sse = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse.encode())
        return httpx.Response(
            200,
            json={
                "id": "c1",
                "object": "chat.completion",
                "created": 0,
                "model": "m",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": TEXT}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    return handler


def _build_workflow(http_client) -> Workflow:
    model = OpenAIChat(id="m", api_key="k", base_url="http://model.test/v1", http_client=http_client)
    agent = Agent(name="writer", model=model, stream=True)
    return Workflow(name="wf", steps=[Step(name="write", agent=agent)])


def test_sync_step_does_not_stream_with_a_streaming_agent():
    requests: list = []
    workflow = _build_workflow(httpx.Client(transport=httpx.MockTransport(_make_handler(requests))))

    result = workflow.run(input="Say hi")

    assert result.status == RunStatus.completed
    step = result.step_results[0]
    assert step.success is True, step.content
    assert step.content == TEXT
    assert requests, "the agent never reached the model"
    assert not any(body.get("stream") for body in requests), "a non-streaming step asked for a stream"


def test_async_step_does_not_stream_with_a_streaming_agent():
    requests: list = []
    workflow = _build_workflow(httpx.AsyncClient(transport=httpx.MockTransport(_make_handler(requests))))

    result = asyncio.run(workflow.arun(input="Say hi"))

    assert result.status == RunStatus.completed
    step = result.step_results[0]
    assert step.success is True, step.content
    assert step.content == TEXT
    assert requests, "the agent never reached the model"
    assert not any(body.get("stream") for body in requests), "a non-streaming step asked for a stream"


@pytest.mark.asyncio
async def test_async_step_does_not_stream_inside_a_running_loop():
    """Same as above, awaited from inside an event loop rather than via asyncio.run."""
    requests: list = []
    workflow = _build_workflow(httpx.AsyncClient(transport=httpx.MockTransport(_make_handler(requests))))

    result = await workflow.arun(input="Say hi")

    assert result.step_results[0].success is True
    assert result.step_results[0].content == TEXT
