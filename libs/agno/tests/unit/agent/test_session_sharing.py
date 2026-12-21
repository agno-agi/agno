"""Agent sessions belong to their owner and are shared with other users only explicitly."""

import inspect
from typing import Any, AsyncIterator, Callable, Iterator, List

import pytest

from agno.agent import Agent
from agno.db.base import AsyncBaseDb, SessionType
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb
from agno.db.sqlite.async_sqlite import AsyncSqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus
from agno.session.sharing import (
    SHARING_KEY,
    SessionAccessError,
    aadd_session_member,
    ashare_session,
    session_members,
    share_session,
)


class RecordingModel(Model):
    """Replies "ok" and records the user messages each call saw."""

    def __init__(self, seen: List[List[str]]) -> None:
        super().__init__(id="recording", name="recording", provider="test")
        self.seen = seen

    def __deepcopy__(self, memo: Any) -> "RecordingModel":
        return type(self)(self.seen)

    def _reply(self, messages: Any = None, **kwargs: Any) -> ModelResponse:
        self.seen.append([m.content for m in messages or [] if m.role == "user"])
        return ModelResponse(role="assistant", content="ok")

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._reply(**kwargs)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._reply(**kwargs)

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._reply(**kwargs)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self._reply(**kwargs)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


async def assert_refused(agent: Agent, message: str, session_id: str, user_id: str) -> None:
    """Sync databases raise; async runs report the refusal as an error run. Neither writes."""
    try:
        run = await agent.arun(message, session_id=session_id, user_id=user_id)
    except ValueError as error:
        assert "belongs to another user" in str(error)
        return
    assert run.status == RunStatus.error and "belongs to another user" in str(run.content)


def _setup(kind: str, tmp_path: Any) -> Any:
    seen: List[List[str]] = []
    if kind == "memory":
        db: Any = InMemoryDb()
    else:
        cls = AsyncSqliteDb if kind == "async-sqlite" else SqliteDb
        db = cls(db_file=str(tmp_path / "sessions.db"))
    agent = Agent(id="native", model=RecordingModel(seen), db=db, add_history_to_context=True)
    return agent, db, seen


@pytest.fixture(params=["sqlite", "async-sqlite"])
def setup(request, tmp_path):
    return _setup(request.param, tmp_path)


@pytest.fixture(params=["sqlite", "async-sqlite", "memory"])
def setup_any_db(request, tmp_path):
    """The databases whose sharing writes are atomic."""
    return _setup(request.param, tmp_path)


def gate(monkeypatch: Any, db: Any, name: str, action: Callable[[], Any], after: bool = False) -> List[bool]:
    """Run action once, right before the first call of db.<name> or right after it returns.

    Puts a competing write between a writer's read and its write. A sync database needs a sync action.
    """
    real = getattr(db, name)
    fired: List[bool] = []

    if inspect.iscoroutinefunction(real):

        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            first = not fired
            fired.append(True)
            if first and not after:
                await action()
            result = await real(*args, **kwargs)
            if first and after:
                await action()
            return result
    else:

        def wrapper(*args: Any, **kwargs: Any) -> Any:  # type: ignore[misc]
            first = not fired
            fired.append(True)
            if first and not after:
                action()
            result = real(*args, **kwargs)
            if first and after:
                action()
            return result

    monkeypatch.setattr(db, name, wrapper)
    return fired


def unshare_action(db: Any) -> Callable[[], Any]:
    if isinstance(db, AsyncBaseDb):
        return lambda: ashare_session(db, "team", [], user_id="alice")
    return lambda: share_session(db, "team", [], user_id="alice")


async def _get(db: Any, session_id: str) -> Any:
    if isinstance(db, AsyncBaseDb):
        return await db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    return db.get_session(session_id=session_id, session_type=SessionType.AGENT)


async def _upsert(db: Any, session: Any) -> Any:
    if isinstance(db, AsyncBaseDb):
        return await db.upsert_session(session)
    return db.upsert_session(session)


@pytest.mark.asyncio
async def test_another_users_session_is_refused_without_writing(setup):
    agent, db, _ = setup
    await agent.arun("a1", session_id="s", user_id="alice")
    await assert_refused(agent, "b1", "s", "bob")
    session = await agent.aget_session("s")
    assert session.user_id == "alice"
    assert [run.input.input_content for run in session.runs] == ["a1"]
    assert await agent.aget_session("s", user_id="bob") is None


@pytest.mark.asyncio
async def test_members_share_history_in_order(setup):
    agent, db, seen = setup
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    await agent.arun("b1", session_id="team", user_id="bob")
    await agent.arun("a2", session_id="team", user_id="alice")
    assert seen == [["a1"], ["a1", "b1"], ["a1", "b1", "a2"]]
    session = await agent.aget_session("team", user_id="bob")
    assert session.user_id == "alice"
    assert [(run.user_id, run.input.input_content) for run in session.runs] == [
        ("alice", "a1"),
        ("bob", "b1"),
        ("alice", "a2"),
    ]


@pytest.mark.asyncio
async def test_unowned_session_is_claimed_with_its_history(setup):
    agent, db, seen = setup
    await agent.arun("open", session_id="s")
    await agent.arun("a1", session_id="s", user_id="alice")
    assert seen[-1] == ["open", "a1"]
    assert (await agent.aget_session("s")).user_id == "alice"


@pytest.mark.asyncio
async def test_only_owner_or_admin_changes_sharing(setup):
    agent, db, _ = setup
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    with pytest.raises(PermissionError):
        await ashare_session(db, "team", ["bob", "carol"], user_id="bob")
    await ashare_session(db, "team", [], is_admin=True)
    await assert_refused(agent, "b1", "team", "bob")


@pytest.mark.asyncio
async def test_caller_without_user_id_is_not_restricted(setup):
    agent, db, _ = setup
    await agent.arun("a1", session_id="s", user_id="alice")
    await agent.arun("trusted", session_id="s")
    assert (await agent.aget_session("s")).user_id == "alice"


@pytest.mark.asyncio
async def test_unowned_session_is_not_readable_by_identified_users(setup):
    agent, db, _ = setup
    run = await agent.arun("anonymous", session_id="anon")
    assert await agent.aget_session("anon", user_id="mallory") is None
    assert await agent.aget_run_output(run.run_id, "anon", user_id="mallory") is None
    assert await agent.aget_session("anon") is not None


async def _runs(db: Any, session_id: str, user_id: str) -> List[Any]:
    from agno.db.base import AsyncBaseDb

    if isinstance(db, AsyncBaseDb):
        result = await db.get_runs(session_id=session_id, user_id=user_id)
    else:
        result = db.get_runs(session_id=session_id, user_id=user_id)
    return list(result[0] if isinstance(result, tuple) else result)


@pytest.mark.asyncio
async def test_member_runs_are_stored_under_the_member(setup):
    agent, db, _ = setup
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    await agent.arun("b1", session_id="team", user_id="bob")
    assert [run.user_id for run in await _runs(db, "team", "bob")] == ["bob"]
    assert [run.user_id for run in await _runs(db, "team", "alice")] == ["alice"]


@pytest.mark.asyncio
async def test_claim_is_persisted_before_the_run_and_a_lost_claim_is_refused(setup, monkeypatch):
    from agno.db.base import AsyncBaseDb

    agent, db, seen = setup
    await agent.arun("open", session_id="s")
    real_upsert = db.upsert_session
    claims: List[Any] = []

    if isinstance(db, AsyncBaseDb):

        async def record(session, *args, **kwargs):
            claims.append((session.user_id, len(seen)))
            return await real_upsert(session, *args, **kwargs)

        async def lost(*args, **kwargs):
            return None
    else:

        def record(session, *args, **kwargs):  # type: ignore[misc]
            claims.append((session.user_id, len(seen)))
            return real_upsert(session, *args, **kwargs)

        def lost(*args, **kwargs):  # type: ignore[misc]
            return None

    monkeypatch.setattr(db, "upsert_session", record)
    await agent.arun("a1", session_id="s", user_id="alice")
    # The first write after the read carries the claim, before the model is called for this run.
    assert claims[0] == ("alice", 1)

    await agent.arun("open", session_id="t")
    monkeypatch.setattr(db, "upsert_session", lost)
    await assert_refused(agent, "b1", "t", "bob")
    assert len(await _runs(db, "t", "bob")) == 0


@pytest.mark.asyncio
async def test_unowned_session_cannot_be_shared(setup):
    agent, db, _ = setup
    await agent.arun("open", session_id="anon")
    with pytest.raises(PermissionError):
        await ashare_session(db, "anon", ["eve"], user_id="mallory")
    with pytest.raises(ValueError, match="no owner"):
        await ashare_session(db, "anon", ["eve"], is_admin=True)
    assert (await agent.aget_session("anon")).user_id is None


async def _members(db: Any, session_id: str) -> List[str]:
    from agno.db.base import AsyncBaseDb, SessionType
    from agno.session.sharing import session_members

    if isinstance(db, AsyncBaseDb):
        session = await db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    else:
        session = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    return session_members(session)


@pytest.mark.asyncio
async def test_a_run_saving_an_older_snapshot_keeps_the_stored_sharing(setup):
    agent, db, _ = setup
    # A cached session is the stalest snapshot a run can save from.
    agent.cache_session = True
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    await agent.arun("a2", session_id="team", user_id="alice")
    assert await _members(db, "team") == ["bob"], "a share made since the snapshot survives the save"

    await ashare_session(db, "team", [], user_id="alice")
    await agent.arun("a3", session_id="team", user_id="alice")
    assert await _members(db, "team") == [], "an unshare made since the snapshot survives the save"
    await assert_refused(agent, "b1", "team", "bob")


@pytest.mark.asyncio
async def test_saving_an_old_session_copy_through_the_database_keeps_the_stored_members(setup_any_db):
    agent, db, _ = setup_any_db
    await agent.arun("a1", session_id="team", user_id="alice")
    stale = await _get(db, "team")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    await _upsert(db, stale)
    assert await _members(db, "team") == ["bob"]

    stale = await _get(db, "team")
    await ashare_session(db, "team", [], user_id="alice")
    await _upsert(db, stale)
    assert await _members(db, "team") == []


@pytest.mark.asyncio
async def test_an_unshare_between_a_runs_read_and_its_save_stays(setup_any_db, monkeypatch):
    agent, db, _ = setup_any_db
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    fired = gate(monkeypatch, db, "upsert_session", unshare_action(db))
    run = await agent.arun("b1", session_id="team", user_id="bob")
    # The unshare landed after bob's run read the session: that run finishes, the next one is refused.
    assert fired and run.status == RunStatus.completed
    assert await _members(db, "team") == []
    await assert_refused(agent, "b2", "team", "bob")


@pytest.mark.asyncio
async def test_a_share_keeps_the_session_data_a_run_saved_after_the_share_read_it(setup_any_db, monkeypatch):
    agent, db, _ = setup_any_db
    await agent.arun("a1", session_id="team", user_id="alice")

    def saved_by_a_run(session: Any) -> Any:
        session.session_data = {**(session.session_data or {}), "session_state": {"step": 2}}
        return session

    if isinstance(db, AsyncBaseDb):

        async def run_saves() -> None:
            await db.upsert_session(saved_by_a_run(await _get(db, "team")))
    else:

        def run_saves() -> None:  # type: ignore[misc]
            db.upsert_session(saved_by_a_run(db.get_session(session_id="team", session_type=SessionType.AGENT)))

    fired = gate(monkeypatch, db, "get_session", run_saves, after=True)
    await ashare_session(db, "team", ["bob"], user_id="alice")
    if not fired:
        await _get(db, "team")
    stored = await _get(db, "team")
    assert stored.session_data["session_state"] == {"step": 2}
    assert session_members(stored) == ["bob"]


@pytest.mark.asyncio
async def test_an_unshare_is_stored_as_an_empty_member_list_and_null_metadata_survives(setup_any_db):
    agent, db, _ = setup_any_db
    # The session's metadata is stored as JSON null until something sets it.
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    await aadd_session_member(db, "team", "carol")
    await agent.arun("a2", session_id="team", user_id="alice")
    assert await _members(db, "team") == ["bob", "carol"]
    await ashare_session(db, "team", [], user_id="alice")
    assert (await _get(db, "team")).metadata == {SHARING_KEY: {"members": []}}
    await agent.arun("a3", session_id="team", user_id="alice")
    assert (await _get(db, "team")).metadata == {SHARING_KEY: {"members": []}}


def test_a_refusal_is_a_session_access_error_and_still_a_value_error(tmp_path):
    agent = Agent(id="native", model=RecordingModel([]), db=SqliteDb(db_file=str(tmp_path / "s.db")))
    agent.run("a1", session_id="s", user_id="alice")
    with pytest.raises(SessionAccessError, match="belongs to another user") as refused:
        agent.run("b1", session_id="s", user_id="bob")
    assert isinstance(refused.value, ValueError)


@pytest.mark.asyncio
async def test_sharing_works_on_in_memory_sqlite():
    # Every thread gets its own empty in-memory database, so nothing may move to a worker thread.
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(id="native", model=RecordingModel([]), db=db)
    await agent.arun("a1", session_id="team", user_id="alice")
    await ashare_session(db, "team", ["bob"], user_id="alice")
    await aadd_session_member(db, "team", "carol")
    assert await _members(db, "team") == ["bob", "carol"]
    run = await agent.arun("b1", session_id="team", user_id="bob")
    assert run.status == RunStatus.completed


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["sqlite", "async-sqlite"])
async def test_saving_an_agent_session_without_sqlite_json_functions_fails_clearly(kind, tmp_path, monkeypatch):
    import importlib

    from sqlalchemy import func

    agent, db, _ = _setup(kind, tmp_path)
    await agent.arun("a1", session_id="team", user_id="alice")
    module = importlib.import_module(
        "agno.db.sqlite.async_sqlite" if kind == "async-sqlite" else "agno.db.sqlite.sqlite"
    )
    # A SQLite build without JSON1 answers the save's JSON calls with "no such function: json_...".
    monkeypatch.setattr(module, "agent_session_metadata_on_conflict", lambda table, incoming: func.json_unavailable())
    with pytest.raises(RuntimeError, match="JSON functions") as failed:
        await _upsert(db, await _get(db, "team"))
    assert "no such function: json" in str(failed.value.__cause__)
