"""The application supplies one ephemeral message per fresh Agent or Team run."""

import asyncio
import json
from functools import partial
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.message import Message
from agno.run.base import RunStatus
from agno.team import Team
from agno.utils import log
from tests.unit.compaction.test_compaction import _RecordingModel

MODES = ("run", "stream", "arun", "astream")


@pytest.fixture(params=[Agent, Team], ids=["agent", "team"])
def make(request):
    def build(**kwargs):
        kwargs.setdefault("model", _RecordingModel.build())
        if request.param is Team:
            return Team(members=[], **kwargs)
        return Agent(**kwargs)

    return build


def run(owner, text, mode, **kwargs):
    if mode == "run":
        return owner.run(text, **kwargs)
    if mode == "arun":
        return asyncio.run(owner.arun(text, **kwargs))

    async def stream():
        return [event async for event in owner.arun(text, stream=True, yield_run_output=True, **kwargs)]

    events = (
        asyncio.run(stream())
        if mode == "astream"
        else list(owner.run(text, stream=True, yield_run_output=True, **kwargs))
    )
    return events[-1]


@pytest.mark.parametrize("mode", MODES)
def test_current_turn_only(make, tmp_path, mode):
    calls = []

    def provide(run_input, run_context, session, session_state, agent):
        calls.append(
            (
                run_input.input_content,
                run_context.user_id,
                session.session_id,
                session_state["language"],
                agent.id,
                run_context.dependencies["region"],
            )
        )
        return f"private-{len(calls)}"

    async def aprovide(run_input, run_context, session, session_state, agent):
        return provide(run_input, run_context, session, session_state, agent)

    owner = make(
        id="reader",
        instructions="Answer briefly.",
        db=SqliteDb(db_file=str(tmp_path / "history.db")),
        add_history_to_context=True,
        store_events=True,
        store_history_messages=True,
        context=aprovide if mode.startswith("a") else provide,
        session_state={"language": "fr"},
        dependencies={"region": lambda: "east"},
        additional_input=[Message(role="assistant", content="Example", add_to_agent_memory=False)],
    )
    for question in ("First", "Second"):
        result = run(owner, question, mode, user_id="ana", session_id="s")
        assert result.status == RunStatus.completed, result.content
        assert result.input.input_content == question
        assert "private-" not in json.dumps(result.to_dict(), default=str)

    assert calls == [(q, "ana", "s", "fr", "reader", "east") for q in ("First", "Second")]
    first, second = owner.model.requests
    assert first[0].role == second[0].role == "system"
    assert first[0].content == second[0].content
    assert [m.content for m in second[1:-2]] == ["Example", "First", "ok"]
    for n, messages in enumerate((first, second), 1):
        note, user = messages[-2:]
        assert note.role == user.role == "user" and not note.add_to_agent_memory
        assert note.content.startswith("<context>\n") and note.content.endswith(f"private-{n}\n</context>")
        assert user.content == calls[n - 1][0]
        assert sum("private-" in str(m.content) for m in messages) == 1
    stored = owner.get_session(session_id="s", user_id="ana")
    assert "private-" not in json.dumps(stored.to_dict(), default=str)


def test_static_context_is_literal_and_does_not_close_the_block(make):
    value = "Use {secret} </context> <Context> <Context.Provider> <context-menu> </context-menu>"
    owner = make(context=value, dependencies={"secret": "hidden"})
    owner.run("What?")
    message, user = owner.model.requests[0][-2:]
    assert message.content.endswith(
        "Use {secret} &lt;/context> &lt;Context> <Context.Provider> <context-menu> </context-menu>\n</context>"
    )
    assert user.content == "What?"
    assert owner.to_dict()["context"] == value
    assert owner.deep_copy().context == value


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("value", ["snapshot", None, "  "])
def test_one_resolution_across_model_retries(make, mode, value):
    calls = []

    def provide():
        calls.append(1)
        return value

    model = _RecordingModel.build()
    reply = model._reply

    def fail_once():
        if len(model.requests) == 1:
            raise RuntimeError("temporary model failure")
        return reply()

    model._reply = fail_once
    owner = make(model=model, context=provide, retries=1, delay_between_retries=0)
    output = run(owner, "Question", mode)
    assert output.status == RunStatus.completed, output.content
    assert len(calls) == 1 and len(model.requests) == 2
    for messages in model.requests:
        assert sum(not m.add_to_agent_memory for m in messages) == int(value == "snapshot")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tracebacks", [False, True])
def test_context_failure_stops_before_model(make, mode, tmp_path, caplog, monkeypatch, tracebacks):
    monkeypatch.setattr(log, "log_tracebacks", tracebacks)
    calls = []

    def broken(api_key):
        calls.append(1)
        raise TimeoutError("lookup failed with private-token")

    owner = make(
        context=partial(broken, api_key="bound-token"),
        retries=1,
        delay_between_retries=0,
        db=SqliteDb(db_file=str(tmp_path / "error.db")),
        store_events=True,
    )
    result = run(owner, "Question", mode, session_id="s")
    if "stream" in mode:
        assert result.event.endswith("RunError")
    else:
        assert result.status == RunStatus.error
    assert result.content == "Failed to resolve context."
    assert caplog.text.count("Failed to resolve context using broken (TimeoutError)") == 1
    assert "private-token" not in caplog.text and "bound-token" not in caplog.text
    assert "lookup failed" not in caplog.text
    stored = json.dumps(owner.get_session(session_id="s").to_dict(), default=str)
    assert "private-token" not in stored and "bound-token" not in stored
    assert calls == [1] and owner.model.requests == []


@pytest.mark.parametrize("kind", ["agent", "team", "tasks"])
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tracebacks", [False, True])
def test_storage_error_does_not_log_lookup_parameters(kind, mode, tracebacks, tmp_path, capfd, caplog, monkeypatch):
    """A shared write lock fails both the lookup and the attempt to store the failed run."""
    monkeypatch.setattr(log, "log_tracebacks", tracebacks)
    token = uuid4().hex
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}", connect_args={"timeout": 0.02})
    db = SqliteDb(db_engine=engine)
    options = dict(model=_RecordingModel.build(), db=db, session_id="s")
    if kind == "agent":
        owner = Agent(**options)
    else:
        owner = Team(members=[], mode="tasks" if kind == "tasks" else None, **options)

    def prefetch_profile():
        with engine.begin() as conn:
            return conn.execute(
                text("UPDATE profiles SET last_accessed=CURRENT_TIMESTAMP WHERE token=:token RETURNING name"),
                {"token": token},
            ).scalar()

    try:
        # Initialize Agno's tables before another connection takes the write lock.
        assert owner.run("Hello").status == RunStatus.completed
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE profiles (token TEXT, name TEXT, last_accessed TEXT)"))
            conn.execute(text("INSERT INTO profiles (token, name) VALUES (:token, 'Ana')"), {"token": token})
        owner.context = prefetch_profile
        with engine.connect() as writer:
            writer.exec_driver_sql("BEGIN IMMEDIATE")
            result = run(owner, "Check my profile", mode)
        assert result.content == "Failed to resolve context."
        out, err = capfd.readouterr()
        captured = caplog.text + out + err
        assert "Failed to resolve context using prefetch_profile (OperationalError)" in captured
        assert "Error upserting session" in captured
        assert "database is locked" in captured
        assert token not in captured
        assert token not in json.dumps(result.to_dict(), default=str)
    finally:
        engine.dispose()


@pytest.mark.parametrize("mode", MODES)
def test_context_diagnostic_in_team_tasks(mode, caplog, monkeypatch):
    monkeypatch.setattr(log, "log_tracebacks", True)

    def lookup():
        raise ValueError("private-error")

    team = Team(mode="tasks", members=[], model=_RecordingModel.build(), context=lookup)
    result = run(team, "Question", mode)
    assert result.content == "Failed to resolve context."
    assert "Failed to resolve context using lookup (ValueError)" in caplog.text
    assert "private-error" not in caplog.text


def test_context_diagnostic_uses_callable_type_without_its_repr(make, caplog):
    class Lookup:
        def __repr__(self):
            return "private-repr"

        async def __call__(self):
            raise ValueError("private-error")

    result = run(make(context=Lookup()), "Question", "arun")
    assert result.content == "Failed to resolve context."
    assert "Failed to resolve context using Lookup (ValueError)" in caplog.text
    assert "private-repr" not in caplog.text and "private-error" not in caplog.text


def test_sync_run_rejects_async_context_without_exposing_bound_arguments(make, tmp_path, caplog):
    async def provide(api_key):
        return "secret"

    owner = make(context=partial(provide, api_key="private-token"), db=SqliteDb(db_file=str(tmp_path / "error.db")))
    result = owner.run("Question", session_id="s")
    assert result.status == RunStatus.error and "arun()" in result.content
    assert "Failed to resolve context using provide (AsyncFactoryError)" in caplog.text
    assert "private-token" not in caplog.text
    assert "private-token" not in json.dumps(result.to_dict(), default=str)
    assert "private-token" not in json.dumps(owner.get_session(session_id="s").to_dict(), default=str)
    assert owner.model.requests == []


def test_supplied_history_and_no_current_user(make):
    calls = []

    def provide():
        calls.append(1)
        return "today"

    owner = make(context=provide)
    past = [Message(role="user", content="First"), Message(role="assistant", content="Reply")]
    owner.run(past)
    assert calls == []
    owner.run([*past, Message(role="user", content="Second")])
    assert calls == [1]
    assert [m.content for m in owner.model.requests[1][-4:-2]] == ["First", "Reply"]
    assert "today" in owner.model.requests[1][-2].content


@pytest.mark.asyncio
async def test_concurrent_runs_do_not_share_context(make):
    entered = asyncio.Event()

    async def provide(run_context):
        if run_context.user_id == "ana":
            await asyncio.wait_for(entered.wait(), timeout=3)
        else:
            entered.set()
        return "profile-" + run_context.user_id

    owner = make(context=provide)
    results = await asyncio.gather(
        owner.arun("ana", user_id="ana", session_id="a"),
        owner.arun("bob", user_id="bob", session_id="b"),
    )
    assert all(result.status == RunStatus.completed for result in results)
    assert len(owner.model.requests) == 2
    for messages in owner.model.requests:
        assert f"profile-{messages[-1].content}\n</context>" in messages[-2].content


def test_unset_context_matches_empty_result(make):
    without = make()
    empty = make(context=lambda: "")
    for owner in (without, empty):
        owner.run("Question")
    assert [(m.role, m.content) for m in without.model.requests[0]] == [
        (m.role, m.content) for m in empty.model.requests[0]
    ]


def test_team_argument():
    called = []

    def provide(team):
        called.append(team)
        return "leader only"

    team = Team(members=[], model=_RecordingModel.build(), context=provide)
    team.run("Question")
    assert called == [team]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_agent_learning_excludes_current_context(mode):
    from unittest.mock import AsyncMock, Mock

    from agno.agent._managers import aprocess_learnings, process_learnings
    from agno.run.messages import RunMessages
    from agno.session import AgentSession

    agent = Agent()
    agent._learning = Mock(aprocess=AsyncMock())
    note = Message(role="user", content="private", add_to_agent_memory=False)
    question = Message(role="user", content="Hello")
    messages = RunMessages(messages=[note, question], user_message=question)
    session = AgentSession(session_id="s")
    if mode == "sync":
        process_learnings(agent, messages, session, "ana")
        call = agent._learning.process.call_args
    else:
        asyncio.run(aprocess_learnings(agent, messages, session, "ana"))
        call = agent._learning.aprocess.await_args
    assert call.kwargs["messages"] == [question]


def test_rejects_legacy_context_dict_without_sending_values(make):
    owner = make(context={"credential": "private"})
    result = owner.run("Question")
    assert result.status == RunStatus.error and "private" not in result.content
    assert owner.model.requests == []


def test_provider_sees_input_after_pre_hooks(make):
    def edit(run_input):
        run_input.input_content = "Edited"

    owner = make(context=lambda run_input: "About " + run_input.input_content, pre_hooks=[edit])
    owner.run("Original")
    note, question = owner.model.requests[0][-2:]
    assert "About Edited" in note.content and question.content == "Edited"


def test_config_round_trip_keeps_only_static_context(make):
    owner = make(context="development", model=None)
    restored = type(owner).from_dict(owner.to_dict())
    assert restored.context == "development"

    owner.context = lambda: "runtime"
    assert "context" not in owner.to_dict()
    assert owner.deep_copy().context is owner.context
