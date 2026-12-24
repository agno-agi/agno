"""Exercise team schema selection through actual runs with local model responses."""

import json
from typing import Any

import pytest
from pydantic import BaseModel

from agno.agent import Agent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.team import RunCompletedEvent
from agno.team import Team, TeamMode


class Author(BaseModel):
    name: str


class Book(BaseModel):
    title: str


class LocalModel(Model):
    def __init__(self, *responses: ModelResponse):
        super().__init__(id="fixture", name="fixture", provider="fixture", supports_native_structured_outputs=True)
        self.responses = list(responses)
        self.formats: list[Any] = []

    def invoke(self, *args, **kwargs):
        self.formats.append(kwargs.get("response_format"))
        return self.responses.pop(0)

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response: Any, **kwargs):
        return response

    def _parse_provider_response_delta(self, response: Any):
        return response


def text(content: str):
    return ModelResponse(role="assistant", content=content)


def delegate(member_id: str):
    return ModelResponse(
        role="assistant",
        tool_calls=[
            {
                "type": "function",
                "id": "call",
                "function": {
                    "name": "delegate_task_to_member",
                    "arguments": json.dumps({"member_id": member_id, "task": "Read the catalog."}),
                },
            }
        ],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize(("stream", "stream_events"), [(False, False), (True, False), (True, True)])
async def test_output_schema_override_is_local_to_one_run(asynchronous, stream, stream_events):
    model = LocalModel(text('{"title":"Night Bus"}'), text('{"name":"Ada"}'))
    team = Team(members=[], model=model, output_schema=Author)
    run = team.arun if asynchronous else team.run
    result = run("Find the book", output_schema=Book, stream=stream, stream_events=stream_events)
    if stream:
        events = [event async for event in result] if asynchronous else list(result)
        if stream_events:
            [result] = [event for event in events if isinstance(event, RunCompletedEvent)]
        else:
            result = events[-1]
    elif asynchronous:
        result = await result

    assert result.content == Book(title="Night Bus")
    assert team.output_schema is Author
    next_run = await team.arun("Find the author") if asynchronous else team.run("Find the author")
    assert next_run.content == Author(name="Ada")
    assert len(model.formats) == 2
    assert model.formats[0] is Book
    assert model.formats[1] is Author


@pytest.mark.parametrize("parser", [False, True])
def test_override_with_parser_or_json_mode(parser):
    book = text('{"title":"Night Bus"}')
    model = LocalModel(text("Night Bus") if parser else book)
    parser_model = LocalModel(book) if parser else None
    team = Team(members=[], model=model, parser_model=parser_model, use_json_mode=not parser, output_schema=Author)
    result = team.run("Find the book", output_schema=Book)
    assert result.content == Book(title="Night Bus")
    assert team.output_schema is Author
    if parser_model:
        assert parser_model.formats == [Book]
    else:
        assert model.formats == [{"type": "json_object"}]


@pytest.mark.parametrize("use_json_mode", [False, True])
def test_json_schema_output_is_a_dictionary(use_json_mode):
    schema = {"type": "json_schema", "json_schema": {"name": "Book", "schema": Book.model_json_schema()}}
    team = Team(
        members=[Agent(name="Books", model=LocalModel(text('{"title":"Night Bus"}')))],
        model=LocalModel(delegate("books")),
        mode=TeamMode.route,
        output_schema=schema,
        use_json_mode=use_json_mode,
    )
    result = team.run("Find the book")
    assert result.content_type == "dict"
    assert result.content == {"title": "Night Bus"}


def test_route_preserves_the_selected_member_schema_across_runs():
    team = Team(
        members=[
            Agent(name="Books", model=LocalModel(text('{"title":"Night Bus"}')), output_schema=Book),
            Agent(name="Authors", model=LocalModel(text('{"name":"Ada"}')), output_schema=Author),
        ],
        model=LocalModel(delegate("books"), delegate("authors")),
        mode=TeamMode.route,
    )
    assert team.run("Find the title").content == Book(title="Night Bus")
    assert team.run("Find the author").content == Author(name="Ada")


def test_routed_response_uses_team_output_schema():
    class CatalogEntry(BaseModel):
        title: str

    team = Team(
        members=[Agent(name="Books", model=LocalModel(text('{"title":"Night Bus"}')), output_schema=Book)],
        model=LocalModel(delegate("books")),
        mode=TeamMode.route,
        output_schema=CatalogEntry,
    )
    assert team.run("Find the title").content == CatalogEntry(title="Night Bus")
