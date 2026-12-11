"""Unit tests for ``Agent(bounded_session_read=True)``.

A bounded agent reads only the most recent runs of its session when it starts a run, instead of every
run. These tests pin when that read is used and when it is not, that the prompt it produces is the one
a full read produces, and that what is derived from the whole run list (the run's index in the session,
the session metrics) stays right when the list is only the tail.
"""

from typing import Any, AsyncIterator, Iterator, List, Optional, Tuple

import pytest

from agno.agent._storage import bounded_runs_limit
from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb
from agno.metrics import RunMetrics
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.session import AgentSession
from agno.session._utils import BoundedRunsRead, resolve_run_index
from agno.tools import Toolkit, tool
from agno.tools.function import Function

USAGE = MessageMetrics(input_tokens=6, output_tokens=4, total_tokens=10)


class RecordingModel(Model):
    """Offline model that records the messages of every call and answers ``reply-<n>``, or the next scripted response."""

    def __init__(self, script: Optional[List[ModelResponse]] = None):
        super().__init__(id="test-model", name="test-model", provider="test")
        self.instructions = None
        self.script = script or []
        self.calls: List[List[Tuple[str, Any]]] = []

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

    def _next(self, **kwargs) -> ModelResponse:
        self.calls.append([(m.role, m.content) for m in kwargs["messages"]])
        if self.script:
            return self.script.pop(0)
        return ModelResponse(role="assistant", content=f"reply-{len(self.calls)}", response_usage=USAGE)

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(**kwargs)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(**kwargs)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next(**kwargs)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next(**kwargs)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


@tool(requires_confirmation=True)
def delete_file(path: str) -> str:
    """Delete a file."""
    return f"Deleted {path}"


def _agent(db, bounded: bool = True, model: Optional[RecordingModel] = None, **kwargs) -> Agent:
    kwargs.setdefault("add_history_to_context", True)
    kwargs.setdefault("num_history_runs", 3)
    return Agent(
        id="agent",
        model=model or RecordingModel(),
        db=db,
        bounded_session_read=bounded,
        telemetry=False,
        **kwargs,
    )


def _spy_get_session(db) -> List[Optional[int]]:
    """Wrap ``db.get_session``; the returned list collects the ``runs_limit`` of every read."""
    calls: List[Optional[int]] = []
    real = db.get_session

    def spy(*args, **kwargs):
        calls.append(kwargs.get("runs_limit"))
        return real(*args, **kwargs)

    db.get_session = spy
    return calls


def _seed(db, turns: int, session_id: str = "s") -> None:
    """``turns`` finished runs in the session, written the way a default agent writes them."""
    seeder = _agent(db, bounded=False)
    for i in range(turns):
        seeder.run(f"question-{i}", session_id=session_id)


def _spy_upsert_run(db) -> List[Optional[int]]:
    """Wrap ``db.upsert_run``; the returned list collects the ``run_index`` each write was given."""
    given: List[Optional[int]] = []
    real = db.upsert_run

    def spy(*args, **kwargs):
        given.append(kwargs.get("run_index"))
        return real(*args, **kwargs)

    db.upsert_run = spy
    return given


def _run_indexes(db, session_id: str = "s") -> List[Tuple[str, Optional[int]]]:
    rows, _ = db.get_runs(session_id=session_id, deserialize=False)
    return sorted(((r["run_id"], r["run_index"]) for r in rows), key=lambda r: (r[1] is None, r[1]))


@pytest.fixture
def db(tmp_path):
    return SqliteDb(db_file=str(tmp_path / "agent.db"))


# ---------------------------------------------------------------------------
# When the bounded read is used
# ---------------------------------------------------------------------------


def test_opted_in_agent_reads_only_the_history_window(db):
    _seed(db, 6)
    agent = _agent(db, num_history_runs=2)
    calls = _spy_get_session(db)

    agent.run("next", session_id="s")

    # One read, for exactly the history window
    assert calls == [2]


def test_default_agent_reads_every_run(db):
    _seed(db, 6)
    agent = _agent(db, bounded=False, num_history_runs=2)
    calls = _spy_get_session(db)

    agent.run("next", session_id="s")

    assert calls == [None]


def test_history_off_reads_one_run(db):
    _seed(db, 4)
    agent = _agent(db, add_history_to_context=False)
    calls = _spy_get_session(db)

    agent.run("next", session_id="s")

    assert calls == [1]


def test_call_site_history_override_decides_the_window(db):
    """add_history_to_context passed to run() is the one that counts, not the agent's own."""
    _seed(db, 4)
    agent = _agent(db, add_history_to_context=False, num_history_runs=2)
    calls = _spy_get_session(db)

    agent.run("next", session_id="s", add_history_to_context=True)

    assert calls == [2]


async def test_async_run_with_a_sync_db_reads_only_the_history_window(db):
    _seed(db, 6)
    agent = _agent(db, num_history_runs=2)
    calls = _spy_get_session(db)

    await agent.arun("next", session_id="s")

    assert calls == [2]


async def test_async_run_with_an_async_db_reads_only_the_history_window(tmp_path):
    pytest.importorskip("aiosqlite")
    from agno.db.sqlite import AsyncSqliteDb

    async_db = AsyncSqliteDb(db_file=str(tmp_path / "agent.db"))
    agent = _agent(async_db, num_history_runs=2)
    for i in range(5):
        await agent.arun(f"question-{i}", session_id="s")

    calls: List[Optional[int]] = []
    real = async_db.get_session

    async def spy(*args, **kwargs):
        calls.append(kwargs.get("runs_limit"))
        return await real(*args, **kwargs)

    async_db.get_session = spy
    await agent.arun("next", session_id="s")

    assert calls == [2]
    rows, _ = await async_db.get_runs(session_id="s", deserialize=False)
    assert sorted(r["run_index"] for r in rows) == list(range(6))


def test_streamed_run_reads_only_the_history_window(db):
    _seed(db, 5)
    agent = _agent(db, num_history_runs=2)
    calls = _spy_get_session(db)

    list(agent.run("next", session_id="s", stream=True))

    assert calls == [2]


# ---------------------------------------------------------------------------
# When it is not: the whole session is read
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"cache_session": True}, id="cache_session"),
        pytest.param({"read_chat_history": True}, id="read_chat_history"),
        pytest.param({"search_chat_history": True}, id="search_chat_history"),
        pytest.param({"read_tool_call_history": True}, id="read_tool_call_history"),
        pytest.param({"enable_session_summaries": True}, id="enable_session_summaries"),
        pytest.param({"compaction": True}, id="compaction"),
        pytest.param({"num_history_runs": None, "num_history_messages": 4}, id="num_history_messages"),
        pytest.param({"team_id": "team"}, id="team_member"),
        pytest.param({"workflow_id": "workflow"}, id="workflow_step"),
    ],
)
def test_features_that_walk_the_whole_session_read_it_in_full(db, overrides):
    # A team or workflow sets these on its members; they are not constructor arguments
    attributes = {k: overrides[k] for k in ("team_id", "workflow_id") if k in overrides}
    agent = _agent(db, **{k: v for k, v in overrides.items() if k not in attributes})
    for name, value in attributes.items():
        setattr(agent, name, value)

    assert bounded_runs_limit(agent) is None


def describe_images(images: Optional[list] = None) -> str:
    """A tool whose entrypoint takes the run's images, which agno collects from every run of the session."""
    return f"{len(images or [])} images"


async def adescribe_videos(videos: Optional[list] = None) -> str:
    """The async variant of a tool that takes the run's videos."""
    return f"{len(videos or [])} videos"


def plain_tool(path: str) -> str:
    """A tool that takes no media."""
    return path


def test_tools_that_take_no_media_do_not_block_the_bounded_read(db):
    toolkit = Toolkit(name="plain", tools=[plain_tool])
    agent = _agent(db, tools=[plain_tool, toolkit, Function(name="f", entrypoint=plain_tool), {"type": "builtin"}])

    assert bounded_runs_limit(agent) == 3


@pytest.mark.parametrize(
    "make_tools",
    [
        pytest.param(lambda: [describe_images], id="callable"),
        pytest.param(lambda: [Function(name="describe", entrypoint=describe_images)], id="function"),
        pytest.param(lambda: [Toolkit(name="vision", tools=[describe_images])], id="toolkit"),
        pytest.param(lambda: [Toolkit(name="vision", async_tools=[(adescribe_videos, "videos")])], id="async_toolkit"),
        pytest.param(lambda: [plain_tool, Toolkit(name="vision", tools=[describe_images])], id="among_other_tools"),
    ],
)
def test_a_tool_that_takes_media_reads_the_whole_session(db, make_tools):
    """Media for a tool is collected from every run of the session; the tail would silently shrink it."""
    agent = _agent(db, tools=make_tools())

    assert bounded_runs_limit(agent) is None


def test_tools_from_a_factory_read_the_whole_session(db):
    """A factory is resolved after the session is read, so what it returns cannot be checked first."""
    agent = _agent(db, tools=lambda run_context: [plain_tool])

    assert bounded_runs_limit(agent) is None


def test_a_media_tool_agent_reads_the_whole_session_end_to_end(db):
    _seed(db, 4)
    agent = _agent(db, tools=[describe_images], num_history_runs=2)
    calls = _spy_get_session(db)

    agent.run("next", session_id="s")

    assert calls == [None]


def test_session_summary_manager_reads_the_whole_session(db):
    from agno.session.summary import SessionSummaryManager

    agent = _agent(db, session_summary_manager=SessionSummaryManager(model=RecordingModel()))

    assert bounded_runs_limit(agent) is None


def test_bounded_limit_needs_the_opt_in(db):
    assert bounded_runs_limit(_agent(db)) == 3
    assert bounded_runs_limit(_agent(db, bounded=False)) is None


def test_num_history_messages_is_fine_when_history_is_off(db):
    agent = _agent(db, add_history_to_context=False, num_history_runs=None, num_history_messages=4)

    assert bounded_runs_limit(agent) == 1
    assert bounded_runs_limit(agent, add_history_to_context=True) is None


@pytest.mark.parametrize(
    "make_db",
    [
        pytest.param(lambda tmp_path: InMemoryDb(), id="in_memory"),
        pytest.param(lambda tmp_path: __import__("agno.db.json", fromlist=["JsonDb"]).JsonDb(str(tmp_path)), id="json"),
    ],
)
def test_adapters_that_do_not_number_runs_are_read_in_full(tmp_path, make_db):
    agent = _agent(make_db(tmp_path))

    assert bounded_runs_limit(agent) is None


def test_agent_without_a_db_is_unaffected():
    agent = Agent(model=RecordingModel(), bounded_session_read=True, telemetry=False)

    assert bounded_runs_limit(agent) is None
    assert agent.run("hello").content == "reply-1"


def test_in_memory_db_runs_are_read_in_full_end_to_end():
    db = InMemoryDb()
    agent = _agent(db)
    agent.run("one", session_id="s")
    calls = _spy_get_session(db)

    agent.run("two", session_id="s")

    assert calls == [None]


@pytest.mark.parametrize("status", [RunStatus.running, RunStatus.pending])
def test_a_run_still_in_flight_in_the_tail_reads_the_whole_session(db, status):
    """A pending or running row is one that this turn may save again, with metrics the stored total counted."""
    _seed(db, 3)
    db.upsert_run(
        RunOutput(run_id="in-flight", agent_id="agent", session_id="s", status=status, metrics=RunMetrics()),
        session_id="s",
    )
    agent = _agent(db)
    calls = _spy_get_session(db)

    agent.run("next", session_id="s")

    assert calls == [3, None]


def test_session_without_stored_metrics_reads_the_whole_session(db):
    """A session with runs but no stored metrics would have its totals restart from the tail."""
    session = AgentSession(session_id="s", agent_id="agent", session_data={})
    run = RunOutput(run_id="r0", agent_id="agent", session_id="s", status=RunStatus.completed)
    session.upsert_run(run)
    db.upsert_session(session)
    db.upsert_run(run, session_id="s", run_index=0)
    agent = _agent(db)
    calls = _spy_get_session(db)

    agent.run("next", session_id="s")

    assert calls == [3, None]


def test_read_of_a_session_that_does_not_exist_is_not_a_problem(db):
    agent = _agent(db)

    first = agent.run("hello", session_id="new")

    assert first.status == RunStatus.completed
    assert _run_indexes(db, "new") == [(first.run_id, 0)]


# ---------------------------------------------------------------------------
# Continuations and forks read the whole session
# ---------------------------------------------------------------------------


DELETE_A = ModelResponse(
    role="assistant",
    tool_calls=[
        {"id": "call-1", "type": "function", "function": {"name": "delete_file", "arguments": '{"path": "a"}'}}
    ],
    response_usage=USAGE,
)
DONE = ModelResponse(role="assistant", content="done", response_usage=USAGE)


def _paused_agent(db, script: Optional[List[ModelResponse]] = None, **kwargs) -> Agent:
    """An agent whose first run pauses on a tool that needs confirmation."""
    model = RecordingModel(script or [DELETE_A, DONE])
    return _agent(db, model=model, tools=[delete_file], **kwargs)


def test_continue_run_reads_the_whole_session(db):
    agent = _paused_agent(db)
    paused = agent.run("delete a", session_id="s")
    assert paused.is_paused
    for requirement in paused.active_requirements:
        requirement.confirm()
    calls = _spy_get_session(db)

    done = agent.continue_run(run_response=paused, session_id="s")

    assert done.status == RunStatus.completed
    assert calls
    assert all(limit is None for limit in calls)


async def test_acontinue_run_reads_the_whole_session(db):
    agent = _paused_agent(db)
    paused = await agent.arun("delete a", session_id="s")
    assert paused.is_paused
    for requirement in paused.active_requirements:
        requirement.confirm()
    calls = _spy_get_session(db)

    done = await agent.acontinue_run(run_response=paused, session_id="s")

    assert done.status == RunStatus.completed
    assert calls
    assert all(limit is None for limit in calls)


def test_continue_run_by_run_id_finds_a_paused_run_behind_later_runs(db):
    """The bounded window drops paused runs and holds only the newest; a continue must still find its run."""
    plain = ModelResponse(role="assistant", content="plain", response_usage=USAGE)
    agent = _paused_agent(db, [DELETE_A, plain, plain, plain, plain, DONE], num_history_runs=2)
    paused = agent.run("delete a", session_id="s")
    assert paused.is_paused
    for i in range(4):
        agent.run(f"question-{i}", session_id="s")
    for requirement in paused.active_requirements:
        requirement.confirm()

    done = agent.continue_run(run_id=paused.run_id, session_id="s", requirements=paused.requirements)

    assert done.run_id == paused.run_id
    assert done.status == RunStatus.completed


def test_fork_session_copies_every_run_of_the_source(db):
    _seed(db, 5)
    agent = _agent(db, num_history_runs=2)
    calls = _spy_get_session(db)

    forked_id = agent.fork_session(source_session_id="s")

    assert calls
    assert all(limit is None for limit in calls)
    rows, total = db.get_runs(session_id=forked_id, deserialize=False)
    assert total == 5
    assert sorted(r["run_index"] for r in rows) == list(range(5))


# ---------------------------------------------------------------------------
# The prompt, the run index and the session metrics match a full read
# ---------------------------------------------------------------------------


def _twin_dbs(tmp_path, turns: int, between=None) -> Tuple[SqliteDb, SqliteDb]:
    """Two databases holding the same session, one for the full agent and one for the bounded agent."""
    dbs = []
    for name in ("full", "bounded"):
        twin = SqliteDb(db_file=str(tmp_path / f"{name}.db"))
        _seed(twin, turns)
        if between is not None:
            between(twin)
        dbs.append(twin)
    return dbs[0], dbs[1]


def _add_failed_run(db) -> None:
    """An errored run and a member sub-run after the last answered turn: history skips both."""
    for run_id, status, parent in (("errored", RunStatus.error, None), ("member", RunStatus.completed, "parent")):
        run = RunOutput(
            run_id=run_id,
            agent_id="agent",
            session_id="s",
            status=status,
            parent_run_id=parent,
            metrics=RunMetrics(input_tokens=1, output_tokens=1, total_tokens=2),
        )
        db.upsert_run(run, session_id="s")


@pytest.mark.parametrize("with_skipped_runs", [False, True])
@pytest.mark.parametrize("num_history_runs", [1, 2, 3, 7])
def test_prompt_is_the_one_a_full_read_builds(tmp_path, num_history_runs, with_skipped_runs):
    full_db, bounded_db = _twin_dbs(tmp_path, 6, between=_add_failed_run if with_skipped_runs else None)
    full_model, bounded_model = RecordingModel(), RecordingModel()
    full = _agent(full_db, bounded=False, model=full_model, num_history_runs=num_history_runs)
    bounded = _agent(bounded_db, model=bounded_model, num_history_runs=num_history_runs)

    full.run("next", session_id="s")
    bounded.run("next", session_id="s")

    assert bounded_model.calls[-1] == full_model.calls[-1]
    history = [content for role, content in bounded_model.calls[-1] if role == "user"]
    assert history == [f"question-{i}" for i in range(6)][-num_history_runs:] + ["next"]


async def test_async_prompt_is_the_one_a_full_read_builds(tmp_path):
    full_db, bounded_db = _twin_dbs(tmp_path, 6)
    full_model, bounded_model = RecordingModel(), RecordingModel()
    full = _agent(full_db, bounded=False, model=full_model, num_history_runs=2)
    bounded = _agent(bounded_db, model=bounded_model, num_history_runs=2)

    await full.arun("next", session_id="s")
    await bounded.arun("next", session_id="s")

    assert bounded_model.calls[-1] == full_model.calls[-1]


def _add_runs_of_another_agent(db) -> None:
    other = Agent(id="other", model=RecordingModel(), db=db, add_history_to_context=True, telemetry=False)
    other.run("other-question-0", session_id="s")
    other.run("other-question-1", session_id="s")


@pytest.mark.parametrize("num_history_runs", [1, 2, 3])
def test_runs_of_another_agent_in_the_session_give_the_prompt_a_full_read_builds(tmp_path, num_history_runs):
    """Whatever history a full read builds when another agent's runs sit in the session, a bounded read builds too."""
    full_db, bounded_db = _twin_dbs(tmp_path, 4, between=_add_runs_of_another_agent)
    full_model, bounded_model = RecordingModel(), RecordingModel()
    full = _agent(full_db, bounded=False, model=full_model, num_history_runs=num_history_runs)
    bounded = _agent(bounded_db, model=bounded_model, num_history_runs=num_history_runs)

    full.run("next", session_id="s")
    bounded.run("next", session_id="s")

    assert bounded_model.calls[-1] == full_model.calls[-1]
    assert len(bounded_model.calls[-1]) > 1  # there is a history to compare


def test_new_run_gets_the_next_index_of_the_session(db):
    _seed(db, 6)
    agent = _agent(db, num_history_runs=2)
    given = _spy_upsert_run(db)

    run = agent.run("next", session_id="s")

    # The tail's position says nothing of the run's index, so the agent leaves the numbering to the database
    assert given == [None]
    indexes = _run_indexes(db)
    assert [index for _, index in indexes] == list(range(7))
    assert indexes[-1] == (run.run_id, 6)


def test_new_run_gets_the_next_index_when_the_indexes_have_a_gap(db):
    """Run indexes 0, 1, 2 and 10: the tail of the session says nothing of where the next run goes."""
    session = AgentSession(session_id="s", agent_id="agent", session_data={"session_metrics": {}})
    db.upsert_session(session)
    for run_id, index in (("r0", 0), ("r1", 1), ("r2", 2), ("r10", 10)):
        db.upsert_run(
            RunOutput(run_id=run_id, agent_id="agent", session_id="s", status=RunStatus.completed),
            session_id="s",
            run_index=index,
        )
    agent = _agent(db, num_history_runs=2)

    run = agent.run("next", session_id="s")

    assert _run_indexes(db) == [("r0", 0), ("r1", 1), ("r2", 2), ("r10", 10), (run.run_id, 11)]


async def test_async_new_run_gets_the_next_index_when_the_indexes_have_a_gap(db):
    session = AgentSession(session_id="s", agent_id="agent", session_data={"session_metrics": {}})
    db.upsert_session(session)
    for run_id, index in (("r0", 0), ("r5", 5)):
        db.upsert_run(
            RunOutput(run_id=run_id, agent_id="agent", session_id="s", status=RunStatus.completed),
            session_id="s",
            run_index=index,
        )
    agent = _agent(db, num_history_runs=1)

    run = await agent.arun("next", session_id="s")

    assert _run_indexes(db) == [("r0", 0), ("r5", 5), (run.run_id, 6)]


def test_session_metrics_count_every_run_not_just_the_tail(tmp_path):
    full_db, bounded_db = _twin_dbs(tmp_path, 6)
    full = _agent(full_db, bounded=False, num_history_runs=2)
    bounded = _agent(bounded_db, num_history_runs=2)

    full.run("next", session_id="s")
    bounded.run("next", session_id="s")

    full_metrics = full_db.get_session("s").session_data["session_metrics"]
    bounded_metrics = bounded_db.get_session("s").session_data["session_metrics"]
    assert full_metrics["total_tokens"] == 70
    assert bounded_metrics == full_metrics


def test_session_metrics_survive_several_bounded_turns(db):
    agent = _agent(db, num_history_runs=1)

    for i in range(5):
        agent.run(f"question-{i}", session_id="s")

    assert db.get_session("s").session_data["session_metrics"]["total_tokens"] == 50


def test_checkpointed_run_is_counted_once_in_the_session_metrics(db):
    """checkpoint="tool-batch" saves the same run more than once during a turn, on a bounded read of a long session."""
    _seed(db, 3)
    agent = _paused_agent(db, num_history_runs=1)
    agent.checkpoint = "tool-batch"
    calls = _spy_get_session(db)
    writes = _spy_upsert_run(db)

    agent.run("delete a", session_id="s")

    assert calls == [1]  # the bounded path, with two of the three older runs outside the read
    assert len(writes) > 1
    totals = db.get_session("s").session_data["session_metrics"]["total_tokens"]
    stored_runs, count = db.get_runs(session_id="s", deserialize=False)
    assert count == 4
    assert totals == sum(r["run_data"]["metrics"]["total_tokens"] for r in stored_runs)


def test_session_metrics_carry_the_stored_total_forward_until_a_full_read_corrects_it(db):
    """A bounded turn adds to the stored total; only a turn that reads every run recomputes it."""
    _seed(db, 3)
    stored = db.get_session("s")
    assert stored.session_data["session_metrics"]["total_tokens"] == 30
    # The stored total drifts from its runs (a concurrent turn, a deleted run, a patched transition)
    stored.session_data["session_metrics"]["total_tokens"] = 1000
    db.upsert_session(stored)

    _agent(db, num_history_runs=1).run("bounded", session_id="s")

    assert db.get_session("s").session_data["session_metrics"]["total_tokens"] == 1010

    _agent(db, bounded=False, num_history_runs=1).run("full", session_id="s")

    assert db.get_session("s").session_data["session_metrics"]["total_tokens"] == 50


# ---------------------------------------------------------------------------
# The mark on the session
# ---------------------------------------------------------------------------


def test_resolve_run_index_defers_to_the_database_for_a_bounded_session():
    session = AgentSession(session_id="s")
    run = RunOutput(run_id="r1")
    session.upsert_run(run)
    assert resolve_run_index(session, run) == 0

    session._bounded_read = BoundedRunsRead()

    assert resolve_run_index(session, run) is None


def test_bounded_mark_is_not_serialized_or_part_of_the_session_identity():
    from copy import copy, deepcopy
    from dataclasses import fields

    session = AgentSession(session_id="s")
    session._bounded_read = BoundedRunsRead(loaded_run_ids=frozenset({"r1"}), session_metrics={"total_tokens": 3})

    assert "_bounded_read" not in {f.name for f in fields(session)}
    assert "_bounded_read" not in session.to_dict()
    assert AgentSession.from_dict(session.to_dict())._bounded_read is None  # type: ignore[union-attr]
    assert copy(session)._bounded_read is session._bounded_read
    assert deepcopy(session)._bounded_read == session._bounded_read
    assert AgentSession(session_id="s") == session


def test_a_bounded_read_marks_the_session_with_what_was_read(db):
    from agno.agent._storage import read_or_create_session

    _seed(db, 4)
    agent = _agent(db)

    bounded = read_or_create_session(agent, session_id="s", runs_limit=2)
    full = read_or_create_session(agent, session_id="s")

    assert [r.run_id for r in bounded.runs] == [r.run_id for r in full.runs][-2:]
    assert bounded._bounded_read == BoundedRunsRead(
        loaded_run_ids=frozenset(r.run_id for r in bounded.runs),
        session_metrics=full.session_data["session_metrics"],
    )
    assert full._bounded_read is None


def test_agent_setting_round_trips_through_config(db):
    agent = _agent(db)

    assert agent.to_dict()["bounded_session_read"] is True
    assert "bounded_session_read" not in _agent(db, bounded=False).to_dict()
    config = agent.to_dict()
    config.pop("model")
    assert Agent.from_dict(config).bounded_session_read is True


# ---------------------------------------------------------------------------
# Which adapters number their own runs
# ---------------------------------------------------------------------------


def test_adapter_capability_is_declared_on_the_adapters_that_number_runs():
    declared = []
    for module, name in [
        ("agno.db.sqlite", "SqliteDb"),
        ("agno.db.sqlite", "AsyncSqliteDb"),
        ("agno.db.postgres", "PostgresDb"),
        ("agno.db.postgres", "AsyncPostgresDb"),
        ("agno.db.mysql", "MySQLDb"),
        ("agno.db.mysql", "AsyncMySQLDb"),
        ("agno.db.singlestore", "SingleStoreDb"),
    ]:
        try:
            cls = getattr(__import__(module, fromlist=[name]), name)
        except ImportError:
            continue
        declared.append(name)
        assert cls.assigns_run_index is True, name
    assert {"SqliteDb"} <= set(declared)

    from agno.db.base import AsyncBaseDb, BaseDb

    assert BaseDb.assigns_run_index is False
    assert AsyncBaseDb.assigns_run_index is False
    assert InMemoryDb.assigns_run_index is False
