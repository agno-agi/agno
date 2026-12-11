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


# --- Approval / resume: continue_run must parse the output model's answer the same way ---

from agno.db.in_memory import InMemoryDb  # noqa: E402
from agno.tools import tool  # noqa: E402


TOOL_CALLS: List[str] = []


@tool(requires_confirmation=True)
def lookup_city(name: str) -> str:
    """Look up a city."""
    TOOL_CALLS.append(name)
    return name


class ScriptedModel(ChunkedModel):
    """Offline model: first call asks for the confirmation-required tool, later calls answer with a draft."""

    def __init__(self):
        super().__init__(["The city ", "is Paris"])
        self.calls = 0

    def _first(self):
        self.calls += 1
        if self.calls == 1:
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "lookup_city", "arguments": '{"name": "Paris"}'},
                    }
                ],
                response_usage=MessageMetrics(),
            )
        return None

    def invoke(self, *args, **kwargs):
        return self._first() or super().invoke()

    def invoke_stream(self, *args, **kwargs):
        first = self._first()
        if first is not None:
            yield first
            return
        yield from super().invoke_stream()

    async def ainvoke_stream(self, *args, **kwargs):
        first = self._first()
        if first is not None:
            yield first
            return
        for chunk in self.chunks:
            yield ModelResponse(role="assistant", content=chunk)


def _make_paused(kind: str):
    TOOL_CALLS.clear()
    kwargs = dict(
        model=ScriptedModel(),
        output_model=ChunkedModel(['{"city": ', '"Paris"}'], model_id="output"),
        output_schema=City,
        tools=[lookup_city],
        db=InMemoryDb(),
        telemetry=False,
    )
    if kind == "agent":
        return Agent(**kwargs)
    return Team(members=[Agent(name="member", model=ChunkedModel(["x"]))], **kwargs)


@pytest.mark.parametrize("kind", KINDS)
def test_continue_run_stream_parses_output_model_answer(kind):
    owner = _make_paused(kind)
    paused = owner.run("q", session_id="s")
    assert paused.is_paused
    for requirement in paused.active_requirements:
        requirement.confirm()

    last = None
    for event in owner.continue_run(
        run_id=paused.run_id,
        session_id="s",
        requirements=paused.requirements,
        stream=True,
        stream_events=True,
        yield_run_output=True,
    ):
        last = event
    assert TOOL_CALLS == ["Paris"]
    assert last is not None
    assert last.content == City(city="Paris")
    assert last.content_type == "City"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", KINDS)
async def test_async_continue_run_stream_parses_output_model_answer(kind):
    owner = _make_paused(kind)
    paused = await owner.arun("q", session_id="s")
    assert paused.is_paused
    for requirement in paused.active_requirements:
        requirement.confirm()

    last = None
    async for event in owner.acontinue_run(
        run_id=paused.run_id,
        session_id="s",
        requirements=paused.requirements,
        stream=True,
        stream_events=True,
        yield_run_output=True,
    ):
        last = event
    assert TOOL_CALLS == ["Paris"]
    assert last is not None
    assert last.content == City(city="Paris")
    assert last.content_type == "City"


@pytest.mark.parametrize("kind", KINDS)
def test_continue_run_parses_output_model_answer(kind):
    owner = _make_paused(kind)
    paused = owner.run("q", session_id="s")
    for requirement in paused.active_requirements:
        requirement.confirm()

    out = owner.continue_run(run_id=paused.run_id, session_id="s", requirements=paused.requirements)
    assert TOOL_CALLS == ["Paris"]
    assert out.content == City(city="Paris")
