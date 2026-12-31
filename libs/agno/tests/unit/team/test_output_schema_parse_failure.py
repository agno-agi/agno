"""A team run with an ``output_schema`` whose final answer cannot be parsed ends as ``RunStatus.error``.

Same contract as the agent fix (#12634) for the team paths: the raw model text used to stay in a
``completed`` run, and streamed runs advertised the schema name in ``content_type`` for a string
body. ``respond_directly`` member schemas (``team._member_response_model``) are covered as well.
"""

import json
from typing import Any, AsyncIterator, Iterator, List

import pytest
from pydantic import BaseModel

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus
from agno.run.team import RunCompletedEvent, RunContentEvent, RunErrorEvent, TeamRunOutput
from agno.team import Team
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


def _team(model: ScriptedModel, db: SqliteDb, **kwargs: Any) -> Team:
    member = Agent(
        name="member",
        id="member-1",
        model=ScriptedModel([_answer("member says hi")] * 10),
        db=db,
        telemetry=False,
    )
    return Team(members=[member], model=model, db=db, telemetry=False, **kwargs)


def _error_events(items: list) -> list:
    return [item for item in items if isinstance(item, RunErrorEvent)]


# ---------------------------------------------------------------------------
# Non-streaming runs
# ---------------------------------------------------------------------------


def test_sync_run_unparseable_answer_marks_error(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(BAD_ANSWER)]), db, output_schema=Answer)
    run = team.run("What is the total?")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == BAD_ANSWER


async def test_async_run_unparseable_answer_marks_error(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(BAD_ANSWER)]), db, output_schema=Answer)
    run = await team.arun("What is the total?")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == BAD_ANSWER


@pytest.mark.parametrize("stream", [False, True])
def test_invalid_json_for_schema_marks_error(stream: bool, tmp_path):
    # Valid JSON that fails Pydantic validation takes a different path than unparseable text.
    bad_json = '{"total": "not a number"}'
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(bad_json)]), db, output_schema=Answer)
    if stream:
        items = list(team.run("hi", stream=True, stream_events=True))
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = team.get_last_run_output()
    else:
        run = team.run("hi")

    assert run is not None
    assert run.status == RunStatus.error
    assert run.content_type == "str"


def test_dict_output_schema_unparseable_answer_marks_error(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer("not json at all")]), db, output_schema={"type": "object"})
    run = team.run("hi")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == "not json at all"


def test_dict_output_schema_valid_answer_still_completes(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(VALID_ANSWER)]), db, output_schema={"type": "object"})
    run = team.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "dict"
    assert run.content == {"total": 12.5, "currency": "USD"}


def test_valid_answer_completes_with_schema_instance(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(VALID_ANSWER)]), db, output_schema=Answer)
    run = team.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "Answer"
    assert isinstance(run.content, Answer)


def test_parse_response_false_is_not_an_error(tmp_path):
    # parse_response=False explicitly asks for the raw JSON string, so it is not a failed parse.
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(VALID_ANSWER)]), db, output_schema=Answer, parse_response=False)
    run = team.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "str"
    assert run.content == VALID_ANSWER


def test_parse_failure_retries_until_a_valid_answer(tmp_path):
    model = ScriptedModel([_answer(BAD_ANSWER), _answer(VALID_ANSWER)])
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(model, db, output_schema=Answer, retries=1, delay_between_retries=0)
    run = team.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "Answer"
    assert isinstance(run.content, Answer)
    assert model.calls == 2


def test_tasks_mode_unparseable_answer_marks_error(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(BAD_ANSWER)] * 6), db, output_schema=Answer, mode="tasks")
    run = team.run("hi")

    assert run.status == RunStatus.error
    assert run.content_type == "str"


def test_tasks_mode_valid_answer_completes(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(VALID_ANSWER)] * 6), db, output_schema=Answer, mode="tasks")
    run = team.run("hi")

    assert run.status == RunStatus.completed
    assert isinstance(run.content, Answer)


# ---------------------------------------------------------------------------
# Streaming runs
# ---------------------------------------------------------------------------


def test_sync_stream_unparseable_answer_emits_error_event(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(BAD_ANSWER)]), db, output_schema=Answer)
    items = list(team.run("hi", stream=True, stream_events=True, yield_run_output=True))

    error_events = _error_events(items)
    completed_events = [item for item in items if isinstance(item, RunCompletedEvent)]

    assert len(error_events) == 1
    assert error_events[0].error_type == "output_schema_parse_error"
    assert completed_events == []

    stored = team.get_last_run_output()
    assert stored is not None
    assert stored.status == RunStatus.error
    assert stored.content_type == "str"


async def test_async_stream_unparseable_answer_emits_error_event(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(BAD_ANSWER)]), db, output_schema=Answer)
    items = [item async for item in team.arun("hi", stream=True, stream_events=True, yield_run_output=True)]

    error_events = _error_events(items)
    completed_events = [item for item in items if isinstance(item, RunCompletedEvent)]

    assert len(error_events) == 1
    assert error_events[0].error_type == "output_schema_parse_error"
    assert completed_events == []


def test_stream_content_events_never_claim_the_schema_for_a_string(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(BAD_ANSWER)]), db, output_schema=Answer)
    items = list(team.run("hi", stream=True, stream_events=True))

    content_events = [item for item in items if isinstance(item, RunContentEvent)]
    assert content_events
    assert all(item.content_type == "str" for item in content_events)
    assert all(isinstance(item.content, str) for item in content_events)


@pytest.mark.parametrize("stream", [False, True])
def test_tasks_mode_stream_unparseable_answer_emits_error_event(stream: bool, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(ScriptedModel([_answer(BAD_ANSWER)] * 6), db, output_schema=Answer, mode="tasks")
    if stream:
        items = list(team.run("hi", stream=True, stream_events=True))
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = team.get_last_run_output()
    else:
        run = team.run("hi")

    assert run is not None
    assert run.status == RunStatus.error


# ---------------------------------------------------------------------------
# Tool calls: only the final answer is validated
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stream", [False, True])
def test_interim_text_and_tools_then_valid_answer_completes(stream: bool, tmp_path):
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
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(model, db, output_schema=Answer, tools=[_hello])
    if stream:
        items = list(team.run("hi", stream=True, stream_events=True, yield_run_output=True))
        run = next(item for item in items if isinstance(item, TeamRunOutput))
        assert not _error_events(items)
    else:
        run = team.run("hi")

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
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(model, db, output_schema=Answer, tools=[_hello])
    if stream:
        items = list(team.run("hi", stream=True, stream_events=True))
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = team.get_last_run_output()
    else:
        run = team.run("hi")

    assert run is not None
    assert run.status == RunStatus.error
    assert model.calls == 2


@pytest.mark.parametrize("stream", [False, True])
def test_stop_after_tool_call_keeps_tool_result_without_schema_error(stream: bool, tmp_path):
    # A stop-after tool ends the run with its result; there is no model answer to parse.
    @tool(stop_after_tool_call=True)
    def final_tool(num: int) -> str:
        """Stop after this tool."""
        return f"done {num}"

    model = ScriptedModel([_tool_call("call-1", "final_tool", {"num": 1})])
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(model, db, output_schema=Answer, tools=[final_tool])
    if stream:
        items = list(team.run("hi", stream=True, stream_events=True, yield_run_output=True))
        run = next(item for item in items if isinstance(item, TeamRunOutput))
        assert not _error_events(items)
    else:
        run = team.run("hi")

    assert run.status == RunStatus.completed
    assert run.content == "done 1"


def test_paused_run_is_not_a_parse_failure(tmp_path):
    @tool(requires_confirmation=True)
    def send_email() -> str:
        """Send an email."""
        return "email sent"

    model = ScriptedModel([_tool_call("call-1", "send_email", {})])
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(model, db, output_schema=Answer, tools=[send_email])
    run = team.run("go")

    assert run.status == RunStatus.paused


# ---------------------------------------------------------------------------
# Delegated member schema (respond_directly) and models that own the parsing
# ---------------------------------------------------------------------------


def _respond_directly_team(member_model: ScriptedModel, db: SqliteDb, **kwargs: Any) -> Team:
    member = Agent(name="m", id="m1", model=member_model, db=db, telemetry=False, **kwargs)
    return Team(
        members=[member],
        model=ScriptedModel([_tool_call("call-1", "delegate_task_to_member", {"member_id": "m1", "task": "do it"})]),
        respond_directly=True,
        db=db,
        telemetry=False,
    )


def test_respond_directly_member_schema_failure_marks_team_error(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _respond_directly_team(ScriptedModel([_answer(BAD_ANSWER)]), db, output_schema=Answer)
    run = team.run("hi")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == BAD_ANSWER


def test_respond_directly_member_schema_valid_answer_completes(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _respond_directly_team(ScriptedModel([_answer(VALID_ANSWER)]), db, output_schema=Answer)
    run = team.run("hi")

    assert run.status == RunStatus.completed
    assert run.content_type == "Answer"
    assert isinstance(run.content, Answer)


def test_respond_directly_member_schema_failure_stream_events(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _respond_directly_team(ScriptedModel([_answer(BAD_ANSWER)]), db, output_schema=Answer)
    items = list(team.run("hi", stream=True, stream_events=True, yield_run_output=True))

    team_errors = [item for item in items if isinstance(item, RunErrorEvent) and getattr(item, "team_id", None)]
    assert team_errors
    assert team_errors[0].error_type == "output_schema_parse_error"

    content_events = [item for item in items if isinstance(item, RunContentEvent)]
    assert content_events
    assert all(item.content_type == "str" for item in content_events)

    stored = team.get_last_run_output()
    assert stored is not None
    assert stored.status == RunStatus.error


def test_member_schema_does_not_leak_into_a_later_run_without_delegation(tmp_path):
    # team._member_response_model is reset per run; a later run that never delegated must not be
    # validated against a previous member schema.
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    member = Agent(
        name="m",
        id="m1",
        model=ScriptedModel([_answer(VALID_ANSWER)] * 3),
        output_schema=Answer,
        db=db,
        telemetry=False,
    )
    team = Team(
        members=[member],
        model=ScriptedModel(
            [
                _tool_call("call-1", "delegate_task_to_member", {"member_id": "m1", "task": "do it"}),
                _answer("plain leader answer"),
            ]
        ),
        respond_directly=True,
        db=db,
        telemetry=False,
    )
    first = team.run("hi")
    second = team.run("hi again")

    assert first.status == RunStatus.completed
    assert second.status == RunStatus.completed
    assert second.content == "plain leader answer"


def _mixed_member_team(
    db: SqliteDb,
    member_a_responses: List[ModelResponse],
    member_b_responses: List[ModelResponse],
    second_delegate_to: str = "b",
) -> Team:
    member_a = Agent(
        name="a", id="a", model=ScriptedModel(member_a_responses), output_schema=Answer, db=db, telemetry=False
    )
    member_b = Agent(name="b", id="b", model=ScriptedModel(member_b_responses), db=db, telemetry=False)
    return Team(
        members=[member_a, member_b],
        model=ScriptedModel(
            [
                _tool_call("call-1", "delegate_task_to_member", {"member_id": "a", "task": "do it"}),
                _tool_call("call-2", "delegate_task_to_member", {"member_id": second_delegate_to, "task": "do it"}),
                _tool_call("call-3", "delegate_task_to_member", {"member_id": "b", "task": "do it"}),
            ]
        ),
        respond_directly=True,
        db=db,
        telemetry=False,
    )


@pytest.mark.parametrize("second_delegate_to", ["b", "zzz"])
def test_stale_member_schema_does_not_affect_a_later_delegation(second_delegate_to: str, tmp_path):
    # Mixed-schema members: a previous delegation to a member with output_schema must not
    # validate the plain-text answer of a later delegation to a schemaless (or unknown) member.
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _mixed_member_team(
        db,
        [_answer(VALID_ANSWER)] * 3,
        [_answer("plain text member answer")] * 3,
        second_delegate_to=second_delegate_to,
    )
    first = team.run("hi")
    second = team.run("hi again")

    assert first.status == RunStatus.completed
    assert isinstance(first.content, Answer)

    assert second.status == RunStatus.completed
    assert second.content_type == "str"
    if second_delegate_to == "b":
        assert second.content == "plain text member answer"
    else:
        # Unknown member: the delegation returns a plain string, not a schema value.
        assert isinstance(second.content, str)
        assert "not found" in second.content


def test_stale_member_schema_does_not_affect_mixed_members_in_stream_and_async(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _mixed_member_team(db, [_answer(VALID_ANSWER)] * 3, [_answer("plain text member answer")] * 3)
    list(team.run("hi", stream=True, stream_events=True))
    stored = team.get_last_run_output()
    assert stored is not None
    assert stored.status == RunStatus.completed
    assert stored.content_type == "Answer"
    assert stored.content == {"total": 12.5, "currency": "USD"}

    items = list(team.run("hi again", stream=True, stream_events=True, yield_run_output=True))
    run = next(item for item in items if isinstance(item, TeamRunOutput))
    assert not _error_events(items)
    assert run.status == RunStatus.completed
    assert run.content == "plain text member answer"


async def test_stale_member_schema_does_not_affect_mixed_members_async(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _mixed_member_team(db, [_answer(VALID_ANSWER)] * 3, [_answer("plain text member answer")] * 3)
    first = await team.arun("hi")
    second = await team.arun("hi again")

    assert first.status == RunStatus.completed
    assert isinstance(first.content, Answer)
    assert second.status == RunStatus.completed
    assert second.content == "plain text member answer"


def test_retry_without_delegation_is_not_validated_against_previous_attempt_schema(tmp_path):
    # A failed attempt delegated to a schema member; the retry answers without delegating.
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    member = Agent(
        name="m",
        id="m1",
        model=ScriptedModel([_answer(BAD_ANSWER), _answer(VALID_ANSWER)]),
        output_schema=Answer,
        db=db,
        telemetry=False,
    )
    team = Team(
        members=[member],
        model=ScriptedModel(
            [
                _tool_call("call-1", "delegate_task_to_member", {"member_id": "m1", "task": "do it"}),
                _answer("plain leader answer"),
            ]
        ),
        respond_directly=True,
        retries=1,
        delay_between_retries=0,
        db=db,
        telemetry=False,
    )
    run = team.run("hi")

    # Not an error: the retry did not delegate, so no member schema applies to its answer.
    # (The retry appends to the previous attempt's content; pre-existing retry behaviour.)
    assert run.status == RunStatus.completed
    assert run.content_type == "str"
    assert isinstance(run.content, str)
    assert run.content.endswith("plain leader answer")


def _respond_directly_member_team(
    db: SqliteDb,
    member_responses: List[ModelResponse],
    leader_responses: List[ModelResponse],
    member_tools: list,
) -> Team:
    member = Agent(
        name="a",
        id="a",
        model=ScriptedModel(member_responses),
        output_schema=Answer,
        tools=member_tools,
        db=db,
        telemetry=False,
    )
    return Team(
        members=[member],
        model=ScriptedModel(leader_responses),
        respond_directly=True,
        db=db,
        telemetry=False,
    )


@pytest.mark.parametrize("continue_mode", ["sync", "stream", "async", "async_stream"])
async def test_continue_of_completed_run_does_not_use_stale_member_schema(continue_mode: str, tmp_path):
    # Continuing a completed respond_directly run auto-forks it and inherits its tools; the new
    # plain leader answer must not be validated against the previous run's member schema, and
    # content_type must not keep claiming "Answer" for a string body.
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _respond_directly_member_team(
        db,
        [_answer(VALID_ANSWER)] * 3,
        [
            _tool_call("call-1", "delegate_task_to_member", {"member_id": "a", "task": "do it"}),
            _answer("plain leader answer"),
        ],
        [],
    )
    session_id, run_id = f"s-{continue_mode}", f"r-{continue_mode}"
    if continue_mode.startswith("async"):
        first = await team.arun("hi", session_id=session_id, run_id=run_id)
    else:
        first = team.run("hi", session_id=session_id, run_id=run_id)
    assert first.status == RunStatus.completed
    assert isinstance(first.content, Answer)

    target = dict(run_id=run_id, session_id=session_id, input="more")
    if continue_mode == "sync":
        second = team.continue_run(**target)
    elif continue_mode == "stream":
        items = list(team.continue_run(stream=True, stream_events=True, yield_run_output=True, **target))
        second = next(item for item in items if isinstance(item, TeamRunOutput))
        assert not _error_events(items)
    elif continue_mode == "async":
        second = await team.acontinue_run(**target)
    else:
        items = [
            item async for item in team.acontinue_run(stream=True, stream_events=True, yield_run_output=True, **target)
        ]
        second = next(item for item in items if isinstance(item, TeamRunOutput))
        assert not _error_events(items)

    assert second.status == RunStatus.completed
    assert second.content_type == "str"
    assert second.content == "plain leader answer"


@pytest.mark.parametrize("continue_mode", ["sync", "stream", "async", "async_stream"])
async def test_member_hitl_continue_keeps_member_schema_parsing(continue_mode: str, tmp_path):
    # Member HITL continuation relies on the schema of the delegated member: the member's
    # structured answer must come back as Answer, not as a raw string.
    @tool(requires_confirmation=True)
    def send_email() -> str:
        """Send an email."""
        return "email sent"

    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _respond_directly_member_team(
        db,
        [_tool_call("m1", "send_email", {}), _answer(VALID_ANSWER), _answer(VALID_ANSWER)],
        [
            _tool_call("call-1", "delegate_task_to_member", {"member_id": "a", "task": "do it"}),
            _answer(VALID_ANSWER),
        ],
        [send_email],
    )
    paused = team.run("hi", session_id="s-hitl", run_id="r-hitl")
    assert paused.status == RunStatus.paused
    for requirement in paused.requirements:
        requirement.confirm()

    target = dict(run_id="r-hitl", session_id="s-hitl", requirements=paused.requirements)
    if continue_mode == "sync":
        run = team.continue_run(**target)
    elif continue_mode == "stream":
        items = list(team.continue_run(stream=True, stream_events=True, yield_run_output=True, **target))
        run = next(item for item in items if isinstance(item, TeamRunOutput))
    elif continue_mode == "async":
        run = await team.acontinue_run(**target)
    else:
        items = [
            item async for item in team.acontinue_run(stream=True, stream_events=True, yield_run_output=True, **target)
        ]
        run = next(item for item in items if isinstance(item, TeamRunOutput))

    assert run.status == RunStatus.completed
    assert run.content_type == "Answer"
    assert isinstance(run.content, Answer)


def test_parser_model_owns_the_parse_not_the_main_model(tmp_path):
    main_model = ScriptedModel([_answer("draft answer for the parser")])
    parser_model = ScriptedModel([_answer(VALID_ANSWER)])
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(main_model, db, parser_model=parser_model, output_schema=Answer)
    run = team.run("hi")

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
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = _team(model, db, output_schema=Answer, tools=[send_email])
    paused = team.run("go", session_id="s-continue", run_id="r-continue")
    assert paused.status == RunStatus.paused
    for requirement in paused.requirements:
        requirement.confirm()

    target = dict(run_id="r-continue", session_id="s-continue", requirements=paused.requirements)
    if continue_mode == "sync":
        run = team.continue_run(**target)
    elif continue_mode == "stream":
        items = list(team.continue_run(stream=True, yield_run_output=True, **target))
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = team.get_run_output("r-continue", "s-continue")
    elif continue_mode == "async":
        run = await team.acontinue_run(**target)
    else:
        items = [item async for item in team.acontinue_run(stream=True, yield_run_output=True, **target)]
        assert any(isinstance(item, RunErrorEvent) for item in items)
        run = team.get_run_output("r-continue", "s-continue")

    assert run is not None
    assert run.status == RunStatus.error
    assert run.content_type == "str"
