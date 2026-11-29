"""A fresh run is durable while the first model call is still in progress."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import pytest

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.exceptions import RunNotContinuableError
from agno.run.base import RunStatus
from agno.run.concurrency import worker_managed_execution
from agno.team import Team
from agno.team.mode import TeamMode
from tests.unit.os.test_super_agent_interrupted_turn import MODES, Killed, KilledAfter, resume_component, turn


@pytest.mark.parametrize("kind", ["agent", "team", "task-team"])
@pytest.mark.parametrize("mode", MODES)
def test_start_checkpoint_before_first_model_response(tmp_path, kind, mode):
    db = SqliteDb(db_file=str(tmp_path / "chat.db"))
    component = (
        Agent(model=KilledAfter(), db=db, checkpoint="tool-batch")
        if kind == "agent"
        else Team(
            members=[],
            mode=TeamMode.tasks if kind == "task-team" else TeamMode.coordinate,
            model=KilledAfter(),
            db=db,
            checkpoint="tool-batch",
        )
    )
    try:
        with pytest.raises(Killed):
            turn(component, "First question", mode, session_state={"topic": "invoices"})
        session = db.get_session("chat", SessionType.AGENT if kind == "agent" else SessionType.TEAM)
        (run,) = session.runs
        assert run.status == RunStatus.running and run.input.input_content == "First question"
        assert run.session_state == {"topic": "invoices"}
        assert run.last_checkpoint_at_message_index == len(run.messages)
        assert any(m.role == "user" and m.content == "First question" for m in run.messages)
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["agent", "team"])
@pytest.mark.parametrize("mode", ["sync", "async"])
def test_queue_keeps_ownership_of_the_start_transition(tmp_path, kind, mode):
    db = SqliteDb(db_file=str(tmp_path / "queue.db"))
    component = (
        Agent(model=KilledAfter(), db=db, checkpoint="tool-batch")
        if kind == "agent"
        else Team(members=[], model=KilledAfter(), db=db, checkpoint="tool-batch")
    )
    try:
        with worker_managed_execution("queued", "worker", 1), pytest.raises(Killed):
            if mode == "sync":
                component.run("Hello", run_id="queued", session_id="chat")
            else:
                asyncio.run(component.arun("Hello", run_id="queued", session_id="chat"))
        assert db.get_run("queued") is None
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["agent", "team"])
@pytest.mark.parametrize("mode", [*MODES, "background"])
def test_explicit_continue_uses_initial_checkpoint(tmp_path, kind, mode, stopped_checkpoint_worker):
    from tests.unit.os.test_super_agent_linked_work import Scripted

    db = SqliteDb(db_file=str(tmp_path / "resume.db"))
    component = (
        Agent(model=KilledAfter(), db=db, checkpoint="tool-batch")
        if kind == "agent"
        else Team(members=[], model=KilledAfter(), db=db, checkpoint="tool-batch")
    )
    try:
        with (
            patch("agno.run._checkpoint_owner.checkpoint_owner", return_value=stopped_checkpoint_worker),
            pytest.raises(Killed),
        ):
            turn(component, "The original question", "sync" if mode == "background" else mode)
        session_type = SessionType.AGENT if kind == "agent" else SessionType.TEAM
        (initial,) = db.get_session("chat", session_type).runs
        model = Scripted()
        component.model = model
        resume_component(component, mode, run_id=initial.run_id)
        (completed,) = db.get_session("chat", session_type).runs
        assert (completed.run_id, completed.status) == (initial.run_id, RunStatus.completed)
        assert [content for role, content, old in model.requests[0] if role == "user"] == ["The original question"]
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_start_checkpoint_uses_stored_history_policy(tmp_path, kind):
    from tests.unit.os.test_super_agent_linked_work import Scripted

    db = SqliteDb(db_file=str(tmp_path / "history.db"))
    options = dict(
        model=Scripted(), db=db, checkpoint="tool-batch", add_history_to_context=True, store_history_messages=False
    )
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    try:
        turn(component, "Old question", "sync")
        component.model = KilledAfter()
        with pytest.raises(Killed):
            turn(component, "New question", "sync")
        session_type = SessionType.AGENT if kind == "agent" else SessionType.TEAM
        completed, partial = db.get_session("chat", session_type).runs
        assert completed.status == RunStatus.completed
        assert partial.last_checkpoint_at_message_index == len(partial.messages)
        assert [m.content for m in partial.messages if m.role == "user"] == ["New question"]
    finally:
        db.close()


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["agent", "team"])
def test_checkpoint_after_setup_retry(tmp_path, kind, mode):
    class RetrySetup(KilledAfter):
        def get_instructions_for_model(self, *args, **kwargs):
            if not getattr(self, "retried", False):
                self.retried = True
                raise RuntimeError("temporary instruction lookup failure")
            return super().get_instructions_for_model(*args, **kwargs)

    db = SqliteDb(db_file=str(tmp_path / "retry.db"))
    options = dict(model=RetrySetup(), db=db, retries=1, delay_between_retries=0, checkpoint="tool-batch")
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    try:
        with pytest.raises(Killed):
            turn(component, "Hello", mode, run_id="initial")
        assert db.get_run("initial").status == RunStatus.running
    finally:
        db.close()


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["agent", "team"])
def test_model_retry_excludes_current_checkpoint_from_history(tmp_path, mode, kind):
    from tests.unit.os.test_super_agent_linked_work import Scripted

    class RetryModel(Scripted):
        def invoke(self, *args, **kwargs):
            if not getattr(self, "retried", False):
                self.retried = True
                raise RuntimeError("temporary model failure")
            return super().invoke(*args, **kwargs)

    db = SqliteDb(db_file=str(tmp_path / "history.db"))
    options = dict(
        model=Scripted(),
        db=db,
        retries=1,
        delay_between_retries=0,
        add_history_to_context=True,
        num_history_runs=1,
        checkpoint="tool-batch",
    )
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    try:
        turn(component, "Keep the limit at ten", mode)
        model = RetryModel()
        component.model = model
        turn(component, "How many?", mode)
        users = [(content, bool(old)) for role, content, old in model.requests[-1] if role == "user"]
        assert users == [("Keep the limit at ten", True), ("How many?", False)]
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["agent", "team", "task-team"])
def test_closing_sync_stream_persists_cancellation(tmp_path, kind):
    from agno.run.cancel import get_active_runs
    from tests.unit.os.test_super_agent_linked_work import Scripted

    db = SqliteDb(db_file=str(tmp_path / "stream.db"))
    options = dict(model=Scripted(), db=db, checkpoint="tool-batch")
    component = (
        Agent(**options)
        if kind == "agent"
        else Team(members=[], mode=TeamMode.tasks if kind == "task-team" else TeamMode.coordinate, **options)
    )
    try:
        stream = component.run("Hello", stream=True, session_id="chat", run_id="initial", stream_events=True)
        next(stream)
        stream.close()
        assert db.get_run("initial").status == RunStatus.cancelled
        assert "initial" not in get_active_runs()
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["agent", "team"])
@pytest.mark.parametrize("mode", ["sync", "async"])
def test_all_checkpoints_share_media_uploads(tmp_path, kind, mode):
    from agno.media import Image
    from tests.unit.media.test_workflow_media_storage import CountingLocalStorage
    from tests.unit.os.test_super_agent_linked_work import Scripted

    def echo() -> str:
        """Return a test message."""
        return "ok"

    db = SqliteDb(db_file=str(tmp_path / "media.db"))
    storage = CountingLocalStorage(base_path=str(tmp_path / "files"))
    options = dict(
        model=Scripted([("echo", {}), ("echo", {})]),
        db=db,
        checkpoint="tool-batch",
        media_storage=storage,
        tools=[echo],
    )
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    try:
        out = turn(component, "Hello", mode, images=[Image(content=b"image bytes", mime_type="image/png")])
        assert out.status == RunStatus.completed and len(out.tools) == 2
        assert len(storage.uploads) == 1
    finally:
        db.close()


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ["agent", "team"])
def test_failed_initial_write_is_retried(tmp_path, kind, mode, monkeypatch):
    from tests.unit.os.test_super_agent_linked_work import Scripted

    class RetryThenStop(Scripted):
        def invoke(self, *args, **kwargs):
            self.turns += 1
            if self.turns == 1:
                raise RuntimeError("temporary model outage")
            raise Killed()

    db = SqliteDb(db_file=str(tmp_path / "retry.db"))
    options = dict(model=RetryThenStop(), db=db, retries=1, delay_between_retries=0, checkpoint="tool-batch")
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    original = db.upsert_run
    writes = 0

    def fail_first_write(*args, **kwargs):
        nonlocal writes
        writes += 1
        if writes == 1:
            raise OSError("temporarily unavailable database")
        return original(*args, **kwargs)

    monkeypatch.setattr(db, "upsert_run", fail_first_write)
    try:
        with pytest.raises(Killed):
            turn(component, "My question", mode, run_id="r")
        assert writes == 2
        saved = db.get_run("r")
        assert saved.status == RunStatus.running and saved.input.input_content == "My question"
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_unfinished_checkpoint_does_not_displace_completed_history(tmp_path, kind):
    from tests.unit.os.test_super_agent_linked_work import Scripted

    db = SqliteDb(db_file=str(tmp_path / "budget.db"))
    options = dict(
        db=db,
        model=Scripted(),
        checkpoint="tool-batch",
        add_history_to_context=True,
        num_history_runs=1,
        read_chat_history=True,
    )
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    try:
        turn(component, "The budget is 42", "sync")
        component.model = KilledAfter()
        with pytest.raises(Killed):
            turn(component, "A separate slow request", "sync")
        model = Scripted([("get_chat_history", {"num_chats": 1})])
        component.model = model
        reply = turn(component, "What is the budget?", "sync")
        history = json.loads(reply.content)
        assert [entry["content"] for entry in history if entry["role"] == "user"] == ["The budget is 42"]
        assert [content for role, content, old in model.requests[0] if role == "user" and old] == ["The budget is 42"]
    finally:
        db.close()


@pytest.mark.parametrize("kind", ["agent", "team"])
@pytest.mark.parametrize("mode", ["sync", "async", "sync stream", "async stream", "background"])
def test_continue_refuses_a_live_foreground_checkpoint(tmp_path, kind, mode):
    from tests.unit.os.test_super_agent_linked_work import Scripted

    waiting, release = Event(), Event()
    actions = []

    def record_action() -> str:
        """Record the requested action."""
        actions.append("done")
        return "recorded"

    class Waiting(Scripted):
        def invoke(self, *args, **kwargs):
            if not self.requests:
                waiting.set()
                assert release.wait(10)
            return super().invoke(*args, **kwargs)

    db = SqliteDb(db_file=str(tmp_path / "live.db"))
    script = [("record_action", {})]

    def component(model):
        options = dict(id="invoices", model=model, db=db, checkpoint="tool-batch", tools=[record_action])
        return Agent(**options) if kind == "agent" else Team(**options, members=[])

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(turn, component(Waiting(script)), "Record action", "sync", run_id="live")
            try:
                assert waiting.wait(10)
                model = Scripted(script)
                with pytest.raises(RunNotContinuableError, match="owner"):
                    resume_component(component(model), mode, run_id="live")
                assert not model.requests
                assert db.get_run("live").status == RunStatus.running
            finally:
                release.set()
            assert first.result().status == RunStatus.completed
        assert actions == ["done"]
        assert db.get_run("live").checkpoint_owner is None
    finally:
        db.close()


@pytest.fixture
def owner_warnings(monkeypatch):
    from unittest.mock import MagicMock

    from agno.run import _checkpoint_owner

    warning = MagicMock()
    monkeypatch.setattr(_checkpoint_owner, "_warned", set())
    monkeypatch.setattr(_checkpoint_owner, "log_warning", warning)
    return warning


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_unlockable_owner_directory_is_reported_by_both_workers(tmp_path, kind, owner_warnings):
    from tests.unit.os.test_super_agent_linked_work import Scripted

    # A group-writable volume, as with a Kubernetes fsGroup, cannot hold the owner lock.
    locks = tmp_path / ".group.db.checkpoint-owners"
    locks.mkdir()
    locks.chmod(0o770)
    db = SqliteDb(db_file=str(tmp_path / "group.db"))
    options = dict(model=KilledAfter(), db=db, checkpoint="tool-batch")
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    try:
        with pytest.raises(Killed):
            turn(component, "The original question", "sync")
        (initial,) = db.get_session("chat", SessionType.AGENT if kind == "agent" else SessionType.TEAM).runs
        assert initial.status == RunStatus.running
        assert "mode 0700" in owner_warnings.call_args.args[0]

        # Without a verifiable owner the run is never taken over, and the refusal says why.
        model = Scripted()
        component.model = model
        with pytest.raises(RunNotContinuableError, match="owner"):
            resume_component(component, "sync", run_id=initial.run_id)
        assert not model.requests
        assert "could not hold an owner lock" in owner_warnings.call_args.args[0]
        assert db.get_run(initial.run_id).status == RunStatus.running
    finally:
        db.close()


def test_a_missing_owner_lock_file_is_reported(tmp_path, monkeypatch, owner_warnings):
    from types import SimpleNamespace
    from uuid import uuid4

    from agno.run._checkpoint_owner import checkpoint_owner_exited

    monkeypatch.setenv("AGNO_CHECKPOINT_OWNER_DIR", str(tmp_path))
    db = SimpleNamespace(db_engine=SimpleNamespace(dialect=SimpleNamespace(name="postgresql")))
    token = f"postgresql:{uuid4().hex}.{uuid4().hex}"
    assert checkpoint_owner_exited(token, db) is False
    assert checkpoint_owner_exited(token, db) is False
    (call,) = owner_warnings.call_args_list
    assert "does not exist" in call.args[0] and "AGNO_CHECKPOINT_OWNER_DIR" in call.args[0]


@pytest.mark.parametrize("kind", ["agent", "team"])
@pytest.mark.parametrize("mode", ["async", "async stream"])
def test_a_continuation_cancelled_during_its_claim_leaves_the_owner_row(tmp_path, kind, mode):
    db = SqliteDb(db_file=str(tmp_path / "cancel.db"))
    options = dict(model=KilledAfter(), db=db, checkpoint="tool-batch")
    component = Agent(**options) if kind == "agent" else Team(members=[], **options)
    try:
        # This process is the live owner of the checkpoint.
        with pytest.raises(Killed):
            turn(component, "Question", "async")
        (initial,) = db.get_session("chat", SessionType.AGENT if kind == "agent" else SessionType.TEAM).runs
        owner = initial.checkpoint_owner
        assert initial.status == RunStatus.running and owner

        checking = asyncio.Event()

        async def slow_exit_check(token, checkpoint_db):
            checking.set()
            await asyncio.sleep(10)
            return False

        async def resume():
            kwargs = dict(run_id=initial.run_id, session_id="chat", user_id="alice")
            if mode == "async":
                return await component.acontinue_run(**kwargs)
            return [event async for event in component.acontinue_run(stream=True, **kwargs)]

        async def cancel_during_claim():
            task = asyncio.ensure_future(resume())
            await asyncio.wait_for(checking.wait(), 5)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            # A cancellation write runs on a detached task.
            await asyncio.sleep(0.2)

        with patch("agno.run._checkpoint_owner.acheckpoint_owner_exited", slow_exit_check):
            asyncio.run(cancel_during_claim())
        stored = db.get_run(initial.run_id)
        assert (stored.status, stored.checkpoint_owner) == (RunStatus.running, owner)
    finally:
        db.close()
