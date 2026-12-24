"""Regression tests for run status when output_schema parsing fails."""

from typing import Any

from pydantic import BaseModel

from agno.agent import Agent
from agno.db.base import AsyncBaseDb
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.run.agent import RunCompletedEvent, RunErrorEvent, RunOutput
from agno.run.base import RunStatus


class Answer(BaseModel):
    total: float
    currency: str


class _StaticModel(Model):
    """Minimal deterministic model returning fixed content."""

    def __init__(self, content: str) -> None:
        super().__init__(id="static", name="static", provider="test")
        self._content = content
        self.calls = 0

    def __deepcopy__(self, memo: dict) -> "_StaticModel":
        return _StaticModel(self._content)

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self.calls += 1
        return ModelResponse(content=self._content)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self.calls += 1
        return ModelResponse(content=self._content)

    def invoke_stream(self, *args: Any, **kwargs: Any):
        self.calls += 1
        yield ModelResponse(content=self._content)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any):
        self.calls += 1
        yield ModelResponse(content=self._content)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


class _FakeAsyncDb(AsyncBaseDb):
    """Minimal async DB stub to verify acleanup_and_store is used on async paths."""

    def __init__(self) -> None:
        super().__init__(session_table="sessions")
        self.upserted_sessions: list[Any] = []

    async def get_session(self, *args: Any, **kwargs: Any):
        return None

    async def upsert_session(self, session: Any, *args: Any, **kwargs: Any):
        self.upserted_sessions.append(session)
        return session

    def __getattr__(self, name: str):
        async def _noop(*args: Any, **kwargs: Any):
            return None

        return _noop


_FakeAsyncDb.__abstractmethods__ = frozenset()


def test_sync_unparseable_output_schema_marks_error() -> None:
    agent = Agent(
        model=_StaticModel("Sorry, couldn't format that as JSON."),
        output_schema=Answer,
        telemetry=False,
    )
    run = agent.run("What is the total?")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    assert run.content == "Sorry, couldn't format that as JSON."


async def test_async_unparseable_output_schema_persists_with_async_db() -> None:
    model = _StaticModel("not json")
    db = _FakeAsyncDb()
    agent = Agent(
        model=model,
        output_schema=Answer,
        db=db,
        retries=1,
        delay_between_retries=0,
        telemetry=False,
    )
    run = await agent.arun("What is the total?", session_id="async-session-1")

    assert run.status == RunStatus.error
    assert run.content_type == "str"
    # Should persist via acleanup_and_store once instead of raising ValueError and retrying
    assert model.calls == 1
    assert len(db.upserted_sessions) == 1
    assert db.upserted_sessions[0].runs[0].status == RunStatus.error


def test_sync_stream_unparseable_output_schema_emits_error() -> None:
    agent = Agent(
        model=_StaticModel("not json"),
        output_schema=Answer,
        telemetry=False,
    )
    items = list(agent.run("What is the total?", stream=True, stream_events=True, yield_run_output=True))

    error_events = [item for item in items if isinstance(item, RunErrorEvent)]
    completed_events = [item for item in items if isinstance(item, RunCompletedEvent)]
    outputs = [item for item in items if isinstance(item, RunOutput)]

    assert len(error_events) == 1
    assert completed_events == []
    assert len(outputs) == 1
    assert outputs[0].status == RunStatus.error
    assert outputs[0].content_type == "str"


async def test_async_stream_unparseable_output_schema_emits_error_and_persists() -> None:
    db = _FakeAsyncDb()
    agent = Agent(
        model=_StaticModel("not json"),
        output_schema=Answer,
        db=db,
        telemetry=False,
    )
    items = [
        item
        async for item in agent.arun(
            "What is the total?",
            session_id="async-stream-1",
            stream=True,
            stream_events=True,
            yield_run_output=True,
        )
    ]

    error_events = [item for item in items if isinstance(item, RunErrorEvent)]
    completed_events = [item for item in items if isinstance(item, RunCompletedEvent)]
    outputs = [item for item in items if isinstance(item, RunOutput)]

    assert len(error_events) == 1
    assert completed_events == []
    assert len(outputs) == 1
    assert outputs[0].status == RunStatus.error
    assert outputs[0].content_type == "str"
    assert len(db.upserted_sessions) == 1


def test_dict_output_schema_unparseable_and_parse_response_false() -> None:
    dict_schema = {"type": "object", "properties": {"total": {"type": "number"}}}

    failing_agent = Agent(model=_StaticModel("not json"), output_schema=dict_schema, telemetry=False)
    failed_run = failing_agent.run("What is the total?")
    assert failed_run.status == RunStatus.error

    raw_agent = Agent(
        model=_StaticModel("plain text answer"),
        output_schema=dict_schema,
        parse_response=False,
        telemetry=False,
    )
    raw_run = raw_agent.run("What is the total?")
    assert raw_run.status == RunStatus.completed
    assert raw_run.content == "plain text answer"
    assert raw_run.content_type == "str"


def test_pydantic_parse_response_false_sync_and_parser_model_stream() -> None:
    sync_agent = Agent(
        model=_StaticModel("plain text answer"),
        output_schema=Answer,
        parse_response=False,
        telemetry=False,
    )
    sync_run = sync_agent.run("What is the total?")
    assert sync_run.status == RunStatus.completed
    assert sync_run.content_type == "str"

    stream_agent = Agent(
        model=_StaticModel("plain text answer"),
        parser_model=_StaticModel("plain text answer"),
        output_schema=Answer,
        parse_response=False,
        telemetry=False,
    )
    items = list(stream_agent.run("What is the total?", stream=True, stream_events=True, yield_run_output=True))
    outputs = [item for item in items if isinstance(item, RunOutput)]
    assert len(outputs) == 1
    assert outputs[0].status == RunStatus.completed
    assert outputs[0].content_type == "str"


def test_valid_output_schema_happy_path_sync_and_stream() -> None:
    agent = Agent(
        model=_StaticModel('{"total": 42.0, "currency": "USD"}'),
        output_schema=Answer,
        telemetry=False,
    )

    sync_run = agent.run("What is the total?")
    assert sync_run.status == RunStatus.completed
    assert isinstance(sync_run.content, Answer)
    assert sync_run.content_type == "Answer"

    stream_items = list(agent.run("What is the total?", stream=True, stream_events=True, yield_run_output=True))
    completed_events = [item for item in stream_items if isinstance(item, RunCompletedEvent)]
    outputs = [item for item in stream_items if isinstance(item, RunOutput)]
    assert len(completed_events) == 1
    assert len(outputs) == 1
    assert outputs[0].status == RunStatus.completed
    assert isinstance(outputs[0].content, Answer)
    assert outputs[0].content_type == "Answer"


def _make_paused_run(run_id: str, session_id: str) -> RunOutput:
    return RunOutput(
        run_id=run_id,
        session_id=session_id,
        status=RunStatus.paused,
        messages=[Message(role="user", content="What is the total?")],
    )


def test_continue_run_unparseable_output_schema_sync_and_stream() -> None:
    agent = Agent(model=_StaticModel("not json"), output_schema=Answer, telemetry=False)

    sync_run = agent.continue_run(run_response=_make_paused_run("r-sync", "s-sync"))
    assert sync_run.status == RunStatus.error
    assert sync_run.content_type == "str"

    stream_items = list(
        agent.continue_run(
            run_response=_make_paused_run("r-stream", "s-stream"),
            stream=True,
            stream_events=True,
            yield_run_output=True,
        )
    )
    assert [item for item in stream_items if isinstance(item, RunCompletedEvent)] == []
    assert len([item for item in stream_items if isinstance(item, RunErrorEvent)]) == 1
    outputs = [item for item in stream_items if isinstance(item, RunOutput)]
    assert len(outputs) == 1
    assert outputs[0].status == RunStatus.error
    assert outputs[0].content_type == "str"


async def test_acontinue_run_unparseable_output_schema_sync_and_stream() -> None:
    agent = Agent(model=_StaticModel("not json"), output_schema=Answer, telemetry=False)

    async_run = await agent.acontinue_run(run_response=_make_paused_run("r-async", "s-async"))
    assert async_run.status == RunStatus.error
    assert async_run.content_type == "str"

    stream_items = [
        item
        async for item in agent.acontinue_run(
            run_response=_make_paused_run("r-astream", "s-astream"),
            stream=True,
            stream_events=True,
            yield_run_output=True,
        )
    ]
    assert [item for item in stream_items if isinstance(item, RunCompletedEvent)] == []
    assert len([item for item in stream_items if isinstance(item, RunErrorEvent)]) == 1
    outputs = [item for item in stream_items if isinstance(item, RunOutput)]
    assert len(outputs) == 1
    assert outputs[0].status == RunStatus.error
    assert outputs[0].content_type == "str"
