"""A run with an ``output_schema`` that cannot parse the final answer ends as ``RunStatus.error``.

Regression tests for issue #12634: the raw model text used to stay in a ``completed`` run (and a
streamed run advertised the schema name in ``content_type`` for a string body), so callers that
trusted ``status == completed`` received a ``str`` instead of the schema instance.
"""

import json
from typing import Any, AsyncIterator, Iterator, List

import pytest
from pydantic import BaseModel

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.agent import RunCompletedEvent, RunErrorEvent, RunEvent, RunOutput
from agno.run.base import RunStatus
from agno.tools import tool

BAD_ANSWER = "Sorry, couldn't format that as JSON."
VALID_ANSWER = '{"total": 12.5, "currency": "USD"}'


class Answer(BaseModel):
    total: float
    currency: str


class ScriptedModel(Model):
    """Offline model returning the given responses, one per call."""

    def __init__(self, responses: List[ModelResponse]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._responses = list(responses)
        self.calls = 0

    def __deepcopy__(self, memo: dict) -> "ScriptedModel":
        return ScriptedModel(list(self._responses))

    def _next(self) -> ModelResponse:
        self.calls += 1
        return self._responses.pop(0)

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next()

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next()

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._next()

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self._next()

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def _answer(text: str) -> ModelResponse:
    return ModelResponse(role="assistant", content=text)


def _hello(num: int) -> str:
    """Say hello."""
    return f"hello {num}"


def _tool_call(call_id: str, name: str, arguments: dict) -> ModelResponse:
    return ModelResponse(
        role="assistant",
        tool_calls=[
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    )


# ---------------------------------------------------------------------------
# Non-streaming runs
# ---------------------------------------------------------------------------


def test_sync_run_unparseable_answer_marks_error():
    agent = Agent(model=ScriptedModel([_answer(BAD_ANSWER)]), output_schema=Answer, telemetry=False)
    run = agent.run("What is the total?")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == BAD_ANSWER


async def test_async_run_unparseable_answer_marks_error():
    agent = Agent(model=ScriptedModel([_answer(BAD_ANSWER)]), output_schema=Answer, telemetry=False)
    run = await agent.arun("What is the total?")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == BAD_ANSWER


@pytest.mark.parametrize("stream", [False, True])
def test_invalid_json_for_schema_marks_error(stream: bool, tmp_path):
    # Valid JSON that fails Pydantic validation takes a different path than unparseable text.
    bad_json = '{"total": "not a number"}'
    db = SqliteDb(db_file=str(tmp_path / "agent.db"))
    agent = Agent(model=ScriptedModel([_answer(bad_json)]), output_schema=Answer, db=db, telemetry=False)
    if stream:
        items = list(agent.run("hi", stream=True, stream_events=True))
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = agent.get_last_run_output()
    else:
        run = agent.run("hi")

    assert run is not None
    assert run.status == RunStatus.error
    assert run.content_type == "str"


def test_dict_output_schema_unparseable_answer_marks_error():
    agent = Agent(
        model=ScriptedModel([_answer("not json at all")]),
        output_schema={"type": "object"},
        telemetry=False,
    )
    run = agent.run("hi")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == "not json at all"


def test_dict_output_schema_valid_answer_still_completes():
    agent = Agent(
        model=ScriptedModel([_answer(VALID_ANSWER)]),
        output_schema={"type": "object"},
        telemetry=False,
    )
    run = agent.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "dict"
    assert run.content == {"total": 12.5, "currency": "USD"}


def test_valid_answer_completes_with_schema_instance():
    agent = Agent(model=ScriptedModel([_answer(VALID_ANSWER)]), output_schema=Answer, telemetry=False)
    run = agent.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "Answer"
    assert isinstance(run.content, Answer)


def test_parse_response_false_is_not_an_error():
    # parse_response=False explicitly asks for the raw JSON string, so it is not a failed parse.
    agent = Agent(
        model=ScriptedModel([_answer(VALID_ANSWER)]),
        output_schema=Answer,
        parse_response=False,
        telemetry=False,
    )
    run = agent.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "str"
    assert run.content == VALID_ANSWER


def test_parse_failure_retries_until_a_valid_answer():
    model = ScriptedModel([_answer(BAD_ANSWER), _answer(VALID_ANSWER)])
    agent = Agent(
        model=model,
        output_schema=Answer,
        retries=1,
        delay_between_retries=0,
        telemetry=False,
    )
    run = agent.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "Answer"
    assert isinstance(run.content, Answer)
    assert model.calls == 2


# ---------------------------------------------------------------------------
# Streaming runs
# ---------------------------------------------------------------------------


def test_sync_stream_unparseable_answer_emits_error_event(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "agent.db"))
    agent = Agent(model=ScriptedModel([_answer(BAD_ANSWER)]), output_schema=Answer, db=db, telemetry=False)
    items = list(agent.run("hi", stream=True, stream_events=True, yield_run_output=True))

    error_events = [item for item in items if isinstance(item, RunErrorEvent)]
    completed_events = [item for item in items if isinstance(item, RunCompletedEvent)]

    assert len(error_events) == 1
    assert error_events[0].error_type == "output_schema_parse_error"
    assert completed_events == []

    stored = agent.get_last_run_output()
    assert stored is not None
    assert stored.status == RunStatus.error
    assert stored.content_type == "str"


async def test_async_stream_unparseable_answer_emits_error_event(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "agent.db"))
    agent = Agent(model=ScriptedModel([_answer(BAD_ANSWER)]), output_schema=Answer, db=db, telemetry=False)
    items = [item async for item in agent.arun("hi", stream=True, stream_events=True, yield_run_output=True)]

    error_events = [item for item in items if isinstance(item, RunErrorEvent)]
    completed_events = [item for item in items if isinstance(item, RunCompletedEvent)]

    assert len(error_events) == 1
    assert completed_events == []


def test_stream_content_events_never_claim_the_schema_for_a_string():
    agent = Agent(model=ScriptedModel([_answer(BAD_ANSWER)]), output_schema=Answer, telemetry=False)
    items = list(agent.run("hi", stream=True, stream_events=True))

    content_events = [item for item in items if getattr(item, "event", None) in ("run_content", RunEvent.run_content)]
    assert content_events
    assert all(item.content_type == "str" for item in content_events)
    assert all(isinstance(item.content, str) for item in content_events)


# ---------------------------------------------------------------------------
# Tool calls: only the final answer is validated
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stream", [False, True])
def test_interim_text_and_tools_then_valid_answer_completes(stream: bool):
    # Text written before a tool call is not the final answer and must not fail the run.
    model = ScriptedModel(
        [
            ModelResponse(
                role="assistant",
                content="Let me look that up.",
                tool_calls=[
                    {"id": "call-1", "type": "function", "function": {"name": "_hello", "arguments": '{"num": 1}'}}
                ],
            ),
            _answer(VALID_ANSWER),
        ]
    )
    agent = Agent(model=model, output_schema=Answer, tools=[_hello], telemetry=False)
    if stream:
        items = list(agent.run("hi", stream=True, stream_events=True, yield_run_output=True))
        run = next(item for item in items if isinstance(item, RunOutput))
        assert not any(isinstance(item, RunErrorEvent) for item in items)
    else:
        run = agent.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "Answer"
    assert isinstance(run.content, Answer)
    assert model.calls == 2


@pytest.mark.parametrize("stream", [False, True])
def test_tools_then_unparseable_final_answer_marks_error(stream: bool, tmp_path):
    model = ScriptedModel(
        [
            _tool_call("call-1", "_hello", {"num": 1}),
            _answer("final answer is 12.5 dollars"),
        ]
    )
    db = SqliteDb(db_file=str(tmp_path / "agent.db"))
    agent = Agent(model=model, output_schema=Answer, tools=[_hello], db=db, telemetry=False)
    if stream:
        items = list(agent.run("hi", stream=True, stream_events=True))
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = agent.get_last_run_output()
    else:
        run = agent.run("hi")

    assert run is not None
    assert run.status == RunStatus.error
    assert model.calls == 2


@pytest.mark.parametrize("stream", [False, True])
def test_stop_after_tool_call_keeps_tool_result_without_schema_error(stream: bool):
    # A stop-after tool ends the run with its result; there is no model answer to parse.
    @tool(stop_after_tool_call=True)
    def final_tool(num: int) -> str:
        """Stop after this tool."""
        return f"done {num}"

    model = ScriptedModel([_tool_call("call-1", "final_tool", {"num": 1})])
    agent = Agent(model=model, output_schema=Answer, tools=[final_tool], telemetry=False)
    if stream:
        items = list(agent.run("hi", stream=True, stream_events=True, yield_run_output=True))
        run = next(item for item in items if isinstance(item, RunOutput))
        assert not any(isinstance(item, RunErrorEvent) for item in items)
    else:
        run = agent.run("hi")

    assert run.status == RunStatus.completed
    assert run.content == "done 1"


# ---------------------------------------------------------------------------
# Models that own the parsing, and continued runs
# ---------------------------------------------------------------------------


def test_parser_model_owns_the_parse_not_the_main_model():
    main_model = ScriptedModel([_answer("draft answer for the parser")])
    parser_model = ScriptedModel([_answer(VALID_ANSWER)])
    agent = Agent(model=main_model, parser_model=parser_model, output_schema=Answer, telemetry=False)
    run = agent.run("hi")

    assert run.status == RunStatus.completed
    assert isinstance(run.content, Answer)
    assert parser_model.calls == 1


@pytest.mark.parametrize("continue_mode", ["sync", "stream", "async", "async_stream"])
async def test_continue_run_unparseable_answer_marks_error(continue_mode: str, tmp_path):
    @tool(requires_confirmation=True)
    def send_email() -> str:
        """Send an email."""
        return "email sent"

    model = ScriptedModel([_tool_call("call-1", "send_email", {}), _answer(BAD_ANSWER)])
    db = SqliteDb(db_file=str(tmp_path / "agent.db"))
    agent = Agent(model=model, output_schema=Answer, tools=[send_email], db=db, telemetry=False)
    paused = agent.run("go", session_id="s-continue", run_id="r-continue")
    assert paused.status == RunStatus.paused
    for requirement in paused.requirements:
        requirement.confirm()

    target = dict(run_id="r-continue", session_id="s-continue", requirements=paused.requirements)
    if continue_mode == "sync":
        run = agent.continue_run(**target)
    elif continue_mode == "stream":
        items = list(agent.continue_run(stream=True, yield_run_output=True, **target))
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = agent.get_run_output("r-continue", "s-continue")
    elif continue_mode == "async":
        run = await agent.acontinue_run(**target)
    else:
        items = [item async for item in agent.acontinue_run(stream=True, yield_run_output=True, **target)]
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = agent.get_run_output("r-continue", "s-continue")

    assert run is not None
    assert run.status == RunStatus.error
    assert run.content_type == "str"
