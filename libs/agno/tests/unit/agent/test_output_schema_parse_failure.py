"""Regression tests for run status when output_schema parsing fails.

A run with an ``output_schema`` must not report ``COMPLETED`` when the model's
response could not be parsed into that schema, and the streaming chunk's
``content_type`` must not claim the schema when the content is still a raw string.
"""

from typing import Any

from pydantic import BaseModel

from agno.agent import Agent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus


class Answer(BaseModel):
    total: float
    currency: str


class _StaticModel(Model):
    """Test model that always returns the same raw content."""

    _content: str

    def __init__(self, content: str):
        super().__init__(id="static", name="static", provider="test")
        self._content = content

    def __deepcopy__(self, memo):
        return _StaticModel(self._content)

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return ModelResponse(content=self._content)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return ModelResponse(content=self._content)

    def invoke_stream(self, *args: Any, **kwargs: Any):
        yield ModelResponse(content=self._content)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any):
        yield ModelResponse(content=self._content)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def test_unparseable_output_schema_marks_run_as_error():
    """A reply that cannot be parsed into output_schema must not be reported as COMPLETED."""
    agent = Agent(
        model=_StaticModel("Sorry, couldn't format that as JSON."),
        output_schema=Answer,
        telemetry=False,
    )

    run = agent.run("What is the total?")

    assert run.status == RunStatus.error, (
        f"expected {RunStatus.error} for a run whose content does not match output_schema, got {run.status}"
    )
    assert not isinstance(run.content, Answer)


def test_unparseable_output_schema_does_not_claim_schema_content_type():
    """content_type must stay 'str' while content is still the raw string."""
    agent = Agent(
        model=_StaticModel("Sorry, couldn't format that as JSON."),
        output_schema=Answer,
        telemetry=False,
    )

    run = agent.run("What is the total?")

    assert run.content_type == "str", (
        f"content_type must not claim {Answer.__name__} when content is an unparsed string, got {run.content_type}"
    )


def test_parseable_output_schema_still_completes():
    """The happy path is unaffected: valid JSON parses and the run completes."""
    agent = Agent(
        model=_StaticModel('{"total": 42.0, "currency": "USD"}'),
        output_schema=Answer,
        telemetry=False,
    )

    run = agent.run("What is the total?")

    assert run.status == RunStatus.completed
    assert isinstance(run.content, Answer)
    assert run.content.total == 42.0
    assert run.content_type == Answer.__name__


def test_parse_response_disabled_keeps_run_completed():
    """With parse_response=False a raw string is the expected output, so the run completes."""
    agent = Agent(
        model=_StaticModel("plain text answer"),
        output_schema=Answer,
        parse_response=False,
        telemetry=False,
    )

    run = agent.run("What is the total?")

    assert run.status == RunStatus.completed
    assert run.content == "plain text answer"


def test_dict_output_schema_unparseable_marks_run_as_error():
    """A dict output_schema that cannot be parsed must also mark the run as an error."""
    agent = Agent(
        model=_StaticModel("not json at all"),
        output_schema={"type": "object", "properties": {"total": {"type": "number"}}},
        telemetry=False,
    )

    run = agent.run("What is the total?")

    assert run.status == RunStatus.error
