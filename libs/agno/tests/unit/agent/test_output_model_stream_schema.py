"""With output_model and output_schema, a streamed run must return the parsed schema object,
as the non-streamed run does. Before the fix the streamed output-model answer was only
concatenated, so run_response.content stayed the raw JSON string (Agent: content_type "str";
Team: content_type set to the schema name while content was still a str)."""

from typing import List

import pytest
from pydantic import BaseModel

from agno.agent import Agent
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.team import Team


class City(BaseModel):
    city: str


class ChunkedModel(Model):
    """Offline model that answers with fixed text, streamed in several chunks."""

    def __init__(self, chunks: List[str], model_id: str = "mock"):
        super().__init__(id=model_id, name=model_id, provider="test")
        self.chunks = chunks

    def get_instructions_for_model(self, *args, **kwargs):
        return None

    def get_system_message_for_model(self, *args, **kwargs):
        return None

    async def aget_instructions_for_model(self, *args, **kwargs):
        return None

    async def aget_system_message_for_model(self, *args, **kwargs):
        return None

    def parse_args(self, *args, **kwargs):
        return {}

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response

    def invoke(self, *args, **kwargs):
        return ModelResponse(role="assistant", content="".join(self.chunks), response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke()

    def invoke_stream(self, *args, **kwargs):
        for chunk in self.chunks:
            yield ModelResponse(role="assistant", content=chunk)

    async def ainvoke_stream(self, *args, **kwargs):
        for chunk in self.chunks:
            yield ModelResponse(role="assistant", content=chunk)


def _make(kind: str, output_schema=City):
    kwargs = dict(
        model=ChunkedModel(["The city ", "is Paris"]),
        output_model=ChunkedModel(['{"city": ', '"Paris"}'], model_id="output"),
        output_schema=output_schema,
        telemetry=False,
    )
    if kind == "agent":
        return Agent(**kwargs)
    return Team(members=[Agent(name="member", model=ChunkedModel(["x"]))], **kwargs)


KINDS = ["agent", "team"]


@pytest.mark.parametrize("kind", KINDS)
def test_non_stream_parses_output_model_answer(kind):
    out = _make(kind).run("q")
    assert out.content == City(city="Paris")


@pytest.mark.parametrize("kind", KINDS)
def test_stream_parses_output_model_answer(kind):
    last = None
    for event in _make(kind).run("q", stream=True, yield_run_output=True):
        last = event
    assert last is not None
    assert last.content == City(city="Paris")
    assert last.content_type == "City"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", KINDS)
async def test_async_stream_parses_output_model_answer(kind):
    last = None
    async for event in _make(kind).arun("q", stream=True, yield_run_output=True):
        last = event
    assert last is not None
    assert last.content == City(city="Paris")
    assert last.content_type == "City"


@pytest.mark.parametrize("kind", KINDS)
def test_stream_parses_output_model_answer_with_dict_schema(kind):
    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "City",
            "schema": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
        },
    }
    last = None
    for event in _make(kind, output_schema=schema).run("q", stream=True, yield_run_output=True):
        last = event
    assert last is not None
    assert last.content == {"city": "Paris"}
    assert last.content_type == "dict"
