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
    assert caplog.text.count("Failed to resolve context using broken (TimeoutError) at test_turn_context.py:") == 1
    # The lookup's own message is printed only as a traceback, which is opt-in.
    assert ("lookup failed with private-token" in caplog.text) is tracebacks
    assert "bound-token" not in caplog.text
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
        # Without tracebacks nothing of the lookup's own error is printed, by either failure.
        assert (token in captured) is tracebacks
        assert token not in json.dumps(result.to_dict(), default=str)
    finally:
        engine.dispose()


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tracebacks", [False, True])
def test_context_diagnostic_in_team_tasks(mode, tracebacks, caplog, monkeypatch):
    monkeypatch.setattr(log, "log_tracebacks", tracebacks)

    def lookup():
        raise ValueError("private-error")

    team = Team(mode="tasks", members=[], model=_RecordingModel.build(), context=lookup)
    result = run(team, "Question", mode)
    assert result.content == "Failed to resolve context."
    assert "Failed to resolve context using lookup (ValueError) at test_turn_context.py:" in caplog.text
    assert ("private-error" in caplog.text) is tracebacks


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


@pytest.mark.parametrize("mode", MODES)
def test_unsupported_parameter_is_named_before_the_lookup_runs(make, mode):
    calls = []

    def provide(user_id, run_context, limit=5, **extra):
        calls.append(user_id)
        return "profile"

    owner = make(context=provide, retries=1, delay_between_retries=0)
    result = run(owner, "Question", mode)
    assert "provide requires parameter 'user_id'" in result.content
    assert "run_input" in result.content and "session_state" in result.content
    assert calls == [] and owner.model.requests == []

    # Optional and catch-all parameters are left alone.
    owner = make(context=lambda run_context, limit=5, **extra: "profile")
    assert run(owner, "Question", mode).status == RunStatus.completed


def _pausing_model():
    """Asks for the refund tool on its first request, then answers."""
    from agno.metrics import MessageMetrics
    from agno.models.response import ModelResponse

    model = _RecordingModel.build()

    def reply():
        if len(model.requests) == 1:
            call = {"id": "call_1", "type": "function", "function": {"name": "refund", "arguments": '{"amount": 1}'}}
            return ModelResponse(role="assistant", tool_calls=[call], response_usage=MessageMetrics())
        return ModelResponse(content="done", role="assistant", response_usage=MessageMetrics())

    model._reply = reply
    return model


def _refund_tool():
    from agno.tools import tool

    @tool(requires_confirmation=True)
    def refund(amount: int) -> str:
        """Refund the customer."""
        return "refunded"

    return refund


def continue_run(owner, paused, mode):
    paused.requirements[0].confirm()
    if mode == "run":
        return owner.continue_run(run_response=paused)
    if mode == "arun":
        return asyncio.run(owner.acontinue_run(run_response=paused))

    async def stream():
        return [e async for e in owner.acontinue_run(run_response=paused, stream=True, yield_run_output=True)]

    events = (
        asyncio.run(stream())
        if mode == "astream"
        else list(owner.continue_run(run_response=paused, stream=True, yield_run_output=True))
    )
    return events[-1]


@pytest.mark.parametrize("mode", MODES)
def test_a_continued_run_looks_the_context_up_again(make, tmp_path, mode):
    calls = []

    def provide(run_input):
        calls.append(run_input.input_content)
        return f"snapshot-{len(calls)}"

    async def aprovide(run_input):
        return provide(run_input)

    owner = make(
        model=_pausing_model(),
        tools=[_refund_tool()],
        context=aprovide if mode.startswith("a") else provide,
        db=SqliteDb(db_file=str(tmp_path / "paused.db")),
        retries=1,
        delay_between_retries=0,
    )
    paused = owner.run("Refund order 7", session_id="s") if mode in ("run", "stream") else None
    if paused is None:
        paused = asyncio.run(owner.arun("Refund order 7", session_id="s"))
    assert paused.is_paused and calls == ["Refund order 7"]
    assert "snapshot-" not in json.dumps(paused.to_dict(), default=str)

    result = continue_run(owner, paused, mode)
    assert result.status == RunStatus.completed, result.content
    assert calls == ["Refund order 7", "Refund order 7"]
    before, after = owner.model.requests
    assert "snapshot-1" in before[-2].content and before[-1].content == "Refund order 7"
    # The fresh context sits right before the person's message, and the old one is not sent again.
    note, question, call, receipt = after[-4:]
    assert note.content.endswith("snapshot-2\n</context>") and not note.add_to_agent_memory
    assert (question.content, call.role, receipt.role) == ("Refund order 7", "assistant", "tool")
    assert sum("snapshot-" in str(m.content) for m in after) == 1
    stored = owner.get_session(session_id="s")
    assert "snapshot-" not in json.dumps(stored.to_dict(), default=str)


@pytest.mark.parametrize("mode", ["run", "arun"])
def test_a_continuation_whose_lookup_fails_leaves_the_run_paused(make, tmp_path, mode, caplog):
    from agno.run._context import ContextError

    calls = []

    def provide():
        calls.append(1)
        if len(calls) > 1:
            raise TimeoutError("profile service down")
        return "profile"

    owner = make(
        model=_pausing_model(),
        tools=[_refund_tool()],
        context=provide,
        db=SqliteDb(db_file=str(tmp_path / "paused.db")),
        retries=1,
        delay_between_retries=0,
    )
    paused = owner.run("Refund order 7", session_id="s")
    with pytest.raises(ContextError, match="Failed to resolve context"):
        continue_run(owner, paused, mode)
    assert "Failed to resolve context using provide (TimeoutError) at test_turn_context.py:" in caplog.text
    # Not retried, the tool has not run, and the stored run can still be continued.
    assert len(calls) == 2 and len(owner.model.requests) == 1
    (stored,) = owner.get_session(session_id="s").runs
    assert stored.status == RunStatus.paused


@pytest.mark.parametrize("mode", ["run", "arun"])
def test_only_a_paused_run_looks_the_context_up_on_a_continuation(tmp_path, mode):
    """A follow-up on a finished run and a retry of a failed one are other turns of the run, with no context."""
    calls = []
    hooked = []

    def provide(run_input):
        calls.append(run_input.input_content)
        return "snapshot"

    def hook(run_input):
        hooked.append(run_input.input_content)

    agent = Agent(
        model=_RecordingModel.build(),
        context=provide,
        pre_hooks=[hook],
        db=SqliteDb(db_file=str(tmp_path / "runs.db")),
    )

    def continue_with(**kwargs):
        if mode == "run":
            return agent.continue_run(**kwargs)
        return asyncio.run(agent.acontinue_run(**kwargs))

    finished = agent.run("First question", session_id="s")
    assert calls == ["First question"]
    followed = continue_with(run_id=finished.run_id, session_id="s", input="Second question")
    assert followed.status == RunStatus.completed, followed.content
    assert calls == ["First question"]
    assert not any("snapshot" in str(m.content) for m in agent.model.requests[-1])

    # A failed run is attempted again: its pre-hooks run, and no lookup runs ahead of them.
    reply = agent.model._reply
    agent.model._reply = lambda: (_ for _ in ()).throw(RuntimeError("model down"))
    failed = agent.run("Third question", session_id="s")
    assert failed.status == RunStatus.error and calls == ["First question", "Third question"]
    agent.model._reply = reply
    hooked.clear()
    retried = continue_with(run_id=failed.run_id, session_id="s")
    assert retried.status == RunStatus.completed, retried.content
    assert hooked == ["Third question"] and calls == ["First question", "Third question"]


def test_continued_input_index():
    from agno.run._context import continued_input_index

    def find(*shape):
        messages = []
        for item in shape:
            role, _, flag = item.partition(":")
            messages.append(
                Message(
                    role=role,
                    content=item,
                    tool_calls=[{"id": "c"}] if flag == "call" else None,
                    from_history=flag == "history",
                )
            )
        return continued_input_index(messages)

    # A paused tool call, with and without its result.
    assert find("system", "user", "assistant:call") == 1
    assert find("system", "user", "assistant:call", "tool", "assistant:call", "tool") == 1
    # History and few-shot examples end in a finished reply, and the input follows it.
    assert find("system", "user:history", "assistant:history", "user", "assistant:call") == 3
    assert find("system", "user", "assistant", "user", "assistant:call", "tool") == 3
    # A run stopped before its first reply, and a continuation that adds a new message.
    assert find("system", "user:history", "user") == 2
    assert find("user", "assistant:call", "tool", "assistant", "user") == 4
    # Several input messages take the context before the last one. No input takes none.
    assert find("user", "user", "assistant:call") == 1
    assert find("system", "user:history", "assistant:call") is None
    assert find("user", "assistant") is None


@pytest.mark.parametrize("mode", MODES)
def test_native_page_context_reuses_retry_and_isolates_turns(make, mode, tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from agno.knowledge import Knowledge
    from agno.knowledge.page import SearchHit, SearchResult

    docs = Knowledge()
    docs.page_store = object()
    hit = SearchHit(
        path="/guide.md",
        url="https://example.org/guide",
        title="Guide",
        revision="r1",
        chunk_id="c",
        content="section",
        rank=1,
        score=0.8,
    )
    asynchronous = mode.startswith("a")
    mock = AsyncMock if asynchronous else Mock
    search = mock(return_value=SearchResult(results=(hit,)))
    read = mock(side_effect=["private-first", "private-second", "private-other"])
    if asynchronous:
        docs.asearch_pages, docs.aread_full_page = search, read
    else:
        docs.search_pages, docs.read_full_page = search, read

    encoding = Mock(return_value=None)
    monkeypatch.setattr("agno.utils.tokens._local_tiktoken_encoding", encoding)
    owner = make(
        context=docs.context(include_previous_query=True, max_tokens=4000),
        instructions="Use the evidence.",
        db=SqliteDb(db_file=str(tmp_path / "pages.db")),
        add_history_to_context=True,
        retries=1,
        delay_between_retries=0,
        tools=docs.get_tools(page_results=True, async_mode=asynchronous),
    )
    model = owner.model
    reply = model._reply

    def fail_once():
        if len(model.requests) == 1:
            raise RuntimeError("temporary model failure")
        return reply()

    model._reply = fail_once
    for question, user, session in [("First", "ana", "s"), ("Second", "ana", "s"), ("Other", "bob", "t")]:
        result = run(owner, question, mode, user_id=user, session_id=session)
        assert result.status == RunStatus.completed, result.content
        assert "private-" not in json.dumps(result.to_dict(), default=str)
    assert [(c.args[0], c.kwargs["alternatives"]) for c in search.call_args_list] == [
        ("First", None),
        ("Second", ["First", "First Second"]),
        ("Other", None),
    ]
    assert read.call_count == 3 and len(model.requests) == 4
    assert [call.args[0] for call in encoding.call_args_list] == [model.id] * 3
    for messages, current in zip(model.requests, ["First", "First", "Second", "Other"]):
        assert messages[0].role == "system" and messages[0].content == model.requests[0][0].content
        assert sum("private-" in str(m.content) for m in messages) == 1
        assert messages[-2].role == "user" and f"private-{current.lower()}" in messages[-2].content
        assert messages[-1].content == current
    assert [m.content for m in model.requests[2][1:-2]] == ["First", "ok"]
    assert len(model.requests[3]) == 3


@pytest.mark.parametrize("mode", ["run", "arun"])
def test_page_search_uses_original_question_without_injected_dependencies(make, mode, tmp_path):
    from unittest.mock import AsyncMock, Mock

    from agno.knowledge import Knowledge
    from agno.knowledge.page import SearchResult

    docs = Knowledge()
    docs.page_store = object()
    docs.search_pages = Mock(return_value=SearchResult())
    docs.asearch_pages = AsyncMock(return_value=SearchResult())
    owner = make(
        context=docs.context(include_previous_query=True),
        db=SqliteDb(db_file=str(tmp_path / "dependencies.db")),
        add_dependencies_to_context=True,
        dependencies={"internal": "private-data"},
    )
    for question in ("First", "Next"):
        result = run(owner, question, mode, session_id="session", user_id="alice")
        assert result.status == RunStatus.completed
    search = docs.search_pages if mode == "run" else docs.asearch_pages
    assert search.call_args.kwargs["alternatives"] == ["First", "First Next"]
