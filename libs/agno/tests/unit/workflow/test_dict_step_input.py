"""Structured data and scalar step results must reach the agent or team model."""

import json
from typing import Any, AsyncIterator, Dict, Iterator, List

import pytest
from pydantic import BaseModel, RootModel, StrictBool, StrictFloat, StrictInt

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.team import Team
from agno.utils.message import is_message_dict, message_from_dict
from agno.workflow import Step, Workflow
from agno.workflow.types import StepInput, StepOutput

ORDER: Dict[str, Any] = {"order_id": 42, "items": ["apple", "pear"]}
# Fails Message validation: content must be a string or a list.
INVALID_MESSAGE: Dict[str, Any] = {"role": "user", "content": 42}


class _RecordingModel(Model):
    """Offline model that records the user messages it is sent."""

    def __init__(self):
        super().__init__(id="recording", name="recording", provider="test")
        self.user_messages: List[Any] = []

    def _respond(self, messages) -> ModelResponse:
        self.user_messages.extend(m.content for m in messages if m.role == "user")
        response = ModelResponse(role="assistant", content="done")
        response.response_usage = MessageMetrics(input_tokens=1, output_tokens=1, total_tokens=2)
        return response

    def invoke(self, *args, messages=None, **kwargs) -> ModelResponse:
        return self._respond(messages)

    async def ainvoke(self, *args, messages=None, **kwargs) -> ModelResponse:
        return self._respond(messages)

    def invoke_stream(self, *args, messages=None, **kwargs) -> Iterator[ModelResponse]:
        yield self._respond(messages)

    async def ainvoke_stream(self, *args, messages=None, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._respond(messages)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def _extract(step_input: StepInput) -> StepOutput:
    return StepOutput(content=ORDER)


def _workflow(model: _RecordingModel, **step_kwargs: Any) -> Workflow:
    agent = Agent(name="summarizer", model=model)
    return Workflow(
        name="orders",
        steps=[Step(name="extract", executor=_extract), Step(name="summarize", agent=agent, **step_kwargs)],
    )


def _team(model: _RecordingModel, **kwargs: Any) -> Team:
    return Team(name="reviewers", members=[Agent(name="member", model=_RecordingModel())], model=model, **kwargs)


def _assert_saw(model: _RecordingModel, expected: Dict[str, Any] = ORDER) -> None:
    assert len(model.user_messages) == 1
    assert json.loads(model.user_messages[0]) == expected


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------
def test_is_message_dict():
    assert is_message_dict({"role": "user", "content": "hi"})
    assert is_message_dict({"role": "assistant", "tool_calls": []})
    # Message allows extra fields, so a dict with only a role stays a message, as before
    assert is_message_dict({"role": "user"})
    assert not is_message_dict(ORDER)
    assert not is_message_dict(INVALID_MESSAGE)
    assert not is_message_dict("hi")


def test_message_from_dict_keeps_a_chat_message():
    message = message_from_dict({"role": "assistant", "content": "hi"})
    assert (message.role, message.content) == ("assistant", "hi")


def test_message_from_dict_serializes_data():
    message = message_from_dict(ORDER, role="developer")
    assert message.role == "developer"
    assert json.loads(message.content) == ORDER  # type: ignore[arg-type]


def test_message_from_dict_falls_back_when_a_message_dict_is_invalid():
    message = message_from_dict(INVALID_MESSAGE)
    assert isinstance(message, Message)
    assert json.loads(message.content) == INVALID_MESSAGE  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Workflow steps
# ---------------------------------------------------------------------------
def test_agent_step_receives_dict_from_previous_step():
    model = _RecordingModel()
    _workflow(model).run("go")
    _assert_saw(model)


def test_agent_step_receives_dict_from_previous_step_stream():
    model = _RecordingModel()
    for _ in _workflow(model).run("go", stream=True):
        pass
    _assert_saw(model)


@pytest.mark.asyncio
async def test_agent_step_receives_dict_from_previous_step_async():
    model = _RecordingModel()
    await _workflow(model).arun("go")
    _assert_saw(model)


@pytest.mark.asyncio
async def test_agent_step_receives_dict_from_previous_step_async_stream():
    model = _RecordingModel()
    async for _ in _workflow(model).arun("go", stream=True):
        pass
    _assert_saw(model)


@pytest.mark.parametrize("data", [ORDER, INVALID_MESSAGE])
def test_agent_step_receives_dict_workflow_input(data):
    model = _RecordingModel()
    workflow = Workflow(name="orders", steps=[Step(name="summarize", agent=Agent(name="summarizer", model=model))])

    workflow.run(input=data)

    _assert_saw(model, data)


def test_agent_step_receives_empty_dict_from_previous_step():
    model = _RecordingModel()
    agent = Agent(name="summarizer", model=model)
    workflow = Workflow(
        name="orders",
        steps=[
            Step(name="extract", executor=lambda step_input: StepOutput(content={})),
            Step(name="summarize", agent=agent),
        ],
    )

    workflow.run("original prompt")

    # The agent gets the empty result, not the workflow input
    _assert_saw(model, {})


@pytest.mark.asyncio
@pytest.mark.parametrize("content", [0, 1, False, True, 0.0, 2.5])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("executor", ["agent", "team"])
@pytest.mark.parametrize("typed", [False, True])
async def test_scalar_step_output_reaches_model(content, stream, use_async, executor, typed):
    model = _RecordingModel()
    # Strict schemas reject values converted to strings before validation.
    schemas = {bool: RootModel[StrictBool], int: RootModel[StrictInt], float: RootModel[StrictFloat]}
    schema = schemas[type(content)] if typed else None
    if executor == "agent":
        step = Step(name="review", agent=Agent(model=model, input_schema=schema))
    else:
        step = Step(name="review", team=_team(model, input_schema=schema))
    workflow = Workflow(
        name="invoices",
        steps=[Step(name="count", executor=lambda step_input: StepOutput(content=content)), step],
    )

    if use_async:
        if stream:
            async for _ in workflow.arun("original prompt", stream=True):
                pass
        else:
            await workflow.arun("original prompt")
    elif stream:
        list(workflow.run("original prompt", stream=True))
    else:
        workflow.run("original prompt")

    assert model.user_messages == [json.dumps(content)]


@pytest.mark.parametrize("executor", ["agent", "team"])
@pytest.mark.parametrize("content", [0, False, 0.0, 42])
def test_object_schema_receives_scalar_for_validation(executor, content):
    class Invoice(BaseModel):
        count: int

    model = _RecordingModel()
    if executor == "agent":
        review = Step(name="review", agent=Agent(model=model, input_schema=Invoice))
    else:
        review = Step(name="review", team=_team(model, input_schema=Invoice))
    workflow = Workflow(
        name="invoices",
        steps=[
            Step(name="count", executor=lambda step_input: StepOutput(content=content)),
            review,
        ],
    )

    result = workflow.run({"count": 99})

    assert not result.step_results[-1].success
    assert f"Cannot validate {type(content)} against input_schema" in result.step_results[-1].error
    assert model.user_messages == []


@pytest.mark.parametrize("content", [None, "", []])
def test_agent_step_falls_back_to_workflow_input_for_other_empty_content(content):
    model = _RecordingModel()
    agent = Agent(name="summarizer", model=model)
    workflow = Workflow(
        name="orders",
        steps=[
            Step(name="extract", executor=lambda step_input: StepOutput(content=content)),
            Step(name="summarize", agent=agent),
        ],
    )

    workflow.run("original prompt")

    assert model.user_messages == ["original prompt"]


def test_team_step_receives_dict_from_previous_step():
    model = _RecordingModel()
    workflow = Workflow(
        name="orders", steps=[Step(name="extract", executor=_extract), Step(name="review", team=_team(model))]
    )

    workflow.run("go")

    _assert_saw(model)


def test_agent_step_with_workflow_history_receives_json_not_a_repr():
    model = _RecordingModel()
    workflow = _workflow(model, add_workflow_history=True)
    workflow.db = InMemoryDb()

    workflow.run("go")
    workflow.run("go again")

    # The second run has history to prepend. The order must still be JSON inside it.
    assert len(model.user_messages) == 2
    assert json.dumps(ORDER, indent=2) in model.user_messages[1]


def test_agent_step_keeps_a_chat_message_dict():
    model = _RecordingModel()
    workflow = Workflow(name="orders", steps=[Step(name="summarize", agent=Agent(name="summarizer", model=model))])

    workflow.run(input={"role": "user", "content": "hello"})

    assert model.user_messages == ["hello"]


# ---------------------------------------------------------------------------
# Agent and team, no workflow
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("data", [ORDER, INVALID_MESSAGE])
def test_agent_receives_dict_input(data):
    model = _RecordingModel()
    Agent(name="summarizer", model=model).run(input=data)
    _assert_saw(model, data)


@pytest.mark.asyncio
async def test_agent_receives_dict_input_async():
    model = _RecordingModel()
    await Agent(name="summarizer", model=model).arun(input=ORDER)
    _assert_saw(model)


def test_agent_keeps_a_chat_message_dict():
    model = _RecordingModel()
    Agent(name="summarizer", model=model).run(input={"role": "user", "content": "hello"})
    assert model.user_messages == ["hello"]


@pytest.mark.parametrize("data", [ORDER, INVALID_MESSAGE])
def test_team_receives_dict_input(data):
    model = _RecordingModel()
    _team(model).run(input=data)
    _assert_saw(model, data)


@pytest.mark.asyncio
async def test_team_receives_dict_input_async():
    model = _RecordingModel()
    await _team(model).arun(input=ORDER)
    _assert_saw(model)
