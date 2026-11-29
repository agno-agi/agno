"""A turn of Super Agent that a killed server cut leaves the person's message stored, and the next
turn is told what was cut. A turn that ends is stored as it always was."""

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agno.db.base import SessionType
from agno.db.schemas.scheduler import FINISHED_WORK_REPORT_METADATA_KEY
from agno.db.sqlite import SqliteDb
from agno.exceptions import RunNotContinuableError
from agno.os import AgentOS, OSManager
from agno.os.manager.finished_work import FINISHED_WORK_LABEL
from agno.os.manager.interrupted_turn import INTERRUPTED_REPLY, InterruptedTurns, _cut_turns
from agno.os.manager.linked_work import LINKED_WORK_KEY
from agno.os.manager.person import Person, TurnContext
from agno.run import RunContext
from agno.run.authorization import authorization_scope
from agno.run.base import RunStatus
from agno.run.team import TeamRunInput, TeamRunOutput
from agno.team import Team
from tests.unit.os.test_company_decision_tools import (
    chat,  # noqa: F401
    person,
)
from tests.unit.os.test_super_agent_linked_work import ADD, Scripted

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

CUT = "from the person that got no reply (from AgentOS, not written by the person)"
EXITED_OWNER = "simulated-owner-that-exited"
MODES = ["sync", "async", "sync stream", "async stream"]


@pytest.fixture(autouse=True)
def scripted_models_are_sent_the_note(monkeypatch):
    from agno.os.manager import interrupted_turn, linked_work
    from agno.run import _checkpoint_owner
    from agno.run._checkpoint_owner import checkpoint_owner_exited

    monkeypatch.setattr(
        interrupted_turn,
        "checkpoint_owner_exited",
        lambda owner, db=None: owner == EXITED_OWNER or checkpoint_owner_exited(owner, db),
    )

    monkeypatch.setattr(_checkpoint_owner, "checkpoint_owner_exited", interrupted_turn.checkpoint_owner_exited)
    monkeypatch.setattr(linked_work, "_delivers", lambda model: not getattr(model, "unlisted", False))


class Killed(BaseException):
    """The server process is killed: no handler of the run stores anything."""


class KilledAfter(Scripted):
    """Calls the scripted tools, then the process is killed while the model is asked again."""

    def invoke(self, messages, tools=None, **kwargs):
        if sum(1 for message in messages if message.role == "tool" and not message.from_history) >= len(self.script):
            raise Killed()
        return super().invoke(messages, tools, **kwargs)


def turn(team, message, mode, session="chat", **options):
    with authorization_scope(lambda: person(None)):
        if mode == "sync":
            return team.run(message, user_id="alice", session_id=session, **options)
        if mode == "async":
            return asyncio.run(team.arun(message, user_id="alice", session_id=session, **options))
        if mode == "sync stream":
            return list(team.run(message, user_id="alice", session_id=session, stream=True, **options))

        async def consume():
            return [
                event async for event in team.arun(message, user_id="alice", session_id=session, stream=True, **options)
            ]

        return asyncio.run(consume())


def cut(chat, message, mode, calls=(), session="chat"):  # noqa: F811
    chat.os.manager.model = KilledAfter(calls)
    with (
        patch("agno.run._checkpoint_owner.checkpoint_owner", return_value=EXITED_OWNER),
        pytest.raises(Killed),
    ):
        turn(chat.os.manager, message, mode, session)


def stored(chat, session="chat"):  # noqa: F811
    """The conversation's own turns as the database holds them, oldest first."""
    found = chat.db.get_session(session_id=session, session_type=SessionType.TEAM)
    return [run for run in (found.runs if found is not None else None) or [] if run.parent_run_id is None]


def say(chat, message, mode, session="chat", model=None):  # noqa: F811
    """One turn that ends: the run, and the note about a cut turn the model was sent ('' for none)."""
    model = model or Scripted()
    chat.os.manager.model = model
    turn(chat.os.manager, message, mode, session)
    notes = []
    for request in model.requests:
        fresh = [str(content) for role, content, old in request if role == "user" and not old]
        # One context message right before the person's own, which is sent as they wrote it.
        assert len(fresh) == 2 and fresh[-1] == message
        notes.append(fresh[0])
    assert len(set(notes)) == 1, notes
    return notes[0] if CUT in notes[0] else ""


# ----------------------------------------------------------------- what a killed turn leaves


@pytest.mark.parametrize("mode", MODES)
def test_a_turn_killed_while_it_runs_leaves_the_message_stored_as_running(chat, mode):  # noqa: F811
    cut(chat, "Research the reminder rules and wait", mode)
    (run,) = stored(chat)
    assert run.status == RunStatus.running
    assert run.input.input_content == "Research the reminder rules and wait"
    assert [m.content for m in run.messages if m.role == "user"] == ["Research the reminder rules and wait"]
    assert run.content is None


# A Task is added in an asynchronous run only.
@pytest.mark.parametrize("mode", ["async", "async stream"])
def test_the_work_a_killed_turn_added_is_kept_in_the_conversation_state(chat, mode):  # noqa: F811
    cut(chat, "Add the Task, then research", mode, calls=[("add_company_task", {**ADD, "start": False})])
    (run,) = stored(chat)
    (entry,) = chat.os.manager.get_session_state(session_id="chat")[LINKED_WORK_KEY]
    assert entry["kind"] == "task" and entry["receipt_in"] == run.run_id
    assert run.status == RunStatus.running


def test_a_team_that_does_not_ask_stores_nothing_before_a_run_ends(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    team = Team(id="plain", members=[], model=KilledAfter(), db=db)
    with pytest.raises(Killed):
        team.run("Hello", session_id="chat")
    found = db.get_session(session_id="chat", session_type=SessionType.TEAM)
    assert found is None or not found.runs
    db.close()


# ----------------------------------------------------------------- a turn that ends is stored as before


def conversation(chat, mode):  # noqa: F811
    """Two turns that end, the first adding a Task: what is stored, and what the model was sent."""
    first = Scripted([("add_company_task", {**ADD, "start": False})])
    chat.os.manager.model = first
    turn(chat.os.manager, "Add the Task", mode)
    second = Scripted()
    chat.os.manager.model = second
    turn(chat.os.manager, "Thanks", mode)
    runs = [
        (
            run.status,
            run.input.input_content,
            [(message.role, message.from_history) for message in run.messages],
            [(tool.tool_name, tool.tool_call_error) for tool in run.tools or []],
            run.session_state,
            sorted(key for key, value in run.to_dict().items() if value not in (None, [], {})),
        )
        for run in stored(chat)
    ]
    sent = [[(role, old) for role, _, old in request] for request in first.requests + second.requests]
    data = chat.db.get_session(session_id="chat", session_type=SessionType.TEAM).session_data
    state = data["session_state"]
    session = (sorted(data), sorted(state), [sorted(entry) for entry in state.get(LINKED_WORK_KEY, [])])
    return runs, sent, session


@pytest.mark.parametrize("mode", MODES)
def test_turns_that_end_are_stored_and_sent_history_as_without_the_early_write(chat, mode, tmp_path):  # noqa: F811
    from tests.unit.os.test_mini_agent_tasks import System

    with_it = conversation(chat, mode)
    other = System(tmp_path / "other")
    other.os.manager.checkpoint = "runs"
    try:
        without = conversation(other, mode)
    finally:
        other.db.close()
    # Tool-batch checkpoints also expose their latest message index.
    assert with_it[1:] == without[1:]
    for checkpointed, terminal in zip(with_it[0], without[0]):
        assert checkpointed[:-1] == terminal[:-1]
        assert set(checkpointed[-1]) - {"last_checkpoint_at_message_index"} == set(terminal[-1])
    assert [status for status, *_ in with_it[0]] == [RunStatus.completed, RunStatus.completed]


@pytest.mark.parametrize("mode", MODES)
def test_the_run_that_has_not_ended_takes_no_place_in_the_history_window(chat, mode):  # noqa: F811
    chat.os.manager.num_history_runs = 1
    say(chat, "First message", mode)
    model = Scripted()
    say(chat, "Second message", mode, model=model)
    history = [str(content) for role, content, old in model.requests[0] if old and role == "user"]
    assert "First message" in history


@pytest.mark.parametrize("mode", MODES)
def test_a_tool_still_reads_the_ids_of_its_run_in_the_session_state(tmp_path, mode):
    # Saving a session takes the run's ids out of the session state, and the early write saves it
    # while the run's tools still have to read them.
    seen = {}

    def whoami(run_context: RunContext) -> str:
        """Say who is asking."""
        seen.update({key: value for key, value in run_context.session_state.items() if key.startswith("current_")})
        return "ok"

    db = SqliteDb(db_file=str(tmp_path / "ids.db"))
    try:
        agent_os = AgentOS(db=db, manager=OSManager(model=Scripted(), tools=[whoami]), telemetry=False)
        agent_os.get_app()
        assert agent_os.manager.checkpoint == "tool-batch"
        agent_os.manager.model = Scripted([("whoami", {})])
        turn(agent_os.manager, "Who am I?", mode)
        (run,) = [run for run in db.get_session(session_id="chat", session_type=SessionType.TEAM).runs]
        assert seen == {"current_user_id": "alice", "current_session_id": "chat", "current_run_id": run.run_id}
        # They are the run's own, and are not stored with the conversation.
        assert not set(seen) & set(agent_os.manager.get_session_state(session_id="chat"))
    finally:
        db.close()


# ----------------------------------------------------------------- the next turn


@pytest.mark.parametrize("mode", MODES)
def test_the_next_turn_is_told_what_was_cut_and_the_cut_turn_is_stored_as_failed(chat, mode):  # noqa: F811
    cut(chat, 'Research the "reminder" rules\nand wait', mode)
    note = say(chat, "Did that go through?", mode)
    assert "A message " + CUT in note
    # One line, and the person's text cannot close the quotes around it.
    assert "\"Research the 'reminder' rules and wait\"" in note
    assert "No Task or background run is recorded as added, started or read by it." in note
    assert "Nothing was run again." in note and "Do not ask them what it was." in note
    first, second = stored(chat)
    assert (first.status, first.content) == (RunStatus.error, INTERRUPTED_REPLY)
    assert first.input.input_content == 'Research the "reminder" rules\nand wait'
    assert second.status == RunStatus.completed
    # The note is sent and never stored: the stored turn holds the person's message as they wrote it.
    assert [m.content for m in second.messages if m.role == "user"] == ["Did that go through?"]


@pytest.mark.parametrize("mode", ["async", "async stream"])
def test_the_note_names_the_task_the_cut_turn_added(chat, mode):  # noqa: F811
    cut(chat, "Add the Task, then research", mode, calls=[("add_company_task", {**ADD, "start": False})])
    (task,), _ = chat.db.get_tasks(limit=10)
    note = say(chat, "Did that go through?", mode)
    assert f"Recorded as added, started or read by it before it was cut: Task {task['id']}." in note
    # The work block under it gives the Task's state now.
    assert f'- Task "Draft the notes" (id {task["id"]}' in note
    assert chat.db.get_tasks(limit=10)[1] == 1


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_once_a_later_turn_ends_the_cut_turn_is_not_named_again(chat, mode):  # noqa: F811
    cut(chat, "Research and wait", mode)
    assert say(chat, "Did that go through?", mode)
    assert say(chat, "Thanks", mode) == ""
    assert [run.status for run in stored(chat)] == [RunStatus.error, RunStatus.completed, RunStatus.completed]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_two_turns_cut_in_a_row_are_both_named_newest_first(chat, mode):  # noqa: F811
    cut(chat, "First request", mode)
    cut(chat, "Second request", mode)
    note = say(chat, "What happened?", mode)
    assert "Messages " + CUT in note
    assert note.index('"Second request"') < note.index('"First request"')
    assert [run.status for run in stored(chat)][:2] == [RunStatus.error, RunStatus.error]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_a_model_that_is_not_sent_the_note_still_has_the_cut_turn_stored_as_failed(chat, mode):  # noqa: F811
    cut(chat, "Research and wait", mode)
    model = Scripted()
    model.unlisted = True
    chat.os.manager.model = model
    turn(chat.os.manager, "Did that go through?", mode)
    assert all(CUT not in str(content) for request in model.requests for _, content, _ in request)
    assert [run.status for run in stored(chat)] == [RunStatus.error, RunStatus.completed]


# ----------------------------------------------------------------- which stored runs count as cut


def a_run(run_id, status, text="Hello", **fields):
    return TeamRunOutput(
        run_id=run_id,
        team_id="superagent",
        status=status,
        input=TeamRunInput(input_content=text),
        checkpoint_owner=EXITED_OWNER,
        **fields,
    )


def cut_ids(runs, current="now"):
    session = SimpleNamespace(runs=runs)
    found = _cut_turns(session, RunContext(run_id=current, session_id="chat"), "superagent")
    from agno.run._checkpoint_owner import checkpoint_owner_exited

    return [
        (run.run_id, running) for run, running in found if not running or checkpoint_owner_exited(run.checkpoint_owner)
    ]


def test_a_turn_still_executing_in_this_process_is_not_cut():
    from agno.run._checkpoint_owner import checkpoint_owner

    live = a_run("a", RunStatus.running)
    live.checkpoint_owner = checkpoint_owner()
    assert cut_ids([live]) == []


def test_the_run_being_built_is_not_its_own_cut_turn():
    assert cut_ids([a_run("now", RunStatus.running)]) == []


def test_a_run_the_durable_queue_holds_is_left_to_the_queue():
    runs = [a_run("queued", RunStatus.pending, queue_attempt=0), a_run("claimed", RunStatus.running, queue_attempt=1)]
    assert cut_ids(runs) == []


def test_a_finished_work_report_and_a_members_run_are_not_the_persons_turns():
    runs = [
        a_run("report", RunStatus.running, text=FINISHED_WORK_LABEL + ". Work ended."),
        a_run("marked", RunStatus.running, metadata={FINISHED_WORK_REPORT_METADATA_KEY: {"kind": "task"}}),
        a_run("member", RunStatus.running, parent_run_id="a"),
        TeamRunOutput(run_id="other-team", team_id="crew", status=RunStatus.running),
    ]
    assert cut_ids(runs) == []


def test_recovery_checks_older_running_rows_without_repeating_acknowledged_notices():
    runs = [
        a_run("acknowledged", RunStatus.error, content=INTERRUPTED_REPLY),
        a_run("old", RunStatus.running),
        a_run("answered", RunStatus.completed),
        a_run("stored", RunStatus.error, content=INTERRUPTED_REPLY),
        a_run("report", RunStatus.completed, text=FINISHED_WORK_LABEL + ". Work ended."),
        a_run("new", RunStatus.running),
    ]
    assert cut_ids(runs) == [("new", True), ("stored", False), ("old", True)]
    assert cut_ids([a_run("old", RunStatus.running), a_run("failed", RunStatus.error, content="boom")]) == [
        ("old", True)
    ]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_a_finished_work_report_neither_stores_nor_tells(mode):
    team = SimpleNamespace(id="superagent")
    session = SimpleNamespace(runs=[a_run("a", RunStatus.running)], session_id="chat", user_id="alice")
    report = RunContext(run_id="now", session_id="chat", metadata={FINISHED_WORK_REPORT_METADATA_KEY: True})
    turns = InterruptedTurns(lambda: team)
    note = turns.read(report, session) if mode == "sync" else asyncio.run(turns.aread(report, session))
    assert note is None and session.runs[0].status == RunStatus.running


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_a_stale_redis_registration_does_not_hide_a_dead_owner(chat, mode, monkeypatch):  # noqa: F811
    import fakeredis

    from agno.run import cancel
    from agno.run.cancellation_management.redis_cancellation_manager import RedisRunCancellationManager

    cut(chat, "Research and wait", mode)
    (run,) = stored(chat)
    server = fakeredis.FakeServer()
    registry = RedisRunCancellationManager(
        redis_client=fakeredis.FakeRedis(server=server), async_redis_client=fakeredis.FakeAsyncRedis(server=server)
    )
    registry.register_run(run.run_id)
    monkeypatch.setattr(cancel, "_cancellation_manager", registry)
    assert CUT in say(chat, "Hello again", mode)
    assert run.run_id in registry.get_active_runs()
    assert stored(chat)[0].status == RunStatus.error


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_a_turn_that_ended_after_the_conversation_was_loaded_keeps_its_reply(chat, mode):  # noqa: F811
    # A second message loads the conversation while the first turn is executing, and looks for cut
    # turns after the first one ended: it holds the turn as running, and nothing executes it.
    cut(chat, "First message", mode)
    loaded = chat.db.get_session(session_id="chat", session_type=SessionType.TEAM)
    (ended,) = stored(chat)
    ended.status, ended.content = RunStatus.completed, "The answer"
    chat.db.upsert_run(run=ended, session_id="chat", user_id="alice", run_index=0)
    turns = InterruptedTurns(lambda: chat.os.manager)
    second = RunContext(run_id="second", session_id="chat", user_id="alice")
    note = turns.read(second, loaded) if mode == "sync" else asyncio.run(turns.aread(second, loaded))
    assert note is None
    (run,) = stored(chat)
    assert (run.status, run.content) == (RunStatus.completed, "The answer")


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_the_note_sits_between_who_the_person_is_and_the_work(mode):
    class Part:
        def __init__(self, text):
            self.text = text

        def read(self, run_context, session=None):
            return self.text

        async def aread(self, run_context, session=None):
            return self.text

    context = TurnContext(Person(), Part("WORK"), interrupted=Part("CUT"))
    run_context = RunContext(run_id="r", session_id="s", user_id="jonah")
    text = context.read(run_context) if mode == "sync" else asyncio.run(context.aread(run_context))
    head, middle, tail = text.split("\n\n")
    assert head.startswith("Who you are talking to") and (middle, tail) == ("CUT", "WORK")


def _hold_worker_turn(db_file, entered, finish, continue_id=None, worker_tmp=None):
    if worker_tmp:
        import tempfile

        tempfile.tempdir = str(worker_tmp)

    class Held(Scripted):
        def invoke(self, messages, tools=None, **kwargs):
            entered.set()
            if not finish.wait(45):
                raise RuntimeError("Test worker did not receive its release signal")
            return super().invoke(messages, tools, **kwargs)

    db = SqliteDb(db_file=db_file)
    try:
        agent_os = AgentOS(db=db, manager=OSManager(model=Held(), access_docs=False), telemetry=False)
        agent_os.get_app()
        if continue_id:
            with authorization_scope(lambda: person(None)):
                agent_os.manager.continue_run(run_id=continue_id, session_id="chat", user_id="alice")
        else:
            turn(agent_os.manager, "First worker's question", "sync")
    finally:
        db.close()


@pytest.mark.skipif(os.name != "posix", reason="Requires POSIX process locks")
@pytest.mark.parametrize("scenario", ["live-worker", "killed-worker", "continued-run", "newer-answer"])
def test_two_workers_share_a_conversation(chat, scenario, tmp_path):  # noqa: F811
    import multiprocessing

    # Model separate container temporary filesystems while sharing only the SQLite volume.
    child_tmp = tmp_path / "worker-tmp"
    child_tmp.mkdir()
    kill_owner = scenario in ("killed-worker", "newer-answer")
    ctx = multiprocessing.get_context("spawn")
    continue_id = None
    if scenario == "continued-run":
        started = ctx.Event()
        release = ctx.Event()
        previous = ctx.Process(target=_hold_worker_turn, args=(chat.db.db_file, started, release, None, child_tmp))
        previous.start()
        try:
            assert started.wait(30)
        finally:
            previous.kill()
            previous.join(10)
        continue_id = stored(chat)[0].run_id
    entered, finish = ctx.Event(), ctx.Event()
    worker = ctx.Process(target=_hold_worker_turn, args=(chat.db.db_file, entered, finish, continue_id, child_tmp))
    worker.start()
    try:
        assert entered.wait(30), "First worker did not reach the model"
        (first,) = stored(chat)
        assert first.status == RunStatus.running and first.checkpoint_owner
        if scenario == "newer-answer":
            assert say(chat, "A second question", "sync") == ""
        if scenario == "live-worker":
            model = Scripted()
            chat.os.manager.model = model
            for mode in (*MODES, "background"):
                with pytest.raises(RunNotContinuableError, match="owner"):
                    resume(chat, first.run_id, mode)
            assert not model.requests
            assert stored(chat)[0].checkpoint_owner == first.checkpoint_owner
        if kill_owner:
            worker.kill()
            worker.join(10)
            assert worker.exitcode is not None
        note = say(chat, "Did that go through?", "async")
        assert (CUT in note) == kill_owner
        assert stored(chat)[0].status == (RunStatus.error if kill_owner else RunStatus.running)
        if not kill_owner:
            finish.set()
            worker.join(15)
            assert worker.exitcode == 0
            assert stored(chat)[0].status == RunStatus.completed
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join(10)


@pytest.mark.parametrize("owner", [None, "invalid", "0" * 32 + "." + "1" * 32])
def test_unverifiable_owner_is_left_running(owner):
    run = a_run("old", RunStatus.running)
    run.checkpoint_owner = owner
    assert cut_ids([run]) == []


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_checkpoint_taken_over_after_the_session_read_is_preserved(chat, mode):  # noqa: F811
    from agno.run._checkpoint_owner import checkpoint_owner

    cut(chat, "First message", mode)
    loaded = chat.db.get_session(session_id="chat", session_type=SessionType.TEAM)
    (newer,) = stored(chat)
    newer.checkpoint_owner = checkpoint_owner()
    chat.db.upsert_run(run=newer, session_id="chat", user_id="alice", run_index=0)
    turns = InterruptedTurns(lambda: chat.os.manager)
    second = RunContext(run_id="second", session_id="chat", user_id="alice")
    note = turns.read(second, loaded) if mode == "sync" else asyncio.run(turns.aread(second, loaded))
    assert note is None
    assert stored(chat)[0].status == RunStatus.running


def resume(chat, run_id, mode, **options):  # noqa: F811
    return resume_component(chat.os.manager, mode, run_id=run_id, **options)


def resume_component(component, mode, **options):
    kwargs = dict(session_id="chat", user_id="alice", **options)
    with authorization_scope(lambda: person(None)):
        if mode == "sync":
            return component.continue_run(**kwargs)
        if mode == "sync stream":
            return list(component.continue_run(stream=True, **kwargs))
        if mode == "async":
            return asyncio.run(component.acontinue_run(**kwargs))

        async def consume():
            return [
                event async for event in component.acontinue_run(stream=True, background=mode == "background", **kwargs)
            ]

        return asyncio.run(consume())


@pytest.mark.parametrize("mode", [*MODES, "background"])
def test_a_lost_checkpoint_claim_preserves_the_winning_answer(chat, mode):  # noqa: F811
    cut(chat, "First question", "sync")
    (first,) = stored(chat)
    update = chat.db.update_run_if_matches

    def finish_before_claim(**claim):
        assert update(
            **{**claim, "fields": {"status": "COMPLETED", "content": "Winning answer", "checkpoint_owner": None}}
        )
        return update(**claim)

    model = Scripted()
    chat.os.manager.model = model
    with patch.object(chat.db, "update_run_if_matches", side_effect=finish_before_claim) as claim:
        with pytest.raises(RunNotContinuableError, match="checkpoint changed"):
            resume(chat, first.run_id, mode)
    claim.assert_called_once()
    assert not model.requests
    (winner,) = stored(chat)
    assert (winner.status, winner.content) == (RunStatus.completed, "Winning answer")


@pytest.mark.parametrize("mode", MODES)
def test_recovery_precedes_history_selection(chat, mode):  # noqa: F811
    chat.os.manager.num_history_runs = 1
    say(chat, "Use pounds for the estimate", mode)
    cut(chat, "Estimate the budget", mode)
    model = Scripted()
    assert CUT in say(chat, "What estimate should I use?", mode, model=model)
    assert [content for role, content, old in model.requests[0] if role == "user" and old] == [
        "Use pounds for the estimate"
    ]


def test_abandoned_continue_stream_leaves_checkpoint_available(chat):  # noqa: F811
    cut(chat, "First question", "sync")
    (first,) = stored(chat)
    stream = chat.os.manager.continue_run(run_id=first.run_id, session_id="chat", user_id="alice", stream=True)
    stream.close()
    assert stored(chat)[0].checkpoint_owner == first.checkpoint_owner
    assert CUT in say(chat, "Did it finish?", "sync")


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_checkpoint_without_a_verifiable_worker_cannot_be_taken_over(chat, mode):  # noqa: F811
    chat.os.manager.model = KilledAfter()
    with (
        patch("agno.run._checkpoint_owner.checkpoint_owner", return_value=None),
        pytest.raises(Killed),
    ):
        turn(chat.os.manager, "First question", mode)
    (first,) = stored(chat)
    model = Scripted()
    chat.os.manager.model = model
    with pytest.raises(RunNotContinuableError, match="owner"):
        resume(chat, first.run_id, mode)
    assert not model.requests
    assert say(chat, "Second question", mode) == ""
    assert stored(chat)[0].status == RunStatus.running


@pytest.mark.parametrize("mode", [*MODES, "background"])
def test_reported_interruption_can_have_only_one_continuation(chat, mode):  # noqa: F811
    import multiprocessing

    cut(chat, "Original request", "sync")
    assert CUT in say(chat, "What happened?", "sync")
    first = stored(chat)[0]
    ctx = multiprocessing.get_context("spawn")
    entered, finish = ctx.Event(), ctx.Event()
    worker = ctx.Process(target=_hold_worker_turn, args=(chat.db.db_file, entered, finish, first.run_id))
    worker.start()
    try:
        assert entered.wait(30)
        claimed = stored(chat)[0]
        assert claimed.status == RunStatus.running and claimed.checkpoint_owner
        model = Scripted()
        chat.os.manager.model = model
        with pytest.raises(RunNotContinuableError):
            resume(chat, first.run_id, mode)
        assert not model.requests
        finish.set()
        worker.join(15)
        assert worker.exitcode == 0
        assert stored(chat)[0].status == RunStatus.completed
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join(10)


@pytest.mark.parametrize("mode", [*MODES, "background"])
@pytest.mark.parametrize("reported", [False, True])
def test_setup_failure_restores_the_previous_checkpoint(chat, mode, reported):  # noqa: F811
    cut(chat, "Original request", "sync")
    if reported:
        assert CUT in say(chat, "What happened?", "sync")
    first = stored(chat)[0]
    chat.os.manager.model = Scripted()
    with patch("agno.team._tools._determine_tools_for_model", side_effect=ValueError("tool setup failed")):
        if mode == "background":
            assert any("tool setup failed" in frame for frame in resume(chat, first.run_id, mode))
        else:
            with pytest.raises(ValueError, match="tool setup failed"):
                resume(chat, first.run_id, mode)
    restored = stored(chat)[0]
    assert (restored.status, restored.checkpoint_owner, restored.content) == (
        first.status,
        first.checkpoint_owner,
        first.content,
    )
    assert not chat.os.manager.model.requests
    resume(chat, first.run_id, mode)
    assert stored(chat)[0].status == RunStatus.completed


def test_refused_http_stream_keeps_the_live_run_open(chat):  # noqa: F811
    from agno.os.event_streams import get_event_stream
    from agno.os.routers.teams.router import team_continue_response_streamer
    from agno.run._checkpoint_owner import checkpoint_owner

    cut(chat, "Original request", "sync")
    (first,) = stored(chat)
    first.checkpoint_owner = checkpoint_owner(chat.db)
    chat.db.upsert_run(run=first, session_id="chat", user_id="alice", run_index=0)

    async def check():
        stream = get_event_stream()
        await stream.register_run(first.run_id, RunStatus.running)
        with authorization_scope(lambda: person(None)):
            frames = [
                frame
                async for frame in team_continue_response_streamer(
                    chat.os.manager, first.run_id, [], session_id="chat", user_id="alice"
                )
            ]
        assert any("owner may still be running" in frame for frame in frames)
        assert await stream.get_run_status(first.run_id) == RunStatus.running
        assert stored(chat)[0].status == RunStatus.running

    asyncio.run(check())


@pytest.mark.parametrize("mode", MODES)
def test_continuation_rebuilds_the_person_and_linked_work_context(chat, mode):  # noqa: F811
    from tests.unit.os.test_super_agent_linked_work import added_by_agentos

    setup_team = chat.os.manager.deep_copy()
    setup_team.model = Scripted([("add_company_task", {**ADD, "start": False})])
    turn(setup_team, "Add the task", "async")
    task = chat.db.get_tasks(limit=1)[0][0]
    cut(chat, "What work have I started?", mode)
    interrupted = stored(chat)[-1]
    model = Scripted()
    chat.os.manager.model = model
    resume(chat, interrupted.run_id, mode)
    (note,) = added_by_agentos(model.requests[0])
    assert "Who you are talking to" in note and task["id"] in note
    assert [text for role, text, old in model.requests[0] if role == "user" and not old] == [
        note,
        "What work have I started?",
    ]
    assert stored(chat)[-1].status == RunStatus.completed
    assert note not in [message.content for message in stored(chat)[-1].messages]


@pytest.mark.parametrize("retry", [False, True])
def test_model_failure_keeps_the_interrupted_turn_and_its_task_receipt(chat, retry):  # noqa: F811
    from tests.unit.os.test_super_agent_linked_work import added_by_agentos

    class UnavailableOnce(Scripted):
        def invoke(self, messages, tools=None, **kwargs):
            first = not self.requests
            response = super().invoke(messages, tools=tools, **kwargs)
            if first:
                raise RuntimeError("Model temporarily unavailable")
            return response

    cut(chat, "Add the task", "async", calls=[("add_company_task", {**ADD, "start": False})])
    task = chat.db.get_tasks(limit=1)[0][0]
    model = UnavailableOnce()
    chat.os.manager.model = model
    chat.os.manager.retries = int(retry)
    chat.os.manager.delay_between_retries = 0
    result = turn(chat.os.manager, "Did it go through?", "async")
    if not retry:
        assert result.status == RunStatus.error
        result = turn(chat.os.manager, "Did it go through?", "async")
    assert result.status == RunStatus.completed
    assert len(model.requests) == 2
    for request in model.requests:
        (note,) = added_by_agentos(request)
        assert CUT in note
        assert f"Recorded as added, started or read by it before it was cut: Task {task['id']}" in note
    assert say(chat, "Thanks", "async") == ""


@pytest.mark.parametrize("already_subscribed", [False, True])
def test_resume_stream_replays_a_recovered_turn_as_terminal(chat, monkeypatch, already_subscribed):  # noqa: F811
    import json

    import fakeredis

    from agno.os import event_streams
    from agno.os.routers.teams.router import _resume_stream_generator

    cut(chat, "Generate the report", "sync")
    (run,) = stored(chat)

    async def reconnect():
        stream = event_streams.RedisEventStream(fakeredis.FakeAsyncRedis(), block_ms=30)
        monkeypatch.setattr(event_streams, "_event_stream", stream)
        monkeypatch.setattr("agno.os.utils._TAIL_IDLE_RECHECK_SECONDS", 0.08)
        await stream.register_run(run.run_id, RunStatus.running)
        response = _resume_stream_generator(chat.os.manager, run.run_id, None, "chat", "alice")
        try:
            if already_subscribed:
                assert "event: subscribed" in await response.__anext__()
            chat.os.manager.model = Scripted()
            await chat.os.manager.arun("What happened?", session_id="chat", user_id="alice")
            assert stored(chat)[0].status == RunStatus.error
            frame = await response.__anext__()
            assert json.loads(frame.split("data: ", 1)[1])["status"] == "ERROR"
            with pytest.raises(StopAsyncIteration):
                await asyncio.wait_for(response.__anext__(), timeout=1)
        finally:
            await response.aclose()

    asyncio.run(reconnect())


def test_continuation_sends_fresh_context_after_a_chained_tool_result(chat, monkeypatch):  # noqa: F811
    from tests.unit.os.test_super_agent_linked_work import capture_responses

    invoke = KilledAfter.invoke

    def tool_call_with_response_id(self, *args, **kwargs):
        response = invoke(self, *args, **kwargs)
        response.provider_data = {"response_id": "resp_tool_call"}
        return response

    monkeypatch.setattr(KilledAfter, "invoke", tool_call_with_response_id)
    worker = SimpleNamespace(os=SimpleNamespace(manager=chat.os.manager.deep_copy()))
    cut(worker, "Add the task", "async", calls=[("add_company_task", {**ADD, "start": False})])
    (interrupted,) = stored(chat)
    task = chat.db.get_tasks(limit=1)[0][0]
    model, client, requests = capture_responses()
    chat.os.manager.model = model
    with client:
        resume(chat, interrupted.run_id, "sync")
    (request,) = requests
    assert request["previous_response_id"] == "resp_tool_call"
    tool_result, context = request["input"]
    assert tool_result["type"] == "function_call_output"
    assert context["role"] == "user" and "Who you are talking to" in context["content"]
    assert task["id"] in context["content"]


@pytest.mark.parametrize("mode", [*MODES, "background"])
def test_resume_from_an_early_snapshot_keeps_completed_tools(tmp_path, mode):
    db = SqliteDb(db_file=str(tmp_path / "snapshot.db"))
    observed, actions = [], []

    def record_action() -> str:
        """Record the requested action."""
        actions.append("done")
        return "recorded"

    class SnapshotThenCrash(KilledAfter):
        def invoke(self, messages, tools=None, **kwargs):
            if not observed:
                observed.append(db.get_run("target"))
            return super().invoke(messages, tools=tools, **kwargs)

    script = [("record_action", {})]
    manager = AgentOS(
        db=db,
        manager=OSManager(model=SnapshotThenCrash(script), tools=[record_action], access_docs=False),
        telemetry=False,
    ).manager
    try:
        with patch("agno.run._checkpoint_owner.checkpoint_owner", return_value=EXITED_OWNER), pytest.raises(Killed):
            turn(manager, "Record the action", "sync", run_id="target")
        assert not observed[0].tools and db.get_run("target").tools
        manager.model = Scripted(script)
        resume_component(manager, mode, run_response=observed[0])
        assert actions == ["done"]
        assert db.get_run("target").status == RunStatus.completed
    finally:
        db.close()


@pytest.mark.parametrize("mode", ["async", "async stream"])
def test_invalid_model_response_releases_the_resumed_checkpoint(chat, mode):  # noqa: F811
    class Invalid(Scripted):
        def invoke(self, *args, **kwargs):
            raise ValueError("invalid model response")

    cut(chat, "Generate report", "sync")
    (interrupted,) = stored(chat)
    chat.os.manager.model = Invalid()
    resume(chat, interrupted.run_id, mode)
    saved = chat.db.get_run(interrupted.run_id)
    assert saved.status == RunStatus.error and saved.checkpoint_owner is None
    assert "invalid model response" in saved.content
    chat.os.manager.model = Scripted()
    resume(chat, interrupted.run_id, mode)
    assert chat.db.get_run(interrupted.run_id).status == RunStatus.completed


def test_manager_on_redis_persists_completed_chat_without_starting_unclaimable_runs():
    import fakeredis

    from agno.db.redis import RedisDb

    db = RedisDb(redis_client=fakeredis.FakeRedis(decode_responses=True), db_prefix="chat")
    manager = AgentOS(db=db, manager=OSManager(model=Scripted(), access_docs=False), telemetry=False).manager
    turn(manager, "First ordinary message", "sync", run_id="completed")
    manager.model = KilledAfter()
    with pytest.raises(Killed):
        turn(manager, "Interrupted message", "sync", run_id="interrupted")
    assert db.get_run("completed").status == RunStatus.completed
    assert db.get_run("interrupted") is None
