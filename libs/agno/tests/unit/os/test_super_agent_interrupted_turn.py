"""A Super Agent turn on the durable queue whose worker is lost is failed by the queue's sweep, and the
next turn of the conversation is told what was cut. Nothing here marks a run by hand: a worker claims the
turn and is killed, and the real sweep fails it."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from agno.db.base import SessionType
from agno.db.schemas.scheduler import FINISHED_WORK_REPORT_METADATA_KEY
from agno.os.job_queue import WORKER_LOST_REPLY, QueueWorker
from agno.os.manager.finished_work import FINISHED_WORK_LABEL
from agno.os.manager.interrupted_turn import InterruptedTurns, _cut_turns
from agno.os.manager.linked_work import LINKED_WORK_KEY
from agno.os.manager.person import Person, TurnContext
from agno.registry._reserved import MANAGER_TEAM_ID
from agno.run import RunContext
from agno.run.authorization import authorization_scope
from agno.run.base import RunErrorCause, RunStatus
from agno.run.team import TeamRunInput, TeamRunOutput
from tests.unit.os.test_company_decision_tools import (
    chat,  # noqa: F401
    person,
)
from tests.unit.os.test_mini_agent_tasks import SCOPES, headers
from tests.unit.os.test_queue_worker_lost_cause import stopped
from tests.unit.os.test_super_agent_linked_work import ADD, Scripted

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

CUT = "from the person that got no reply (from AgentOS, not written by the person)"
UNLISTED = "may exist and is not listed here"
NOTHING_RECORDED = "No Task or background run is recorded as added, started, acted on or read by it."
SAVED = "Tools with a call that returned before it was cut, whose results are not in this conversation: "
MODES = ["queued", "sync", "async"]
TURN_SCOPES = SCOPES + [f"teams:{MANAGER_TEAM_ID}:run"]


@pytest.fixture(autouse=True)
def scripted_models_are_sent_the_note(monkeypatch):
    from agno.os.manager import linked_work

    monkeypatch.setattr(linked_work, "_delivers", lambda model: True)


class Killed(BaseException):
    """The server process is killed: no handler of the run stores anything."""


class KilledAfter(Scripted):
    """Calls the scripted tools, then the process is killed while the model is asked again."""

    def invoke(self, messages, tools=None, **kwargs):
        if sum(1 for message in messages if message.role == "tool" and not message.from_history) >= len(self.script):
            raise Killed()
        return super().invoke(messages, tools, **kwargs)


class Stalled(Scripted):
    """Calls the scripted tools, then never answers: the turn is still running when its server is stopped."""

    stalled = False

    async def ainvoke(self, *args, **kwargs):
        messages = kwargs.get("messages") or args[0]
        if sum(1 for message in messages if message.role == "tool" and not message.from_history) >= len(self.script):
            self.stalled = True
            await asyncio.sleep(3600)
        return await super().ainvoke(*args, **kwargs)


class Down(Scripted):
    def invoke(self, messages, tools=None, **kwargs):
        raise RuntimeError("The model is down")


def submit(chat, message, session="chat"):  # noqa: F811
    """The person sends a message as a background run: the durable queue accepts it."""
    form = {"message": message, "session_id": session, "background": "true", "stream": "false"}
    response = chat.client.post(f"/teams/{MANAGER_TEAM_ID}/runs", data=form, headers=headers(TURN_SCOPES))
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def lose_worker(chat, calls=()):  # noqa: F811
    """A worker claims the next queued turn and its process is killed after the scripted tool calls."""
    chat.os.manager.model = KilledAfter(calls)
    queue = chat.queue

    async def claim_and_die():
        doomed = QueueWorker(
            queue.store, queue.resolve_component, queue.config, worker_id="lost-worker", authorization_app=chat.app
        )
        doomed._company_db = doomed._company_schedule_db = chat.db
        job = await queue.store.claim_job("lost-worker", queue.config.lock_grace_seconds)
        assert job is not None
        with pytest.raises(Killed):
            await doomed._execute_claimed(job)
        return job["id"]

    return asyncio.run(claim_and_die())


def sweep(chat, run_id):  # noqa: F811
    """The lost worker's lease goes stale and the sweep of a live worker finds it."""
    chat.queue.store._jobs[run_id]["locked_at"] -= 1000
    asyncio.run(chat.queue._sweep_exhausted())


def stop_server(chat, calls=()):  # noqa: F811
    """A worker is running the next queued turn when its server is stopped: the drain cancels the turn."""
    model = Stalled(calls)
    chat.os.manager.model = model
    return stopped(chat, model)


def cut(chat, message, calls=(), session="chat"):  # noqa: F811
    run_id = submit(chat, message, session)
    assert lose_worker(chat, calls) == run_id
    sweep(chat, run_id)
    return run_id


def claim_and_run(chat, model=None):  # noqa: F811
    """A live worker claims the next queued turn and runs it. Returns its run id, or None when none can run."""
    chat.os.manager.model = model or Scripted()

    async def run():
        job = await chat.queue.store.claim_job(chat.queue.worker_id, chat.queue.config.lock_grace_seconds)
        if job is None:
            return None
        await chat.queue._execute_claimed(job)
        return job["id"]

    return asyncio.run(run())


def note_in(model, message):
    """The note about cut turns the model was sent before the person's message ('' for none)."""
    notes = set()
    for request in model.requests:
        fresh = [str(content) for role, content, old in request if role == "user" and not old]
        # One context message right before the person's own, which is sent as they wrote it.
        assert len(fresh) == 2 and fresh[-1] == message
        # The head, then the note, then the work, each after an empty line.
        notes.add(fresh[0].split("\n\n", 1)[1] if CUT in fresh[0] else "")
    assert len(notes) == 1, notes
    return notes.pop()


def say(chat, message, mode="queued", session="chat", model=None):  # noqa: F811
    """One turn that ends: the note about cut turns its model was sent ('' for none)."""
    model = model or Scripted()
    if mode == "queued":
        run_id = submit(chat, message, session)
        assert claim_and_run(chat, model) == run_id
    else:
        chat.os.manager.model = model
        with authorization_scope(lambda: person(None)):
            if mode == "sync":
                chat.os.manager.run(message, user_id="alice", session_id=session)
            else:
                asyncio.run(chat.os.manager.arun(message, user_id="alice", session_id=session))
    return note_in(model, message)


def stored(chat, session="chat"):  # noqa: F811
    """The conversation's own turns as the database holds them, oldest first."""
    found = chat.db.get_session(session_id=session, session_type=SessionType.TEAM)
    return [run for run in (found.runs if found is not None else None) or [] if run.parent_run_id is None]


# ----------------------------------------------------------------- what the sweep leaves


def test_super_agent_saves_its_state_after_each_tool_batch(chat):  # noqa: F811
    assert chat.os.manager.checkpoint == "tool-batch"


def test_a_turn_whose_worker_is_lost_is_failed_with_the_cause_and_a_plain_reply(chat):  # noqa: F811
    run_id = cut(chat, "Research the reminder rules and wait")
    (run,) = stored(chat)
    assert (run.status, run.error_cause, run.content) == (
        RunStatus.error,
        RunErrorCause.worker_lost,
        WORKER_LOST_REPLY,
    )
    assert run.input.input_content == "Research the reminder rules and wait"
    ticket = asyncio.run(chat.queue.store.get_job(run_id))
    assert ticket["status"] == "failed" and ticket["error"].startswith("Worker lost and attempt budget exhausted")
    assert "QueueConfig.max_attempts" in ticket["error"]


def test_the_work_a_cut_turn_added_is_on_its_stored_run(chat):  # noqa: F811
    cut(chat, "Add the Task, then research", calls=[("add_company_task", {**ADD, "start": False})])
    (run,) = stored(chat)
    (entry,) = run.session_state[LINKED_WORK_KEY]
    assert entry["kind"] == "task" and entry["receipt_in"] == run.run_id
    assert run.error_cause is RunErrorCause.worker_lost


# ----------------------------------------------------------------- the next turn


@pytest.mark.parametrize("mode", MODES)
def test_the_next_turn_is_told_what_was_cut_and_nothing_is_written_to_the_cut_turn(chat, mode):  # noqa: F811
    cut(chat, 'Research the "reminder" rules\nand wait')
    before = stored(chat)[0].to_dict()
    note = say(chat, "Did that go through?", mode)
    assert note.startswith("A message " + CUT)
    # One line, and the person's text cannot close the quotes around it.
    assert "\"Research the 'reminder' rules and wait\"" in note
    assert NOTHING_RECORDED in note and UNLISTED in note
    assert "Nothing was run again." in note and "Do not ask them what it was." in note
    first, second = stored(chat)
    assert first.to_dict() == before
    assert second.status == RunStatus.completed
    # The note is sent and never stored: the stored turn holds the person's message as they wrote it.
    assert [m.content for m in second.messages if m.role == "user"] == ["Did that go through?"]


def test_the_note_names_the_task_the_cut_turn_added_and_does_not_add_it_again(chat):  # noqa: F811
    cut(chat, "Add the Task, then research", calls=[("add_company_task", {**ADD, "start": False})])
    (task,), _ = chat.db.get_tasks(limit=10)
    model = Scripted()
    note = say(chat, "Did that go through?", model=model)
    assert f"Recorded as added, started, acted on or read by it before it was cut: Task {task['id']}." in note
    assert UNLISTED in note
    # The work block under it gives the Task's state now.
    assert f'- Task "Draft the notes" (id {task["id"]}' in note
    assert chat.db.get_tasks(limit=10)[1] == 1


def test_the_note_names_the_tools_whose_results_the_cut_turn_saved(chat):  # noqa: F811
    cut(chat, "List the Goals, then research", calls=[("list_company_goals", {})])
    note = say(chat, "Did that go through?")
    assert SAVED + "list_company_goals." in note
    assert NOTHING_RECORDED in note and UNLISTED in note


def test_the_note_does_not_name_a_tool_whose_call_failed_or_does_not_exist(chat):  # noqa: F811
    calls = [("get_company_goal", {}), ("list_all_goals", {}), ("list_company_goals", {})]
    cut(chat, "List the Goals, then research", calls=calls)
    (run,) = stored(chat)
    assert [(tool.tool_name, bool(tool.tool_call_error)) for tool in run.tools] == [
        ("get_company_goal", True),
        ("list_company_goals", False),
    ]
    note = say(chat, "Did that go through?")
    assert SAVED + "list_company_goals." in note
    assert "get_company_goal" not in note and "list_all_goals" not in note


def test_work_started_in_the_tool_batch_the_worker_died_in_is_not_on_record(chat, monkeypatch):  # noqa: F811
    from agno.os.manager import company_tasks

    link = company_tasks.link_task

    # The process is killed after the Task is added and before the results of its tool batch are saved.
    def linked_then_killed(*args, **kwargs):
        link(*args, **kwargs)
        raise Killed()

    run_id = submit(chat, "Add the Task, then research")
    with monkeypatch.context() as patched:
        patched.setattr(company_tasks, "link_task", linked_then_killed)
        lose_worker(chat, calls=[("add_company_task", {**ADD, "start": False})])
    sweep(chat, run_id)
    assert chat.db.get_tasks(limit=10)[1] == 1
    note = say(chat, "Did that go through?")
    # The record does not hold the Task, and the note says work may exist that it does not list.
    assert NOTHING_RECORDED in note and UNLISTED in note
    assert "Work started from this conversation" not in note


def test_a_turn_cut_by_a_graceful_stop_is_failed_with_its_cause_and_named_to_the_next_turn(chat):  # noqa: F811
    run_id = submit(chat, "Add the task for the docs")
    assert stop_server(chat, [("add_company_task", {**ADD, "start": False})]) == run_id
    run = chat.db.get_run(run_id)
    assert (run.status, run.error_cause, run.content) == (
        RunStatus.error,
        RunErrorCause.worker_shutdown,
        WORKER_LOST_REPLY,
    )
    ticket = asyncio.run(chat.queue.store.get_job(run_id))
    assert (ticket["status"], ticket["error"]) == ("failed", "interrupted by worker shutdown")
    task = run.session_state[LINKED_WORK_KEY][0]["id"]
    note = say(chat, "Did that go through?")
    assert CUT in note and '"Add the task for the docs"' in note and f"Task {task}" in note


def test_once_a_later_turn_ends_the_cut_turn_is_not_named_again(chat):  # noqa: F811
    cut(chat, "Research and wait")
    assert say(chat, "Did that go through?")
    assert say(chat, "Thanks") == ""
    assert [run.status for run in stored(chat)] == [RunStatus.error, RunStatus.completed, RunStatus.completed]


def test_turns_cut_in_a_row_are_named_newest_first_and_at_most_three(chat):  # noqa: F811
    for request in ("First request", "Second request", "Third request", "Fourth request"):
        cut(chat, request)
    note = say(chat, "What happened?")
    assert note.startswith("Messages " + CUT)
    assert note.index('"Fourth request"') < note.index('"Third request"') < note.index('"Second request"')
    assert '"First request"' not in note


@pytest.mark.parametrize("mode", MODES)
def test_a_turn_that_failed_for_another_reason_is_not_named(chat, mode):  # noqa: F811
    run_id = submit(chat, "Research and wait")
    assert claim_and_run(chat, Down()) == run_id
    (failed,) = stored(chat)
    assert failed.status == RunStatus.error and failed.error_cause is None
    assert say(chat, "Did that go through?", mode) == ""


def test_a_later_turn_that_failed_does_not_stand_for_an_answer(chat):  # noqa: F811
    cut(chat, "Research and wait")
    run_id = submit(chat, "Did that go through?")
    assert claim_and_run(chat, Down()) == run_id
    note = say(chat, "Hello?")
    assert '"Research and wait"' in note and '"Did that go through?"' not in note


# ----------------------------------------------------------------- when the note can appear


def test_with_queue_per_session_the_next_message_waits_for_the_sweep_and_is_told_on_its_first_turn(chat):  # noqa: F811
    assert chat.queue.queue_per_session
    first = submit(chat, "Research and wait")
    lose_worker(chat)
    # The person writes again before the sweep: their message waits behind the lost turn.
    second = submit(chat, "Did that go through?")
    assert claim_and_run(chat) is None
    assert stored(chat)[1].status == RunStatus.pending
    sweep(chat, first)
    model = Scripted()
    assert claim_and_run(chat, model) == second
    assert '"Research and wait"' in note_in(model, "Did that go through?")


def test_without_queue_per_session_a_message_answered_before_the_sweep_is_not_told(chat):  # noqa: F811
    chat.queue.config = replace(chat.queue.config, queue_per_session=False)
    first = submit(chat, "Research and wait")
    lose_worker(chat, calls=[("add_company_task", {**ADD, "start": False})])
    # The lost turn still reads as running, so the next message runs beside it and is told nothing.
    second = submit(chat, "Did that go through?")
    model = Scripted()
    assert claim_and_run(chat, model) == second
    assert note_in(model, "Did that go through?") == ""
    # The unfinished turn is not history either: no half of it is sent.
    assert not [content for request in model.requests for _, content, old in request if old]
    sweep(chat, first)
    assert stored(chat)[0].error_cause is RunErrorCause.worker_lost
    # That answer ended after the cut turn, so later turns take the cut turn as told.
    assert say(chat, "And now?") == ""


def test_without_queue_per_session_a_message_sent_after_the_sweep_is_told(chat):  # noqa: F811
    chat.queue.config = replace(chat.queue.config, queue_per_session=False)
    cut(chat, "Research and wait")
    assert '"Research and wait"' in say(chat, "Did that go through?")


# ----------------------------------------------------------------- which stored runs count as cut


def a_run(run_id, status, text="Hello", lost=True, **fields):
    cause = RunErrorCause.worker_lost if lost and status == RunStatus.error else None
    return TeamRunOutput(
        run_id=run_id,
        team_id="superagent",
        status=status,
        input=TeamRunInput(input_content=text),
        error_cause=cause,
        **fields,
    )


def cut_ids(runs, current="now"):
    session = SimpleNamespace(runs=runs)
    return [run.run_id for run in _cut_turns(session, RunContext(run_id=current, session_id="chat"), "superagent")]


def test_only_runs_the_queue_failed_for_a_lost_worker_are_cut():
    runs = [
        a_run("lost", RunStatus.error),
        a_run("failed", RunStatus.error, lost=False),
        a_run("cancelled", RunStatus.cancelled),
        a_run("running", RunStatus.running),
        a_run("pending", RunStatus.pending),
    ]
    assert cut_ids(runs) == ["lost"]
    # A cause left on a run that is no longer failed does not count.
    stale = a_run("stale", RunStatus.completed)
    stale.error_cause = RunErrorCause.worker_lost
    assert cut_ids([stale]) == []


def test_the_run_being_built_is_not_its_own_cut_turn():
    assert cut_ids([a_run("now", RunStatus.error)]) == []


def test_a_finished_work_report_and_a_members_run_are_not_the_persons_turns():
    runs = [
        a_run("report", RunStatus.error, text=FINISHED_WORK_LABEL + ". Work ended."),
        a_run("marked", RunStatus.error, metadata={FINISHED_WORK_REPORT_METADATA_KEY: {"kind": "task"}}),
        a_run("member", RunStatus.error, parent_run_id="a"),
        TeamRunOutput(
            run_id="other-team", team_id="crew", status=RunStatus.error, error_cause=RunErrorCause.worker_lost
        ),
    ]
    assert cut_ids(runs) == []


def test_a_saved_turn_is_a_report_only_by_its_mark_and_an_unsaved_one_by_its_label():
    label = FINISHED_WORK_LABEL + ". Work ended."
    runs = [
        # Killed before its first save: nothing but the label says AgentOS wrote it.
        a_run("unsaved-report", RunStatus.error, text=label),
        # The person pasted a report, and their turn was saved before it was cut.
        a_run("pasted", RunStatus.error, text=label, metadata={"_agno": {"internal": True, "id": "superagent"}}),
    ]
    assert cut_ids(runs) == ["pasted"]


def test_the_search_stops_at_the_last_turn_that_ended_and_a_report_is_not_such_a_turn():
    runs = [
        a_run("told", RunStatus.error),
        a_run("answered", RunStatus.completed),
        a_run("older", RunStatus.error),
        a_run("report", RunStatus.completed, text=FINISHED_WORK_LABEL + ". Work ended."),
        a_run("newer", RunStatus.error),
    ]
    assert cut_ids(runs) == ["newer", "older"]


@pytest.mark.parametrize("mode", ["sync", "async"])
def test_a_finished_work_report_is_told_nothing(mode):
    team = SimpleNamespace(id="superagent")
    session = SimpleNamespace(runs=[a_run("a", RunStatus.error)], session_id="chat", user_id="alice")
    turns = InterruptedTurns(lambda: team)

    def read(run_context):
        return turns.read(run_context, session) if mode == "sync" else asyncio.run(turns.aread(run_context, session))

    report = RunContext(run_id="now", session_id="chat", metadata={FINISHED_WORK_REPORT_METADATA_KEY: True})
    assert read(report) is None
    assert CUT in read(RunContext(run_id="now", session_id="chat"))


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
