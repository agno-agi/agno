"""Unit tests for the session read at the start of a run: it loads only the history window when nothing needs more."""

from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Union

import pytest

from agno.agent.agent import Agent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.tools import tool

USAGE = MessageMetrics(input_tokens=6, output_tokens=4, total_tokens=10)
PRIOR_RUNS = 5


class RecordingModel(Model):
    """Offline model: answers every call with a fixed reply and records the messages it was sent."""

    def __init__(self, responses: Optional[List[Union[ModelResponse, Exception]]] = None):
        super().__init__(id="test-model", name="test-model", provider="test")
        self.instructions = None
        self._responses = responses or []
        self.sent: List[List[Any]] = []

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

    def _next(self, kwargs: Dict[str, Any]) -> ModelResponse:
        self.sent.append(list(kwargs.get("messages") or []))
        if self._responses:
            response = self._responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response
        return ModelResponse(role="assistant", content="ok", response_usage=USAGE)

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(kwargs)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(kwargs)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next(kwargs)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next(kwargs)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


@tool(requires_confirmation=True)
def delete_file(path: str) -> str:
    """Delete a file."""
    return f"Deleted {path}"


def _spy_get_session(db: Any) -> List[Optional[int]]:
    """Record the runs_limit of every db.get_session call."""
    calls: List[Optional[int]] = []
    original = db.get_session

    if isinstance(db, AsyncSqliteDb):

        async def aspy(*args, **kwargs):
            calls.append(kwargs.get("runs_limit"))
            return await original(*args, **kwargs)

        db.get_session = aspy
    else:

        def spy(*args, **kwargs):
            calls.append(kwargs.get("runs_limit"))
            return original(*args, **kwargs)

        db.get_session = spy
    return calls


def _agent(tmp_path, async_db: bool, **kwargs) -> Agent:
    db_file = str(tmp_path / "agent.db")
    return Agent(
        model=kwargs.pop("model", None) or RecordingModel(),
        db=AsyncSqliteDb(db_file=db_file) if async_db else SqliteDb(db_file=db_file),
        add_history_to_context=kwargs.pop("add_history_to_context", True),
        telemetry=False,
        **kwargs,
    )


async def _run(agent: Agent, async_db: bool, message: str, stream: bool = False, **kwargs):
    if async_db:
        if stream:
            async for _ in agent.arun(message, session_id="s", stream=True, **kwargs):
                pass
            return None
        return await agent.arun(message, session_id="s", **kwargs)
    if stream:
        for _ in agent.run(message, session_id="s", stream=True, **kwargs):
            pass
        return None
    return agent.run(message, session_id="s", **kwargs)


async def _seed(agent: Agent, async_db: bool, count: int = PRIOR_RUNS) -> None:
    for i in range(count):
        await _run(agent, async_db, f"question {i}")


async def _stored_session(agent: Agent, async_db: bool):
    return await agent.aget_session("s") if async_db else agent.get_session("s")


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("async_db", [False, True])
async def test_run_reads_only_the_history_window(tmp_path, async_db, stream):
    """A run on a session with many stored runs reads only the last num_history_runs of them."""
    agent = _agent(tmp_path, async_db, num_history_runs=2)
    await _seed(agent, async_db)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question", stream=stream)

    assert calls, "the run did not read the session"
    assert calls[0] == 2
    assert None not in calls, f"the run also full-loaded the session: {calls}"


@pytest.mark.parametrize("async_db", [False, True])
async def test_run_with_history_off_still_reads_a_bounded_window(tmp_path, async_db):
    """With history off the run still reads only the default window, not every stored run."""
    agent = _agent(tmp_path, async_db, add_history_to_context=False)
    await _seed(agent, async_db)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question")

    assert calls and calls[0] == 3
    assert None not in calls, f"the run also full-loaded the session: {calls}"


FULL_LOAD_OPTIONS = {
    "cache_session": {"cache_session": True},
    "num_history_messages": {"num_history_messages": 4},
    "compaction": {"compaction": True},
    "session_summaries": {"enable_session_summaries": True},
    "read_chat_history": {"read_chat_history": True},
    "read_tool_call_history": {"read_tool_call_history": True},
}


@pytest.mark.parametrize("option", list(FULL_LOAD_OPTIONS))
@pytest.mark.parametrize("async_db", [False, True])
async def test_run_full_loads_when_a_feature_reads_the_whole_history(tmp_path, async_db, option):
    """Each feature that reads past the history window keeps the full session read."""
    if async_db and option == "compaction":
        pytest.skip("AsyncSqliteDb cannot store compaction records, so compaction is turned off")
    agent = _agent(tmp_path, async_db, **FULL_LOAD_OPTIONS[option])
    await _seed(agent, async_db, count=2)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question")

    assert all(limit is None for limit in calls), f"{option} read a bounded session: {calls}"


@pytest.mark.parametrize("async_db", [False, True])
async def test_search_past_sessions_keeps_the_bounded_read(tmp_path, async_db):
    """search_past_sessions reads other sessions from the database, so the current one stays bounded."""
    agent = _agent(tmp_path, async_db, num_history_runs=2, search_past_sessions=True)
    await _seed(agent, async_db)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question")

    assert calls and calls[0] == 2
    assert None not in calls, f"the run also full-loaded the session: {calls}"


@pytest.mark.parametrize("async_db", [False, True])
async def test_continue_run_full_loads_the_session(tmp_path, async_db):
    """Continuing a paused run reads the whole session, so the paused run is found."""
    model = RecordingModel(
        [
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-1",
                        "type": "function",
                        "function": {"name": "delete_file", "arguments": '{"path": "a"}'},
                    }
                ],
                response_usage=USAGE,
            )
        ]
    )
    agent = _agent(tmp_path, async_db, model=model, tools=[delete_file], num_history_runs=1)
    paused = await _run(agent, async_db, "delete a")
    model._responses.clear()
    await _seed(agent, async_db, count=2)

    for requirement in paused.active_requirements:
        requirement.confirm()
    calls = _spy_get_session(agent.db)
    if async_db:
        result = await agent.acontinue_run(run_response=paused, session_id="s")
    else:
        result = agent.continue_run(run_response=paused, session_id="s")

    assert result.content == "ok"
    assert calls and all(limit is None for limit in calls), f"continue read a bounded session: {calls}"


@pytest.mark.parametrize("async_db", [False, True])
async def test_bounded_read_keeps_session_metrics_for_every_run(tmp_path, async_db):
    """Session metrics after a bounded read still count every stored run once, not only the loaded window."""
    agent = _agent(tmp_path, async_db, num_history_runs=1)
    await _seed(agent, async_db)

    await _run(agent, async_db, "next question")

    session = await _stored_session(agent, async_db)
    assert session.session_data["session_metrics"]["total_tokens"] == (PRIOR_RUNS + 1) * USAGE.total_tokens


@pytest.mark.parametrize("async_db", [False, True])
async def test_bounded_read_keeps_every_stored_run(tmp_path, async_db):
    """Saving a run on a bounded session neither drops nor reorders the runs it did not load."""
    agent = _agent(tmp_path, async_db, num_history_runs=1)
    await _seed(agent, async_db)

    await _run(agent, async_db, "next question")

    session = await _stored_session(agent, async_db)
    inputs = [run.input.input_content for run in session.runs]
    assert inputs == [f"question {i}" for i in range(PRIOR_RUNS)] + ["next question"]


@pytest.mark.parametrize("async_db", [False, True])
async def test_bounded_read_sends_the_same_history(tmp_path, async_db):
    """The model sees exactly the last num_history_runs exchanges, as it did with a full read."""
    model = RecordingModel()
    agent = _agent(tmp_path, async_db, model=model, num_history_runs=2)
    await _seed(agent, async_db)

    await _run(agent, async_db, "next question")

    user_messages = [m.content for m in model.sent[-1] if m.role == "user"]
    assert user_messages == ["question 3", "question 4", "next question"]


@pytest.mark.parametrize("async_db", [False, True])
async def test_retry_full_loads_the_session(tmp_path, async_db):
    """A retried run reads the whole session, so a failed attempt's saved run is not counted twice."""
    model = RecordingModel()
    agent = _agent(tmp_path, async_db, model=model, num_history_runs=1, retries=1, delay_between_retries=0)
    await _seed(agent, async_db)

    model._responses.append(RuntimeError("provider unavailable"))
    calls = _spy_get_session(agent.db)
    result = await _run(agent, async_db, "next question")

    assert result.content == "ok"
    assert calls[0] == 1
    assert None in calls[1:], f"the retry read a bounded session: {calls}"
    session = await _stored_session(agent, async_db)
    assert session.session_data["session_metrics"]["total_tokens"] == (PRIOR_RUNS + 1) * USAGE.total_tokens


@pytest.mark.parametrize("async_db", [False, True])
async def test_session_without_stored_metrics_full_loads_once(tmp_path, async_db):
    """A stored session with runs but no session metrics is read again in full, so its totals cover every run."""
    agent = _agent(tmp_path, async_db, num_history_runs=1)
    await _seed(agent, async_db)
    session = await _stored_session(agent, async_db)
    session.session_data.pop("session_metrics")
    if async_db:
        await agent.db.upsert_session(session)
    else:
        agent.db.upsert_session(session)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question")

    assert calls[:2] == [1, None], f"the run did not fall back to a full read: {calls}"
    session = await _stored_session(agent, async_db)
    assert session.session_data["session_metrics"]["total_tokens"] == (PRIOR_RUNS + 1) * USAGE.total_tokens

    calls.clear()
    await _run(agent, async_db, "another question")
    assert calls == [1], f"the next run did not read a bounded session: {calls}"


@pytest.mark.parametrize("hook_kind", ["pre_hooks", "post_hooks"])
@pytest.mark.parametrize("async_db", [False, True])
async def test_hook_that_takes_the_session_sees_every_run(tmp_path, async_db, hook_kind):
    """A pre-hook or post-hook passed the session sees every stored run, not only the history window."""
    seen: List[int] = []

    def count_runs(session):
        seen.append(len(session.runs or []))

    agent = _agent(tmp_path, async_db, num_history_runs=1, **{hook_kind: [count_runs]})
    await _seed(agent, async_db, count=4)

    # Both hooks run before the current run is added to the session
    assert seen == [0, 1, 2, 3]


@pytest.mark.parametrize("async_db", [False, True])
async def test_hook_with_kwargs_full_loads_the_session(tmp_path, async_db):
    """A hook taking **kwargs is passed the session too, so the run reads it in full."""

    def log_everything(**kwargs):
        pass

    agent = _agent(tmp_path, async_db, num_history_runs=1, pre_hooks=[log_everything])
    await _seed(agent, async_db, count=2)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question")

    assert calls and all(limit is None for limit in calls), f"a **kwargs hook read a bounded session: {calls}"


@pytest.mark.parametrize("async_db", [False, True])
async def test_hook_without_the_session_keeps_the_bounded_read(tmp_path, async_db):
    """A hook that does not take the session leaves the read bounded."""

    def check_input(run_input):
        pass

    agent = _agent(tmp_path, async_db, num_history_runs=1, pre_hooks=[check_input], post_hooks=[check_input])
    await _seed(agent, async_db, count=2)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question")

    assert calls and calls[0] == 1
    assert None not in calls, f"the run also full-loaded the session: {calls}"


@pytest.mark.parametrize("async_db", [False, True])
async def test_runs_that_have_not_ended_widen_the_bounded_read(tmp_path, async_db):
    """The current run stored as pending first, as a background run is, takes no place in the history window."""
    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus

    model = RecordingModel()
    agent = _agent(tmp_path, async_db, model=model, num_history_runs=1)
    await _seed(agent, async_db, count=2)
    pending = RunOutput(run_id="still-pending", agent_id=agent.id, session_id="s", status=RunStatus.pending)
    if async_db:
        await agent.db.upsert_run(pending, session_id="s", user_id=None)
    else:
        agent.db.upsert_run(pending, session_id="s", user_id=None)

    calls = _spy_get_session(agent.db)
    await _run(agent, async_db, "next question", run_id="still-pending")

    assert calls[:2] == [1, 2], f"the read was not widened past the pending run: {calls}"
    user_messages = [m.content for m in model.sent[-1] if m.role == "user"]
    assert user_messages == ["question 1", "next question"]
