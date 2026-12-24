import pytest
from pydantic import BaseModel

from agno.agent import Agent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run import RunStatus


class Answer(BaseModel):
    total: float
    currency: str


class BadJsonModel(Model):
    def __init__(self):
        super().__init__(id="bad-json", name="bad-json", provider="test")

    def __deepcopy__(self, memo):
        return BadJsonModel()

    def invoke(self, *args, **kwargs):
        return ModelResponse(content="Sorry, couldn't format that as JSON.")

    async def ainvoke(self, *args, **kwargs):
        return ModelResponse(content="Sorry, couldn't format that as JSON.")

    def invoke_stream(self, *args, **kwargs):
        yield ModelResponse(content="Sorry, couldn't format that as JSON.")

    async def ainvoke_stream(self, *args, **kwargs):
        yield ModelResponse(content="Sorry, couldn't format that as JSON.")

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


def test_output_schema_parse_failure_errors_run():
    agent = Agent(model=BadJsonModel(), output_schema=Answer, telemetry=False)
    res = agent.run("What is the total?")
    assert res.status == RunStatus.error
    assert res.content_type == "str"


@pytest.mark.asyncio
async def test_output_schema_parse_failure_errors_async_run():
    agent = Agent(model=BadJsonModel(), output_schema=Answer, telemetry=False)
    res = await agent.arun("What is the total?")
    assert res.status == RunStatus.error
    assert res.content_type == "str"


def test_output_schema_parse_failure_streaming_no_schema_content_type():
    agent = Agent(model=BadJsonModel(), output_schema=Answer, telemetry=False)
    events = list(agent.run("What is the total?", stream=True))
    assert not any(getattr(e, "content_type", None) == "Answer" for e in events)
