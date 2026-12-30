import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, Iterator, List, Literal, Optional

import pytest
from pydantic import BaseModel, Field
from typing_extensions import Annotated

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.exceptions import InputCheckError, ModelProviderError
from agno.media import File, Image
from agno.memory import MemoryManager
from agno.models.base import Model
from agno.models.decision import BinaryAnswer, ChoiceAnswer, DecisionModel, Score, ScoreAnswer
from agno.models.message import Message
from agno.models.openai import OpenAIResponses
from agno.models.response import ModelResponse
from agno.models.typesafe import Jev
from agno.models.utils import get_agent_model, get_model
from agno.run import RunStatus
from agno.run.agent import RunCompletedEvent, RunContentEvent, RunErrorEvent, RunEvent, RunOutput, RunStartedEvent
from agno.run.background import _background_tasks
from agno.team import Team


class Ticket(BaseModel):
    """Triage a support ticket."""

    area: Literal["billing", "technical"] = Field(description="Which team owns it")
    urgent: bool = Field(description="Needs action today")
    severity: Annotated[int, Score(levels=["Low", "High"])] = Field(description="How bad")


RESPONSE = {
    "model": "fake-1",
    "answers": {
        "area": {"type": "choice", "choice": "technical", "probabilities": {"billing": 0.1, "technical": 0.9}},
        "urgent": {"type": "noul", "noul": 0.93},
        "severity": {"type": "score", "score": 0.8, "probabilities": {"0": 0.2, "1": 0.8}, "confidence": 0.6},
    },
    "usage": {"input_tokens": 120, "output_tokens": 0},
}


@dataclass
class FakeDecisionModel(DecisionModel):
    id: str = "fake"
    name: str = "FakeDecisionModel"
    provider: Optional[str] = "Fake"
    response: Dict[str, Any] = field(default_factory=lambda: RESPONSE)
    error: Optional[Exception] = None
    requests: List[Dict[str, Any]] = field(default_factory=list)

    def _request(self, body: Dict[str, Any]) -> Dict[str, Any]:
        self.requests.append(body)
        if self.error is not None:
            raise self.error
        return self.response

    async def _arequest(self, body: Dict[str, Any]) -> Dict[str, Any]:
        return self._request(body)


EXPECTED = Ticket(area="technical", urgent=True, severity=1)


def assert_completed(run: RunOutput) -> None:
    assert run.status == RunStatus.completed
    assert run.content == EXPECTED
    assert run.content_type == "Ticket"
    assert run.decisions is not None
    assert run.decisions["urgent"] == BinaryAnswer(probability=0.93, value=True)
    assert run.decisions["area"] == ChoiceAnswer(value="technical", probabilities={"billing": 0.1, "technical": 0.9})
    assert isinstance(run.decisions["severity"], ScoreAnswer)
    assert run.metrics is not None and run.metrics.input_tokens == 120


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


def test_run_fills_output_schema():
    model = FakeDecisionModel()
    agent = Agent(model=model, output_schema=Ticket)

    run = agent.run("Checkout is down")

    assert_completed(run)
    body = model.requests[0]
    assert body["state"] == "Checkout is down"
    assert set(body["questions"]) == {"area", "urgent", "severity"}
    assert body["questions"]["urgent"]["instructions"] == "Triage a support ticket.\nNeeds action today"
    assert run.messages is not None
    assert [m.role for m in run.messages] == ["user", "assistant"]
    assert run.messages[0].content == "Checkout is down"
    assert json.loads(run.messages[1].content) == EXPECTED.model_dump()
    assert run.model == "fake" and run.model_provider == "Fake"


async def test_arun_fills_output_schema():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    assert_completed(await agent.arun("Checkout is down"))


def test_structured_input_becomes_dict_state():
    class TicketInput(BaseModel):
        subject: str
        body: str

    model = FakeDecisionModel()
    agent = Agent(model=model, output_schema=Ticket, input_schema=TicketInput)
    agent.run(TicketInput(subject="Down", body="Checkout fails"))
    assert model.requests[0]["state"] == {"subject": "Down", "body": "Checkout fails"}


def test_message_input_is_sent_as_its_text():
    model = FakeDecisionModel()
    Agent(model=model, output_schema=Ticket).run(Message(role="user", content="Checkout fails"))
    assert model.requests[0]["state"] == "Checkout fails"


def test_refusal_on_a_required_field_still_reports_answers_and_usage():
    response = {**RESPONSE, "answers": {**RESPONSE["answers"], "urgent": {"type": "refusal"}}}
    result = Agent(model=FakeDecisionModel(response=response), output_schema=Ticket).run("x")
    assert result.status == RunStatus.error
    assert "declined to answer 'urgent'" in str(result.content)
    assert isinstance(result.decisions["area"], ChoiceAnswer)
    assert result.metrics is not None and result.metrics.input_tokens == 120


@pytest.mark.parametrize(
    "option", ["add_history_to_context", "add_dependencies_to_context", "add_session_state_to_context"]
)
def test_run_options_that_add_to_a_prompt_are_rejected(option):
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    with pytest.raises(ValueError, match=f"`{option}`"):
        agent.run("x", **{option: True})


@pytest.mark.asyncio
async def test_async_run_options_that_add_to_a_prompt_are_rejected():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    with pytest.raises(ValueError, match="`add_history_to_context`"):
        await agent.arun("x", add_history_to_context=True)


def test_per_run_output_schema():
    model = FakeDecisionModel()
    agent = Agent(model=model)
    assert_completed(agent.run("Checkout is down", output_schema=Ticket))


# ---------------------------------------------------------------------------
# Streaming
# ---------------------------------------------------------------------------


def test_stream_yields_content_event():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    events = list(agent.run("Checkout is down", stream=True))
    assert [type(e) for e in events] == [RunContentEvent]
    assert events[0].content == EXPECTED
    assert events[0].content_type == "Ticket"


def test_stream_events_and_run_output():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    events = list(agent.run("Checkout is down", stream=True, stream_events=True, yield_run_output=True))
    assert [type(e) for e in events] == [RunStartedEvent, RunContentEvent, RunCompletedEvent, RunOutput]
    completed = events[2]
    assert completed.decisions is not None and completed.decisions["urgent"].probability == 0.93
    json.dumps(completed.to_dict())
    assert_completed(events[3])


async def test_async_stream_events():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    events = [e async for e in agent.arun("Checkout is down", stream=True, stream_events=True)]
    assert [type(e) for e in events] == [RunStartedEvent, RunContentEvent, RunCompletedEvent]


# ---------------------------------------------------------------------------
# Errors and hooks
# ---------------------------------------------------------------------------


def test_provider_error_marks_run_as_error():
    agent = Agent(
        model=FakeDecisionModel(error=ModelProviderError("upstream down", status_code=400)), output_schema=Ticket
    )
    run = agent.run("x")
    assert run.status == RunStatus.error
    assert run.content == "upstream down"


def test_stream_provider_error_yields_error_event():
    agent = Agent(
        model=FakeDecisionModel(error=ModelProviderError("upstream down", status_code=400)), output_schema=Ticket
    )
    events = list(agent.run("x", stream=True))
    assert len(events) == 1 and isinstance(events[0], RunErrorEvent)


def test_agent_retries_decision_errors():
    model = FakeDecisionModel(error=ModelProviderError("flaky", status_code=400))
    agent = Agent(model=model, output_schema=Ticket, retries=1, delay_between_retries=0)
    agent.run("x")
    assert len(model.requests) == 2


def test_pre_hook_guardrail_blocks_run():
    def block(run_input, **kwargs):
        raise InputCheckError("blocked")

    model = FakeDecisionModel()
    agent = Agent(model=model, output_schema=Ticket, pre_hooks=[block])
    run = agent.run("x")
    assert run.status == RunStatus.error
    assert model.requests == []


def test_guardrail_rejection_is_not_retried():
    calls = []

    def block(run_input, **kwargs):
        calls.append(1)
        raise InputCheckError("blocked")

    agent = Agent(
        model=FakeDecisionModel(), output_schema=Ticket, pre_hooks=[block], retries=2, delay_between_retries=0
    )
    agent.run("x")
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("use_async", [False, True])
async def test_extra_run_kwargs_reach_hooks_without_colliding(use_async, stream):
    seen: Dict[str, Any] = {}

    def guard(run_input, tenant: Optional[str] = None, pre_session: Any = None) -> None:
        seen.update(tenant=tenant, pre_session=pre_session)

    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, pre_hooks=[guard])
    kwargs: Dict[str, Any] = dict(tenant="acme", pre_session="from-caller")
    if stream:
        kwargs.update(stream=True, yield_run_output=True)
    if use_async:
        result = agent.arun("x", **kwargs)
        run = [e async for e in result][-1] if stream else await result  # type: ignore[union-attr,misc]
    else:
        result = agent.run("x", **kwargs)
        run = list(result)[-1] if stream else result  # type: ignore[arg-type]

    assert_completed(run)
    assert seen == {"tenant": "acme", "pre_session": "from-caller"}


def test_post_hook_sees_typed_content():
    seen = []

    def record(run_output, **kwargs):
        seen.append((run_output.content, run_output.decisions["urgent"].value))

    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, post_hooks=[record])
    agent.run("x")
    assert seen == [(EXPECTED, True)]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def lookup(query: str) -> str:
    """Look something up."""
    return query


@pytest.mark.parametrize(
    "settings, message",
    [
        ({"tools": [lookup]}, "`tools`"),
        ({"parser_model": OpenAIResponses(id="gpt-5.6-luna", api_key="k")}, "`parser_model`"),
        ({"reasoning_model": OpenAIResponses(id="gpt-5.6-luna", api_key="k")}, "`reasoning_model`"),
        ({"update_memory_on_run": True}, "`memory`"),
        ({"followups": True, "followup_model": OpenAIResponses(id="gpt-5.6-luna", api_key="k")}, "`followups`"),
        ({"enable_session_summaries": True}, "`session summaries`"),
        ({"compress_tool_results": True}, "`compression`"),
        ({"compaction": True}, "`compaction`"),
        ({"add_history_to_context": True}, "`add_history_to_context`"),
        ({"introduction": "Hi"}, "`introduction`"),
        ({"instructions": "Be strict"}, "`instructions`"),
        ({"system_message": "You triage"}, "`system_message`"),
        ({"additional_context": "Context"}, "`additional_context`"),
        ({"add_datetime_to_context": True}, "`add_datetime_to_context`"),
        ({"read_chat_history": True}, "`read_chat_history`"),
        ({"add_memories_to_context": True}, "`add_memories_to_context`"),
    ],
)
def test_construction_rejects_chat_only_settings(settings, message):
    with pytest.raises(ValueError, match=message):
        Agent(model=FakeDecisionModel(), output_schema=Ticket, **settings)


def test_memory_is_rejected_even_with_its_own_model():
    memory = MemoryManager(model=OpenAIResponses(id="gpt-5.6-luna", api_key="k"))
    with pytest.raises(ValueError, match="`memory`"):
        Agent(model=FakeDecisionModel(), output_schema=Ticket, memory_manager=memory)


def test_media_is_rejected_instead_of_dropped():
    model = FakeDecisionModel()
    agent = Agent(model=model, output_schema=Ticket)
    with pytest.raises(ValueError, match="do not accept images"):
        agent.run("x", images=[Image(url="https://example.com/a.png")])
    assert model.requests == []


async def test_async_media_is_rejected():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    with pytest.raises(ValueError, match="do not accept files"):
        await agent.arun("x", files=[File(content=b"data", mime_type="text/plain")])


@pytest.mark.parametrize("wrap", [lambda message: message, lambda message: [message]])
def test_media_inside_a_message_is_rejected(wrap):
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    message = Message(role="user", content="see the screenshot", images=[Image(url="https://example.com/a.png")])
    with pytest.raises(ValueError, match="do not accept images"):
        agent.run(wrap(message))


async def test_async_media_inside_a_message_is_rejected():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    message = Message(role="user", content="listen", files=[File(content=b"abc", mime_type="text/plain")])
    with pytest.raises(ValueError, match="do not accept files"):
        await agent.arun(message)


def test_a_dict_input_with_a_media_named_key_is_state():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    assert_completed(agent.run({"subject": "Checkout down", "files": ["trace.log"]}))


def test_completed_event_carries_the_stored_session_state(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "decision.db"))
    Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s", session_state={"count": 1}).run("x")

    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s")
    events = list(agent.run("x", stream=True, stream_events=True))
    assert events[-1].event == RunEvent.run_completed.value
    assert events[-1].session_state == {"count": 1}


async def test_async_completed_event_carries_the_stored_session_state(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "decision.db"))
    Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s", session_state={"count": 1}).run("x")

    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s")
    events = [event async for event in agent.arun("x", stream=True, stream_events=True)]
    assert events[-1].session_state == {"count": 1}


async def test_closing_an_async_stream_still_stores_the_run(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "decision.db"))
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s")
    stream = agent.arun("x", stream=True, stream_events=True)
    async for event in stream:
        if event.event == RunEvent.run_content.value:
            break
    await stream.aclose()
    await asyncio.gather(*_background_tasks)

    session = agent.get_session(session_id="s")
    assert session is not None and [run.status for run in session.runs] == [RunStatus.cancelled]


async def test_closing_an_async_stream_after_completion_keeps_the_run_completed(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "decision.db"))
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s")
    stream = agent.arun("x", stream=True, stream_events=True)
    async for event in stream:
        if event.event == RunEvent.run_completed.value:
            break
    await stream.aclose()
    await asyncio.gather(*_background_tasks)

    session = agent.get_session(session_id="s")
    assert session is not None and [run.status for run in session.runs] == [RunStatus.completed]


def test_closing_a_sync_stream_still_stores_the_run(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "decision.db"))
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s")
    stream = agent.run("x", stream=True, stream_events=True)
    for event in stream:
        if event.event == RunEvent.run_content.value:
            break
    stream.close()

    session = agent.get_session(session_id="s")
    assert session is not None and [run.status for run in session.runs] == [RunStatus.cancelled]


def test_closing_a_sync_stream_after_completion_keeps_the_run_completed(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "decision.db"))
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db, session_id="s")
    stream = agent.run("x", stream=True, stream_events=True)
    for event in stream:
        if event.event == RunEvent.run_completed.value:
            break
    stream.close()

    session = agent.get_session(session_id="s")
    assert session is not None and [run.status for run in session.runs] == [RunStatus.completed]


def test_a_run_cancelled_before_the_request_does_not_reach_the_provider():
    model = FakeDecisionModel()
    agent = Agent(model=model, output_schema=Ticket)
    stream = agent.run("x", stream=True, stream_events=True)
    started = next(stream)
    assert agent.cancel_run(started.run_id)
    events = list(stream)
    assert model.requests == []
    assert RunEvent.run_cancelled.value in [event.event for event in events]


async def test_an_async_run_cancelled_before_the_request_does_not_reach_the_provider():
    model = FakeDecisionModel()
    agent = Agent(model=model, output_schema=Ticket)
    stream = agent.arun("x", stream=True, stream_events=True)
    started = await stream.__anext__()
    assert await agent.acancel_run(started.run_id)
    events = [event async for event in stream]
    assert model.requests == []
    assert RunEvent.run_cancelled.value in [event.event for event in events]


def test_run_without_output_schema_raises():
    agent = Agent(model=FakeDecisionModel())
    with pytest.raises(ValueError, match="needs an `output_schema`"):
        agent.run("x")


def test_unsupported_schema_raises_at_construction():
    class Summary(BaseModel):
        text: str

    with pytest.raises(ValueError, match="Summary.text"):
        Agent(model=FakeDecisionModel(), output_schema=Summary)


def test_continue_run_and_background_are_rejected():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    with pytest.raises(ValueError, match="cannot be continued"):
        agent.continue_run(run_id="r", session_id="s")


async def test_background_run_is_rejected(tmp_path):
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=SqliteDb(db_file=str(tmp_path / "bg.db")))
    with pytest.raises(ValueError, match="Background runs"):
        await agent.arun("x", background=True)


# ---------------------------------------------------------------------------
# Storage and model resolution
# ---------------------------------------------------------------------------


def test_completed_event_round_trip_keeps_typed_decisions():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    events = list(agent.run("x", stream=True, stream_events=True))
    completed = events[-1]
    restored = RunCompletedEvent.from_dict(json.loads(json.dumps(completed.to_dict())))
    assert restored.decisions == completed.decisions
    assert isinstance(restored.decisions["urgent"], BinaryAnswer)


def test_run_output_round_trip_keeps_typed_decisions():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    run = agent.run("x")
    restored = RunOutput.from_dict(json.loads(json.dumps(run.to_dict())))
    assert restored.decisions == run.decisions
    assert isinstance(restored.decisions["severity"], ScoreAnswer)


def test_session_persists_decision_runs(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "decisions.db"))
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket, db=db)
    agent.run("first", session_id="s1")
    agent.run("second", session_id="s1")

    session = agent.get_session(session_id="s1")
    assert session is not None and session.runs is not None
    assert len(session.runs) == 2
    assert session.runs[-1].decisions["urgent"].value is True


def test_stored_answer_of_an_unknown_type_does_not_break_the_session():
    agent = Agent(model=FakeDecisionModel(), output_schema=Ticket)
    stored = agent.run("x").to_dict()
    stored["decisions"]["urgent"] = {"type": "noul", "probability": 0.9, "value": True}

    restored = RunOutput.from_dict(json.loads(json.dumps(stored)))
    assert restored.decisions["urgent"] == {"type": "noul", "probability": 0.9, "value": True}
    assert isinstance(restored.decisions["severity"], ScoreAnswer)
    assert json.loads(json.dumps(restored.to_dict()))["decisions"]["urgent"]["type"] == "noul"


def test_agent_model_string_resolves_decision_model():
    assert isinstance(get_agent_model("typesafe:jev-latest"), Jev)
    with pytest.raises(ValueError, match="can only be used as an Agent's `model`"):
        get_model("typesafe:jev-latest")


def test_decision_model_is_rejected_in_other_model_slots():
    with pytest.raises(ValueError, match="can only be used as an Agent's `model`"):
        Agent(model=FakeDecisionModel(), output_schema=Ticket, output_model=Jev(api_key="k"))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------


class _ScriptedLeader(Model):
    """Delegates once to the triage member, then answers."""

    def __init__(self) -> None:
        super().__init__(id="leader", name="leader", provider="test")
        self._turn = 0

    def __deepcopy__(self, memo: dict) -> "_ScriptedLeader":
        return self

    def _next(self) -> ModelResponse:
        self._turn += 1
        if self._turn == 1:
            response = ModelResponse(role="assistant")
            args = json.dumps({"member_id": "triage", "task": "Checkout is down"})
            response.tool_calls = [
                {"id": "call-1", "type": "function", "function": {"name": "delegate_task_to_member", "arguments": args}}
            ]
            return response
        return ModelResponse(content="routed", role="assistant")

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


def test_decision_agent_as_team_member():
    member = Agent(id="triage", name="Triage", model=FakeDecisionModel(), output_schema=Ticket, telemetry=False)
    team = Team(model=_ScriptedLeader(), members=[member], telemetry=False)

    run = team.run("Route this ticket")

    assert run.member_responses
    member_run = run.member_responses[0]
    assert isinstance(member_run, RunOutput)
    assert member_run.content == EXPECTED
    assert member_run.decisions is not None and member_run.decisions["urgent"].value is True


@pytest.mark.parametrize("option", ["add_session_state_to_context", "add_dependencies_to_context"])
def test_team_context_options_do_not_fail_a_decision_member(option):
    member = Agent(id="triage", name="Triage", model=FakeDecisionModel(), output_schema=Ticket, telemetry=False)
    team = Team(
        model=_ScriptedLeader(),
        members=[member],
        session_state={"k": 1},
        dependencies={"d": 1},
        telemetry=False,
        **{option: True},
    )

    run = team.run("Route this ticket")

    assert run.member_responses and run.member_responses[0].content == EXPECTED


def test_decision_model_cannot_lead_a_team():
    with pytest.raises(ValueError, match="can only be used as an Agent's `model`"):
        Team(model=Jev(api_key="k"), members=[Agent(model=FakeDecisionModel(), output_schema=Ticket)])


def test_agent_config_stores_decision_model_without_secrets():
    agent = Agent(model=Jev(api_key="secret-key"), output_schema=Ticket)
    config = agent.to_dict()
    assert config["model"] == {"name": "Jev", "id": "jev-latest", "provider": "TypeSafe"}
    assert "secret-key" not in json.dumps(config, default=str)


def test_agent_config_round_trip_rebuilds_decision_model():
    agent = Agent(name="triage", model=Jev(api_key="k"), output_schema=Ticket)
    restored = Agent.from_dict(agent.to_dict())
    assert isinstance(restored.model, Jev)
    assert restored.model.id == "jev-latest"
