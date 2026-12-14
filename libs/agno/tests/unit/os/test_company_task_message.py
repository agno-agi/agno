"""A person's message to a Task that has run: back to Ready and started again in one step, with no pause."""

import asyncio
import json
import threading

import pytest
from fastapi import HTTPException

from agno.company.execution import _automatic_task, _review_feedback, _task_input
from agno.company.manager import CompanyManager
from agno.company.routines import _CompanyScheduleExecutor
from agno.db.schemas.scheduler import SCHEDULED_RUN_METADATA_KEY
from agno.db.schemas.tasks import task_needs_input, task_run_id
from agno.os.manager import company_tasks
from agno.os.manager.company_tasks import CompanyTaskTools, _user_isolation
from agno.os.manager.linked_work import _LISTED, LINKED_WORK_KEY, LinkedWork, _task_phase
from agno.os.manager.prompts import COMPANY_INSTRUCTIONS
from agno.os.routers.company.runs import _TaskStarter
from agno.registry._reserved import MINI_AGENT_ID
from agno.run import RunContext
from agno.run.authorization import AUTHORIZATION_KEY, authorization_scope
from tests.unit.os.test_company_decision_tools import (
    SCOPES,
    SECRET,
    automated_callers,
    build,
    call,
    chat,  # noqa: F401
    context,
    finish,
    headers,
    in_review,
    person,
    records,
    review,
    state,
    system,  # noqa: F401
    without_executor,
)
from tests.unit.os.test_super_agent_linked_work import (
    ADD,
    CHANGED,
    blocks,
    linked,
    only_task,
    say,
    scripted_models_are_sent_the_block,  # noqa: F401
    strict_turn,
    work,
)

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

MESSAGE = "Add a short section on permissions"


@pytest.fixture(autouse=True)
def fresh_run_counts():
    company_tasks._accepted_in_run.clear()
    yield
    company_tasks._accepted_in_run.clear()


def message(agent_os, run_context, task_id, text=MESSAGE, **arguments):
    return call(agent_os, "message_company_task", run_context, task_id=task_id, message=text, **arguments)


def started(client, task_id):
    """Accept a Task for the writer and queue its first run."""
    accepted = client.post(
        f"/company/tasks/{task_id}/transitions",
        json={"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": "writer"},
        headers=headers(),
    )
    assert accepted.status_code == 200, accepted.text
    assert client.post(f"/company/tasks/{task_id}/runs", headers=headers()).status_code == 202


def ended(client, db, queue, task_id, how):
    """Start a Task and settle its run as failed or cancelled, as the queue worker does."""
    started(client, task_id)
    run_id = task_run_id(task_id, 1)

    async def settle():
        job = await queue.store.claim_job(queue.worker_id, queue.config.lock_grace_seconds)
        assert await queue.store.complete_job(run_id, queue.worker_id, job["attempt"], how)

    asyncio.run(settle())
    db.complete_task_run(
        task_id,
        run_id,
        {"run_id": run_id, "status": "ERROR" if how == "failed" else "CANCELLED", "content": "The model failed"},
        expected_transitions=db.get_task(task_id)["transitions"],
    )
    # A run that failed or was cancelled leaves In progress: the Task waits in review with that result.
    assert db.get_task(task_id)["status"] == "in_review"


def fail(db, queue, task_id, attempt):
    """Settle the Task's queued run of this attempt as failed, as the queue worker does."""
    run_id = task_run_id(task_id, attempt)

    async def settle():
        job = await queue.store.claim_job(queue.worker_id, queue.config.lock_grace_seconds)
        assert job is not None and job["id"] == run_id
        assert await queue.store.complete_job(run_id, queue.worker_id, job["attempt"], "failed")

    asyncio.run(settle())
    db.complete_task_run(
        task_id,
        run_id,
        {"run_id": run_id, "status": "ERROR", "content": "The model failed"},
        expected_transitions=db.get_task(task_id)["transitions"],
    )


def sent_input(db, queue, task_id):
    """The queued run of the Task's latest attempt, and the input it was sent."""
    job = asyncio.run(queue.store.get_job(db.get_task(task_id)["job_id"]))
    return job, json.loads(job["payload"]["input"])


def jobs(queue):
    return sorted(queue.store._jobs)


# ----------------------------------------------------------------- what a message does


def test_a_message_to_a_task_in_review_starts_its_next_attempt_with_the_message(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    session = db.get_task(task["id"])["session_id"]

    reply = message(agent_os, context(), task["id"])
    second = task_run_id(task["id"], 2)
    # The receipt names the Task, the attempt and the run.
    assert reply.startswith("Sent the message to 'Draft' as attempt 2"), reply
    assert f"(Task {task['id']}, run {second})" in reply and "is not done" in reply

    saved = db.get_task(task["id"])
    returned, reserved = saved["transitions"][-2:]
    # The return to Ready is this person's act, with the message as its reason.
    assert (returned["from"], returned["target"], returned["reason"]) == ("in_review", "ready", MESSAGE)
    assert returned["user_id"] == "alice" and AUTHORIZATION_KEY in returned
    assert (saved["status"], saved["accepted_by"], saved["executor_id"]) == ("in_progress", "alice", "writer")
    assert reserved["attempt"] == 2 and reserved["requested_from"]["session_id"] == "chat-session"
    # The same session, the next attempt, and the message as a reply to the earlier result.
    job, sent = sent_input(db, queue, task["id"])
    assert job["id"] == second and job["session_id"] == session == saved["session_id"]
    assert sent["review_feedback"] == MESSAGE
    assert sent["previous_result"] == {"status": "COMPLETED", "content": "Draft written"}
    assert "act on review_feedback" in sent["execution_context"]["instructions"]
    assert set(sent) == {"brief", "evidence", "review_feedback", "previous_result", "execution_context"}


@pytest.mark.parametrize("how,status", [("failed", "ERROR"), ("cancelled", "CANCELLED")])
def test_a_message_to_a_task_whose_run_failed_or_was_cancelled_starts_its_next_attempt(system, how, status):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    ended(client, db, queue, task["id"], how)

    reply = message(agent_os, context(), task["id"])
    assert reply.startswith("Sent the message to 'Draft' as attempt 2"), reply
    saved = db.get_task(task["id"])
    returned = saved["transitions"][-2]
    # The run's end moved the Task to review, and the message returns it from there.
    assert (returned["from"], returned["target"], returned["reason"]) == ("in_review", "ready", MESSAGE)
    job, sent = sent_input(db, queue, task["id"])
    assert job["id"] == task_run_id(task["id"], 2) and job["session_id"] == saved["session_id"]
    assert sent["review_feedback"] == MESSAGE
    assert sent["previous_result"] == {"status": status, "content": "The model failed"}


def test_a_return_from_a_failed_run_carries_its_reason_until_an_attempt_reaches_review():
    history = [
        {"from": "ready", "target": "in_progress", "attempt": 1},
        {"from": "in_progress", "target": "ready", "reason": "Use the other key", "ended_run": "run-1"},
    ]
    assert _review_feedback({"transitions": history}) == "Use the other key"
    # The reply is the same whatever the Task's result is now: a queued attempt has none.
    history += [{"from": "ready", "target": "in_progress", "attempt": 2}]
    assert _review_feedback({"transitions": history, "result": None}) == "Use the other key"
    history += [{"from": "in_progress", "target": "in_review", "reason": "Execution completed"}]
    assert _review_feedback({"transitions": history}) is None
    # A start is not a return, and a return that answered no ended run is a note.
    assert _review_feedback({"transitions": history[:1]}) is None
    note = {"from": "in_progress", "target": "ready", "reason": "Hold until Monday"}
    assert _review_feedback({"transitions": [history[0], note], "result": {"status": "ERROR"}}) is None


def withdraw(client, queue, task_id, note):
    """Move the Task's queued attempt back to Ready, as the Company pages do."""
    moved = client.post(
        f"/company/tasks/{task_id}/transitions",
        json={"target": "ready", "reason": note, "executor_type": "agent", "executor_id": "writer"},
        headers=headers(),
    )
    assert moved.status_code == 200, moved.text

    async def refuse():
        # The withdrawn ticket stays live until the worker refuses it, and blocks the next start.
        job = await queue.store.claim_job(queue.worker_id, queue.config.lock_grace_seconds)
        assert await queue.store.complete_job(job["id"], queue.worker_id, job["attempt"], "failed")

    asyncio.run(refuse())


def status_feedback(agent_os, task_id):
    return json.loads(call(agent_os, "get_company_task_status", context(), task_id=task_id)).get("review_feedback")


def test_a_withdrawal_note_never_becomes_a_reply_after_a_later_failure(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    started(client, task["id"])
    withdraw(client, queue, task["id"], "Hold until Monday")
    assert "ended_run" not in db.get_task(task["id"])["transitions"][-1]
    # The next attempt fails. A plain retry is given no reply, and a message is given alone.
    assert "Queued" in call(agent_os, "start_company_task", context(), task_id=task["id"])
    fail(db, queue, task["id"], 2)
    assert _review_feedback(db.get_task(task["id"])) is None
    assert message(agent_os, context(), task["id"], text="Use the other key").startswith("Sent")
    _, sent = sent_input(db, queue, task["id"])
    assert sent["review_feedback"] == "Use the other key"


def test_a_reply_to_a_failed_run_survives_a_withdrawn_attempt_and_shows_in_the_status(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    ended(client, db, queue, task["id"], "failed")
    assert message(agent_os, context(), task["id"], text="Use the other key").startswith("Sent")
    reviewed, returned = db.get_task(task["id"])["transitions"][-3:-1]
    # The step into review records the run that ended without finishing, and the reply answers it.
    assert (reviewed["target"], reviewed["ended_run"]) == ("in_review", task_run_id(task["id"], 1))
    assert (returned["from"], returned["target"]) == ("in_review", "ready")
    # The status shows what the queued run was sent.
    assert db.get_task(task["id"])["result"] is None
    assert status_feedback(agent_os, task["id"]) == "Use the other key"
    # Withdrawing the queued attempt keeps the reply for the attempt started next.
    withdraw(client, queue, task["id"], "Hold until Monday")
    assert "Queued" in call(agent_os, "start_company_task", context(), task_id=task["id"])
    _, sent = sent_input(db, queue, task["id"])
    assert sent["review_feedback"] == "Use the other key"
    assert status_feedback(agent_os, task["id"]) == "Use the other key"
    # The withdrawn attempt left no result, so the reply is not presented as an answer to an empty one.
    assert "previous_result" not in sent
    instructions = sent["execution_context"]["instructions"]
    assert "a person's reply to its last attempt." in instructions and "previous_result" not in instructions


def test_the_note_on_a_withdrawn_queued_attempt_is_not_a_reply(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    started(client, task["id"])
    moved = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "Hold until Monday", "executor_type": "agent", "executor_id": "writer"},
        headers=headers(),
    )
    assert moved.status_code == 200, moved.text
    saved = db.get_task(task["id"])
    assert saved["result"] is None and _review_feedback(saved) is None
    sent = json.loads(asyncio.run(_task_input(CompanyManager(db, agent_os.registry), saved, accepted_execution=True)))
    assert "review_feedback" not in sent and "previous_result" not in sent


def test_a_reply_not_yet_acted_on_is_kept_beside_a_later_one(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    assert message(agent_os, context(), task["id"], text="Add a permissions section").startswith("Sent")
    fail(db, queue, task["id"], 2)
    assert message(agent_os, context(), task["id"], text="Try again, shorter").startswith("Sent")
    _, sent = sent_input(db, queue, task["id"])
    assert sent["review_feedback"] == "Add a permissions section\n\nTry again, shorter"
    assert status_feedback(agent_os, task["id"]) == sent["review_feedback"]
    # Once an attempt reaches review, the next reply stands alone.
    finish(db, queue, task["id"], attempt=3)
    assert _review_feedback(db.get_task(task["id"])) is None
    assert message(agent_os, context(), task["id"], text="Now add an example").startswith("Sent")
    assert sent_input(db, queue, task["id"])[1]["review_feedback"] == "Now add an example"


@pytest.mark.parametrize("origin", ["review", "failed"])
def test_a_return_to_backlog_keeps_the_replies_no_attempt_acted_on(system, origin):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    if origin == "review":
        in_review(client, db, queue, task["id"])
    else:
        ended(client, db, queue, task["id"], "failed")
    accept = {"target": "ready", "executor_type": "agent", "executor_id": "writer"}
    for body in (
        {**accept, "reason": "Use the old draft"},
        {"target": "backlog", "reason": "Rethink"},
        {**accept, "reason": "Approved"},
    ):
        client.post(f"/company/tasks/{task['id']}/transitions", json=body, headers=headers()).raise_for_status()
        if body["reason"] == "Use the old draft":
            assert _review_feedback(db.get_task(task["id"])) == "Use the old draft"
    # The acceptance from Backlog is not a reply, and the one given before it still waits for an attempt.
    saved = db.get_task(task["id"])
    assert (saved["status"], saved["executor_id"]) == ("ready", "writer")
    assert _review_feedback(saved) == "Use the old draft"


def test_a_task_with_no_executor_goes_to_mini_agent(system):  # noqa: F811
    client, db, agent_os, queue = system
    task = without_executor(client, db, queue)
    before = state(db)
    # Mini Agent is the executor, so the person needs its run grant.
    without = context(scopes=[scope for scope in SCOPES if scope != f"agents:{MINI_AGENT_ID}:run"])
    assert message(agent_os, without, task["id"]).startswith("Not done")
    assert state(db) == before

    reply = message(agent_os, context(), task["id"])
    saved = db.get_task(task["id"])
    assert (saved["executor_type"], saved["executor_id"]) == ("agent", MINI_AGENT_ID), reply
    assert any(
        (entry.get("from"), entry.get("target"), entry.get("reason")) == ("in_review", "ready", MESSAGE)
        for entry in saved["transitions"]
    )


# ----------------------------------------------------------------- the stages it refuses


def staged(client, db, queue, stage):
    _, task = records(client)
    if stage == "ready":
        client.post(
            f"/company/tasks/{task['id']}/transitions",
            json={"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": "writer"},
            headers=headers(),
        ).raise_for_status()
    elif stage == "running":
        started(client, task["id"])
    elif stage in ("done", "cancelled"):
        in_review(client, db, queue, task["id"])
        client.post(
            f"/company/tasks/{task['id']}/transitions", json={"target": stage, "reason": "Closed"}, headers=headers()
        ).raise_for_status()
    return task


@pytest.mark.parametrize(
    "stage,sentence",
    [
        ("backlog", "Not sent: 'Draft' is a proposal that has not run. Edit its brief instead."),
        (
            "ready",
            "Not sent: 'Draft' is accepted and not started. Start it with start_company_task: "
            "a reply already recorded on it goes with that run.",
        ),
        (
            "running",
            "Not sent: 'Draft' is still running. Nothing was interrupted and nothing is queued: "
            "the person asks again when its run has ended.",
        ),
        ("done", "Not sent: 'Draft' is done, and a message does not reopen a closed Task."),
        ("cancelled", "Not sent: 'Draft' is cancelled, and a message does not reopen a closed Task."),
    ],
)
def test_a_task_in_another_stage_is_refused_in_one_sentence_and_left_as_it_was(system, stage, sentence):  # noqa: F811
    client, db, agent_os, queue = system
    task = staged(client, db, queue, stage)
    before, queued = state(db), jobs(queue)
    assert message(agent_os, context(), task["id"]) == sentence
    assert state(db) == before and jobs(queue) == queued


def test_a_paused_task_is_told_a_person_must_answer_it_not_to_wait(system):  # noqa: F811
    client, db, agent_os, queue = system
    task = staged(client, db, queue, "running")
    queue.store._jobs[task_run_id(task["id"], 1)]["status"] = "paused"
    before, queued = state(db), jobs(queue)
    reply = message(agent_os, context(), task["id"])
    assert reply == (
        "Not sent: 'Draft' is paused, not running: its run waits for a person to approve or answer it, "
        "and continues once they do. Nothing was sent or queued."
    )
    assert state(db) == before and jobs(queue) == queued


def test_an_empty_message_and_an_unknown_task_send_nothing(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before = state(db)
    assert message(agent_os, context(), task["id"], text="  ") == "Not sent: the message is empty."
    assert message(agent_os, context(), "missing") == "Not sent: Task not found"
    assert state(db) == before


# ----------------------------------------------------------------- who may send one


@pytest.mark.parametrize("caller", ["routine-run", "task-run", "service-account", "scheduler", "automation-tick"])
def test_only_a_person_messages_a_task(system, caller):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before, queued = state(db), jobs(queue)
    token = _automatic_task.set({"id": "task"}) if caller == "automation-tick" else None
    try:
        reply = message(agent_os, automated_callers()[caller], task["id"])
    finally:
        if token is not None:
            _automatic_task.reset(token)
    assert reply.startswith("Not done") and "human" in reply, reply
    assert state(db) == before and jobs(queue) == queued


@pytest.mark.parametrize("mark", ["authority", "metadata"])
def test_a_scheduled_run_messages_no_task(system, mark):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before = state(db)
    caller = context()
    if mark == "authority":
        caller.authorization.scheduled = True
    else:
        caller.metadata = {SCHEDULED_RUN_METADATA_KEY: True}
    reply = message(agent_os, caller, task["id"])
    assert reply.startswith("Not done") and "no person present" in reply, reply
    assert state(db) == before


@pytest.mark.parametrize("authorization", [True, False], ids=["authorization-on", "authorization-off"])
def test_a_run_with_no_authority_messages_only_where_authorization_is_off(tmp_path, authorization):
    client, db, agent_os, queue = build(tmp_path, **({} if authorization else {"authorization": None}))
    try:
        _, task = records(client)
        in_review(client, db, queue, task["id"])
        before = state(db)
        nobody = RunContext(run_id="r", session_id="s", user_id=None, authorization=None)
        reply = message(agent_os, nobody, task["id"])
        if authorization:
            assert "signed-in person" in reply and state(db) == before, reply
        else:
            assert reply.startswith("Sent the message") and state(db) != before, reply
    finally:
        db.close()


def test_isolation_set_on_the_authorization_config_needs_a_signed_in_person(tmp_path):
    from agno.os.config import AuthorizationConfig

    config = AuthorizationConfig(verification_keys=[SECRET], algorithm="HS256", user_isolation=True)
    client, db, agent_os, queue = build(tmp_path, authorization=True, authorization_config=config)
    try:
        _, task = records(client)
        in_review(client, db, queue, task["id"])
        before = state(db)
        assert "signed-in person" in message(agent_os, context(user=None), task["id"])
        assert state(db) == before
    finally:
        db.close()


@pytest.mark.parametrize("missing", ["tasks:write", "wiki:read", "agents:writer:run"])
def test_a_message_needs_the_grants_of_sending_back_and_starting(system, missing):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before, queued = state(db), jobs(queue)
    reply = message(agent_os, context(scopes=[scope for scope in SCOPES if scope != missing]), task["id"])
    assert reply.startswith("Not done"), reply
    assert state(db) == before and jobs(queue) == queued
    assert message(agent_os, context(), task["id"]).startswith("Sent the message")


def test_a_person_messages_their_own_task(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    assert message(agent_os, context(), task["id"]).startswith("Sent the message")
    saved = db.get_task(task["id"])
    assert (saved["user_id"], saved["accepted_by"], saved["transitions"][-1]["started_by"]) == ("alice",) * 3


def test_a_person_messages_a_teammates_task_under_their_own_name_and_authority(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    session = db.get_task(task["id"])["session_id"]
    # Bob reads the Task alice created, and messages the same Task, with or without user isolation.
    bob = context(user="bob")
    bob.session_id, bob.session_state = "bob-chat", {}
    assert json.loads(call(agent_os, "get_company_task_status", bob, task_id=task["id"]))["status"] == "in_review"
    reply = message(agent_os, bob, task["id"])
    assert reply.startswith("Sent the message to 'Draft' as attempt 2"), reply

    saved = db.get_task(task["id"])
    returned, reserved = saved["transitions"][-2:]
    # The Task stays alice's. The return to Ready and the attempt are bob's acts, under bob's permissions.
    assert (saved["user_id"], saved["accepted_by"], saved["status"]) == ("alice", "bob", "in_progress")
    assert (returned["user_id"], returned["reason"]) == ("bob", MESSAGE)
    assert returned[AUTHORIZATION_KEY]["context"]["principal_id"] == "bob"
    assert reserved["attempt"] == 2 and reserved["started_by"] == "bob"
    # The attempt continues the Task's own session, and its end is reported to bob's conversation.
    job, sent = sent_input(db, queue, task["id"])
    assert job["session_id"] == session == saved["session_id"] and sent["review_feedback"] == MESSAGE
    assert reserved["requested_from"]["session_id"] == "bob-chat"
    assert [(item["id"], item["shown"]) for item in bob.session_state[LINKED_WORK_KEY]] == [
        (task["id"], _task_phase(saved))
    ]
    # Bob speaks again while the attempt runs. The Task stays in his conversation's list, so the
    # attempt's end is still reported there.
    reader = LinkedWork(db, _user_isolation(agent_os))
    bob.run_id = "bob-next-turn"
    assert f"(id {task['id']}" in reader.read(bob)
    assert [item["id"] for item in bob.session_state[LINKED_WORK_KEY]] == [task["id"]]
    # The attempt ends, and his next turn is told so.
    finish(db, queue, task["id"], attempt=2)
    bob.run_id = "bob-turn-after-the-end"
    assert CHANGED in reader.read(bob)
    assert [(item["id"], item["shown"]) for item in bob.session_state[LINKED_WORK_KEY]] == [
        (task["id"], _task_phase(db.get_task(task["id"])))
    ]


@pytest.mark.parametrize(
    "missing,words",
    [("tasks:write", "tasks:write"), ("wiki:read", "wiki:read"), ("agents:writer:run", "writer")],
)
def test_a_teammate_who_may_not_change_the_task_is_told_why_and_never_not_found(system, missing, words):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before, queued = state(db), jobs(queue)
    reply = message(agent_os, context(scopes=[scope for scope in SCOPES if scope != missing], user="bob"), task["id"])
    assert reply.startswith("Not done") and words in reply and "not found" not in reply.lower(), reply
    assert "\n" not in reply and state(db) == before and jobs(queue) == queued


def test_a_task_that_does_not_exist_is_not_found_for_anyone(system):  # noqa: F811
    client, db, agent_os, queue = system
    records(client)
    before = state(db)
    for user in ("alice", "bob"):
        assert message(agent_os, context(user=user), "missing") == "Not sent: Task not found"
    assert state(db) == before


def test_an_executor_that_pushes_code_keeps_the_confirmed_path(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before, queued = state(db), jobs(queue)
    monkeypatch.setattr("agno.company.sandbox._is_sandboxed", lambda component: True)
    reply = message(agent_os, context(), task["id"])
    assert reply.startswith("Held for the person's confirmation: agent writer runs in a sandbox"), reply
    # The result names the confirmed step and the run it reviews, so it is taken in the same turn.
    assert "review_company_task with task_title 'Draft', outcome send_back" in reply
    assert f"reviewed_run_id {db.get_task(task['id'])['job_id']}" in reply
    assert state(db) == before and jobs(queue) == queued
    assert review(agent_os, context(), task, "send_back", MESSAGE).startswith("Sent 'Draft'")


def test_context_given_with_a_held_message_is_attached_before_the_send_back(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, earlier = records(client)
    in_review(client, db, queue, earlier["id"])
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    attached = [{"kind": "task", "ref": earlier["id"]}]
    monkeypatch.setattr("agno.company.sandbox._is_sandboxed", lambda component: True)

    reply = message(agent_os, context(), task["id"], context=attached)
    assert "Nothing is attached yet: first call update_company_task_context with the context." in reply
    assert not db.get_task(task["id"]).get("context")
    # Without context the reply does not mention it.
    assert "update_company_task_context" not in message(agent_os, context(), task["id"])
    # Attached to the Task, it goes with the attempt the confirmed send-back starts.
    CompanyManager(db).change_task_context(task["id"], add=attached, user_id="alice")
    assert review(agent_os, context(), task, "send_back", MESSAGE).startswith("Sent 'Draft'")
    assert "Queued" in call(agent_os, "start_company_task", context(), task_id=task["id"])
    _, sent = sent_input(db, queue, task["id"])
    assert sent["review_feedback"] == MESSAGE and "context" in sent


@pytest.mark.parametrize("how", ["failed", "cancelled"])
def test_a_failed_run_of_an_executor_that_pushes_code_takes_the_confirmed_path_too(system, monkeypatch, how):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    # A run that failed or was cancelled leaves its Task in review, where a send-back is confirmed.
    ended(client, db, queue, task["id"], how)
    before, queued = state(db), jobs(queue)
    monkeypatch.setattr("agno.company.sandbox._is_sandboxed", lambda component: True)
    reply = message(agent_os, context(), task["id"])
    assert reply.startswith("Held for the person's confirmation: agent writer runs in a sandbox"), reply
    assert state(db) == before and jobs(queue) == queued
    assert review(agent_os, context(), task, "send_back", MESSAGE).startswith("Sent 'Draft'")
    assert _review_feedback(db.get_task(task["id"])) == MESSAGE


# ----------------------------------------------------------------- context sent with the message


def test_context_given_with_the_message_reaches_the_next_attempt(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, earlier = records(client)
    in_review(client, db, queue, earlier["id"])
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    attached = [{"kind": "task", "ref": earlier["id"]}]

    reply = message(agent_os, context(), task["id"], context=attached)
    assert reply.startswith("Sent the message to 'Draft' as attempt 2"), reply
    saved = db.get_task(task["id"])
    assert [(entry["kind"], entry["ref"], entry["added_by"]) for entry in saved["context"]] == [
        ("task", earlier["id"], "alice")
    ]
    _, sent = sent_input(db, queue, task["id"])
    assert sent["review_feedback"] == MESSAGE and "context" in sent
    assert saved["transitions"][-1]["context_sent"]


@pytest.mark.parametrize(
    "refs,scopes,words",
    [
        ([{"kind": "task", "ref": "no-such-task"}], None, "Task not found"),
        ([{"kind": "file", "ref": "tasks/{task}/missing.md"}], None, "does not exist"),
        ([{"kind": "task", "ref": "{task}"}], [scope for scope in SCOPES if scope != "tasks:read"], "tasks:read"),
    ],
    ids=["missing-task", "missing-file", "unreadable"],
)
def test_refused_context_leaves_the_task_untouched(system, refs, scopes, words):  # noqa: F811
    client, db, agent_os, queue = system
    _, earlier = records(client)
    in_review(client, db, queue, earlier["id"])
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    refs = [{**ref, "ref": ref["ref"].replace("{task}", earlier["id"])} for ref in refs]
    before, queued = state(db), jobs(queue)
    stored = db.get_task(task["id"])
    reply = message(agent_os, context(scopes=scopes), task["id"], context=refs)
    assert reply.startswith("Not done") and words in reply, reply
    assert state(db) == before and jobs(queue) == queued
    assert db.get_task(task["id"]) == stored


# ----------------------------------------------------------------- a start that fails


@pytest.mark.parametrize("failure", [HTTPException(409, "The queue is full"), RuntimeError("The queue is down")])
def test_a_failed_start_leaves_the_task_ready_with_the_message_and_says_so(system, monkeypatch, failure):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    queued = jobs(queue)

    async def refuse(self, *args, **kwargs):
        raise failure

    with monkeypatch.context() as patched:
        patched.setattr(_TaskStarter, "submit", refuse)
        reply = message(agent_os, context(), task["id"])
    assert reply.startswith(f"The message is recorded on 'Draft' (Task {task['id']}), but its run did not start.")
    assert "The queue is" in reply and reply.endswith(
        "It is Ready: start it with start_company_task and the message goes with it."
    )
    assert not reply.startswith("Sent")
    saved = db.get_task(task["id"])
    assert saved["status"] == "ready" and saved["transitions"][-1]["reason"] == MESSAGE
    assert jobs(queue) == queued

    # A second message has no new result to answer; starting it sends the recorded message.
    assert message(agent_os, context(), task["id"], text="Again").startswith("Not sent: 'Draft' is accepted")
    assert "Queued" in call(agent_os, "start_company_task", context(), task_id=task["id"])
    assert sent_input(db, queue, task["id"])[1]["review_feedback"] == MESSAGE


def test_a_start_that_cannot_happen_is_refused_before_the_task_changes(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before = state(db)
    client.app.state.queue_worker = None
    try:
        reply = message(agent_os, context(), task["id"])
    finally:
        client.app.state.queue_worker = queue
    assert reply == "Not done: Company execution requires the durable queue"
    assert state(db) == before


def test_a_task_that_changes_while_the_message_is_sent_is_not_started(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before, queued = state(db), jobs(queue)
    monkeypatch.setattr(type(_TaskStarter(agent_os).manager), "transition_task", lambda self, **fields: None)
    reply = message(agent_os, context(), task["id"])
    assert reply == "Not sent: 'Draft' changed while the message was being sent. Read it again."
    assert state(db) == before and jobs(queue) == queued


def test_a_retry_started_while_context_is_attached_is_not_returned_to_ready(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, earlier = records(client)
    in_review(client, db, queue, earlier["id"])
    _, task = records(client)
    ended(client, db, queue, task["id"], "failed")
    manager = type(_TaskStarter(agent_os).manager)
    attach = manager.change_task_context

    def racing(self, task_id, **fields):
        # Another caller retries the failed Task while this call attaches its context.
        assert client.post(f"/company/tasks/{task_id}/runs", headers=headers()).status_code == 202
        return attach(self, task_id, **fields)

    monkeypatch.setattr(manager, "change_task_context", racing)
    reply = message(agent_os, context(), task["id"], context=[{"kind": "task", "ref": earlier["id"]}])
    assert reply == (
        "Not sent: 'Draft' changed while the message was being sent. The context was attached. Read it again."
    )
    saved = db.get_task(task["id"])
    # The retry is still the Task's run, and the message is nowhere on its history.
    assert saved["status"] == "in_progress" and saved["job_id"] == task_run_id(task["id"], 2)
    assert saved["transitions"][-1]["attempt"] == 2
    assert all(entry.get("reason") != MESSAGE for entry in saved["transitions"])


def between_return_and_start(monkeypatch, act):
    """Run act once, right after the message returned the Task to Ready and before its start."""
    record_link = company_tasks.link_task

    def link(run_context, record, **options):
        if record.get("status") == "ready":
            act()
        return record_link(run_context, record, **options)

    monkeypatch.setattr(company_tasks, "link_task", link)


def test_a_task_closed_before_the_start_is_not_reported_as_sent(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    queued = jobs(queue)

    def cancel():
        client.post(
            f"/company/tasks/{task['id']}/transitions", json={"target": "cancelled", "reason": "No"}, headers=headers()
        ).raise_for_status()

    between_return_and_start(monkeypatch, cancel)
    reply = message(agent_os, context(), task["id"])
    assert reply == (
        f"The message is recorded on 'Draft' (Task {task['id']}), but its run did not start. "
        "'Draft' is cancelled; only accepted work can start. It is now cancelled."
    )
    assert jobs(queue) == queued


def test_an_attempt_another_caller_started_and_lost_is_not_followed_by_an_extra_one(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])

    def start_and_fail():
        from concurrent.futures import ThreadPoolExecutor

        assert client.post(f"/company/tasks/{task['id']}/runs", headers=headers()).status_code == 202
        # The message tool's event loop is running here, and settling a run starts one of its own.
        with ThreadPoolExecutor(1) as pool:
            pool.submit(fail, db, queue, task["id"], 2).result()

    between_return_and_start(monkeypatch, start_and_fail)
    reply = message(agent_os, context(), task["id"])
    second = task_run_id(task["id"], 2)
    # Attempt 2 carried the message. The receipt names it and how it stands; no attempt 3 is queued.
    assert reply.startswith("Sent the message to 'Draft' as attempt 2") and f"run {second})" in reply, reply
    assert "already has this attempt" in reply
    saved = db.get_task(task["id"])
    assert saved["job_id"] == second and task_run_id(task["id"], 3) not in jobs(queue)
    assert sent_input(db, queue, task["id"])[1]["review_feedback"] == MESSAGE


def accepted_by_policy(db, task_id):
    """Mark the Task's acceptance as a Routine policy's, as an automatic acceptance records it."""
    from sqlalchemy import update

    saved = db.get_task(task_id)
    next(entry for entry in saved["transitions"] if entry.get("target") == "ready")["auto_accept"] = {
        "routine_id": "routine",
        "policy": "policy",
    }
    table = db._get_table(table_type="tasks")
    with db.Session() as sess, sess.begin():
        sess.execute(update(table).where(table.c.id == task_id).values(transitions=saved["transitions"]))


@pytest.mark.parametrize("stage", ["review", "failed"])
def test_a_task_a_policy_accepted_keeps_the_confirmed_path(system, stage):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    if stage == "review":
        in_review(client, db, queue, task["id"])
    else:
        ended(client, db, queue, task["id"], "failed")
    accepted_by_policy(db, task["id"])
    before, queued = state(db), jobs(queue)
    reply = message(agent_os, context(), task["id"])
    assert reply.startswith("Held for the person's confirmation: a Routine's policy accepted 'Draft'"), reply
    assert "review_company_task" in reply
    assert state(db) == before and jobs(queue) == queued
    # A person who sent it back themselves has accepted it, and may message it from then on.
    if stage == "review":
        assert review(agent_os, context(), task, "send_back", "Redo").startswith("Sent 'Draft'")
        assert "Queued" in call(agent_os, "start_company_task", context(), task_id=task["id"])
        finish(db, queue, task["id"], attempt=2)
        assert message(agent_os, context(), task["id"]).startswith("Sent the message to 'Draft' as attempt 3")


# ----------------------------------------------------------------- no pause, and the sync tool


def test_the_tool_does_not_pause_or_end_the_turn_and_review_still_pauses(system):  # noqa: F811
    client, db, agent_os, queue = system
    tools = CompanyTaskTools(agent_os)
    for functions in (tools.get_functions(), tools.get_async_functions()):
        function = functions["message_company_task"]
        assert not function.requires_confirmation and not function.stop_after_tool_call
        assert functions["review_company_task"].requires_confirmation is True
    described = tools.get_async_functions()["message_company_task"]
    assert "CONTEXT_KINDS" not in (described.entrypoint.__doc__ or "")


def test_the_sync_tool_sends_nothing(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    before, queued = state(db), jobs(queue)
    reply = CompanyTaskTools(agent_os).message_company_task(task["id"], MESSAGE, _agno_run_context=context())
    assert reply == "Messaging a Task needs an asynchronous run. Send the Task back from AgentOS instead."
    assert state(db) == before and jobs(queue) == queued


def test_the_prompt_names_the_message_tool_for_a_reply_and_review_for_completing():
    assert "then start it with start_company_task" not in COMPANY_INSTRUCTIONS
    # The instructions say what Super Agent does with a Task; each tool says when it is the one to call.
    said = " ".join(COMPANY_INSTRUCTIONS.split())
    assert "pass along the person’s answer or changes, complete it, send it back" in said
    assert "act on the request without asking for confirmation again" in said
    described = " ".join(CompanyTaskTools.amessage_company_task.__doc__.split())
    assert "Call this when the person answers a finished Task's question" in described
    assert "To complete a Task use review_company_task" in described


# ----------------------------------------------------------------- in a Super Agent conversation


def task_line(sent, task_id):
    return next(line for line in sent.splitlines() if task_id in line)


def test_a_message_in_chat_does_not_pause_and_is_not_reported_back_as_a_change(chat):  # noqa: F811
    say(chat, [("add_company_task", {**ADD, "start": True})])
    task = only_task(chat)
    work(chat)
    _, sent = say(chat)
    assert CHANGED in task_line(sent, task["id"])

    run, _ = say(chat, [("message_company_task", {"task_id": task["id"], "message": MESSAGE})])
    assert not run.is_paused and not (run.requirements or [])
    tool = next(item for item in run.tools if item.tool_name == "message_company_task")
    assert tool.result.startswith("Sent the message to 'Draft the notes' as attempt 2"), tool.result
    # The turn went on after the call: the model was asked again and answered.
    assert run.content
    saved = chat.db.get_task(task["id"])
    assert saved["status"] == "in_progress" and saved["transitions"][-1]["attempt"] == 2
    entry = next(item for item in linked(chat) if item["id"] == task["id"])
    assert entry["shown"] == _task_phase(saved) and entry["changed_in"] != run.run_id

    # The next message shows it started, without the mark: this conversation started it.
    _, sent = say(chat)
    line = task_line(sent, task["id"])
    assert "started" in line and CHANGED not in line
    # When the second attempt ends, that is news.
    work(chat)
    _, sent = say(chat)
    assert "finished, waiting for review" in task_line(sent, task["id"]) and CHANGED in task_line(sent, task["id"])


def test_a_message_to_a_task_from_elsewhere_adds_it_to_the_conversation(chat):  # noqa: F811
    task = chat.proposal()
    chat.accept(task["id"])
    chat.execute(task["id"])
    run, _ = say(chat, [("message_company_task", {"task_id": task["id"], "message": MESSAGE})])
    saved = chat.db.get_task(task["id"])
    assert saved["transitions"][-1]["attempt"] == 2
    assert [(item["id"], item["shown"]) for item in linked(chat)] == [(task["id"], _task_phase(saved))]
    _, sent = say(chat)
    assert CHANGED not in task_line(sent, task["id"])


def test_a_messaged_task_moves_to_the_newest_place_of_a_long_list(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    # The Task is the oldest of more entries than one run reads.
    older = {"kind": "task", "id": task["id"], "added_at": 1, "shown": "in_review::", "changed_in": None}
    others = [
        {"kind": "task", "id": f"other-{number}", "added_at": 100 + number, "shown": "ready::", "changed_in": None}
        for number in range(_LISTED + 5)
    ]
    run_context = context()
    run_context.session_state = {LINKED_WORK_KEY: [older, *others]}
    assert message(agent_os, run_context, task["id"]).startswith("Sent the message")
    entries = run_context.session_state[LINKED_WORK_KEY]
    assert len(entries) == _LISTED + 6 and entries[-1]["id"] == task["id"]
    assert entries[-1]["shown"] == _task_phase(db.get_task(task["id"])) and entries[-1]["changed_in"] is None
    # A refused message moves nothing.
    order = [entry["id"] for entry in entries]
    assert message(agent_os, run_context, task["id"]).startswith("Not sent")
    assert [entry["id"] for entry in run_context.session_state[LINKED_WORK_KEY]] == order


def test_a_conversation_that_is_sent_no_block_messages_a_task_the_same_way(chat):  # noqa: F811
    task = chat.proposal()
    chat.accept(task["id"])
    chat.execute(task["id"])
    run, model = strict_turn(chat, [("message_company_task", {"task_id": task["id"], "message": MESSAGE})])
    tool = next(item for item in run.tools if item.tool_name == "message_company_task")
    assert tool.result.startswith("Sent the message"), tool.result
    assert all(blocks(request) == [] for request in model.requests)
    assert chat.db.get_task(task["id"])["transitions"][-1]["attempt"] == 2


def test_a_refused_message_in_chat_changes_nothing_and_lists_nothing(chat):  # noqa: F811
    task = chat.proposal()
    chat.accept(task["id"])
    with authorization_scope(person):
        started_first = chat.client.post(f"/company/tasks/{task['id']}/runs", headers=_chat_headers())
    assert started_first.status_code == 202
    before = chat.db.get_task(task["id"])
    run, _ = say(chat, [("message_company_task", {"task_id": task["id"], "message": MESSAGE})])
    tool = next(item for item in run.tools if item.tool_name == "message_company_task")
    assert tool.result.startswith("Not sent: ") and "is still running" in tool.result
    assert chat.db.get_task(task["id"]) == before and linked(chat) == []


def _chat_headers():
    from tests.unit.os.test_mini_agent_tasks import headers as chat_headers

    return chat_headers()


# ----------------------------------------------------------------- an answer to a Task that needs input


def asks(db, queue, task_id, attempt, question):
    """Settle the Task's queued run of this attempt as one that ended with a question for a person."""
    run_id = task_run_id(task_id, attempt)

    async def settle():
        job = await queue.store.claim_job(queue.worker_id, queue.config.lock_grace_seconds)
        assert job is not None and job["id"] == run_id
        assert await queue.store.complete_job(run_id, queue.worker_id, job["attempt"], "completed")

    asyncio.run(settle())
    db.complete_task_run(
        task_id,
        run_id,
        {"run_id": run_id, "status": "COMPLETED", "content": question, "needs_input": question},
        expected_transitions=db.get_task(task_id)["transitions"],
    )
    assert task_needs_input(db.get_task(task_id))["attempt"] == attempt


def test_an_answer_goes_to_the_attempt_that_asked_with_its_question(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    started(client, task["id"])
    asks(db, queue, task["id"], 1, "Which guide should I use?")

    # A message that names no attempt may not be an answer to this question: nothing is sent.
    unbound = message(agent_os, context(), task["id"], "the staging guide")
    assert unbound.startswith(
        "Not sent: 'Draft' needs input. It now asks, in attempt 1: Which guide should I use? If the person's "
        "message answers that question, send it again with attempt 1."
    ), unbound
    assert db.get_task(task["id"])["status"] == "in_review" and len(jobs(queue)) == 1

    reply = message(agent_os, context(), task["id"], "the staging guide", attempt=1)
    assert reply.startswith("Sent the message to 'Draft' as attempt 2"), reply
    # The history keeps the answer with the question and the attempt it answers.
    answer = [entry for entry in db.get_task(task["id"])["transitions"] if entry.get("answers")][-1]
    assert answer["reason"] == "the staging guide"
    assert answer["answers"] == {"attempt": 1, "question": "Which guide should I use?"}
    # The next executor receives both.
    _, payload = sent_input(db, queue, task["id"])
    assert payload["review_feedback"] == "the staging guide"
    assert payload["answered_question"] == {"question": "Which guide should I use?", "answer": "the staging guide"}
    assert payload["previous_result"]["needs_input"] == "Which guide should I use?"
    # The mark is cleared once the next attempt is started.
    assert task_needs_input(db.get_task(task["id"])) is None
    assert CompanyManager(db).attention()["needs_input"] == 0


def test_a_late_answer_to_an_earlier_attempt_does_not_answer_a_later_question(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    started(client, task["id"])
    asks(db, queue, task["id"], 1, "Which guide should I use?")
    assert message(agent_os, context(), task["id"], "the staging guide", attempt=1).startswith("Sent the message")
    asks(db, queue, task["id"], 2, "Which section of the staging guide?")

    # A second person answers the first question after the Task has asked another.
    late = message(agent_os, context(user="bob"), task["id"], "use the production guide", attempt=1)
    assert late.startswith(
        "Not sent: the message answers attempt 1 of 'Draft', which is on attempt 2. It now asks, in attempt 2: "
        "Which section of the staging guide? Tell the person where the Task stands; nothing was sent."
    ), late
    over_http = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "use the production guide", "attempt": 1},
        headers=headers(),
    )
    assert over_http.status_code == 409, over_http.text
    assert over_http.json()["detail"] == (
        "This answers attempt 1 of the Task, which is on attempt 2. Read the Task again."
    )
    # A page that read the Task before it asked sends no attempt: it is told to read the Task again.
    unbound = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "use the production guide"},
        headers=headers(),
    )
    assert unbound.status_code == 409, unbound.text
    assert unbound.json()["detail"] == (
        "This Task needs input: attempt 2 asked a question, and this reason is recorded as its answer. "
        "Read the Task again and send the attempt it shows."
    )
    # Nothing moved: the Task still asks its second question, and no run was queued.
    now = db.get_task(task["id"])
    assert now["status"] == "in_review" and len(jobs(queue)) == 2
    assert task_needs_input(now)["question"] == "Which section of the staging guide?"
    assert not any(entry.get("reason") == "use the production guide" for entry in now["transitions"])

    # An answer to the question it asks now goes through.
    bound = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "the deploy section", "attempt": 2},
        headers=headers(),
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["transitions"][-1]["answers"] == {
        "attempt": 2,
        "question": "Which section of the staging guide?",
    }


def test_the_question_and_its_answer_stay_with_the_task_through_a_run_that_failed(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    started(client, task["id"])
    asks(db, queue, task["id"], 1, "Which guide should I use?")
    assert message(agent_os, context(), task["id"], "the staging guide", attempt=1).startswith("Sent the message")
    fail(db, queue, task["id"], 2)
    # The failed run answered nothing, so a retry is given the question and the answer again.
    assert client.post(f"/company/tasks/{task['id']}/runs", headers=headers()).status_code == 202
    _, payload = sent_input(db, queue, task["id"])
    assert payload["review_feedback"] == "the staging guide"
    assert payload["answered_question"] == {"question": "Which guide should I use?", "answer": "the staging guide"}
    assert "needs_input" not in payload["previous_result"]


def test_a_decision_that_is_not_an_answer_needs_no_attempt(system):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    # A send-back of finished work is an ordinary review: it names no attempt.
    in_review(client, db, queue, task["id"])
    sent_back = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "Add a section on permissions"},
        headers=headers(),
    )
    assert sent_back.status_code == 200, sent_back.text
    assert "answers" not in sent_back.json()["transitions"][-1]
    assert client.post(f"/company/tasks/{task['id']}/runs", headers=headers()).status_code == 202
    asks(db, queue, task["id"], 2, "Which guide should I use?")
    # Closing a Task that asks records no answer, so it names no attempt either.
    closed = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "cancelled", "reason": "No longer needed"},
        headers=headers(),
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["needs_input"] is None


# ----------------------------------------------------------------- a Task that changes under a request


class Held:
    """One HTTP transition, held after the handler read the Task and before it writes."""

    def __init__(self, monkeypatch, agent_os, send):
        manager = type(_TaskStarter(agent_os).manager)
        write = manager.transition_task
        self.reached, self.go, self.response = threading.Event(), threading.Event(), None
        first = []

        def waiting(inner, **fields):
            # Only the first write waits: the ones that change the Task meanwhile go straight through.
            if not first:
                first.append(True)
                self.reached.set()
                assert self.go.wait(30)
            return write(inner, **fields)

        monkeypatch.setattr(manager, "transition_task", waiting)
        self.thread = threading.Thread(target=lambda: setattr(self, "response", send()))
        self.thread.start()
        assert self.reached.wait(30), "the request never reached its write"

    def release(self):
        self.go.set()
        self.thread.join(30)
        assert self.response is not None
        return self.response


def tick(agent_os):
    """One Company automation tick, as the scheduler runs it."""
    app, token = agent_os._company_app, agent_os._internal_service_token
    app.state.internal_service_token = token
    executor = _CompanyScheduleExecutor(agent_os, app, base_url="http://test", internal_service_token=token)
    return asyncio.run(executor._tick())


def test_answer_in_flight_when_answered_task_returns_to_review(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    started(client, task["id"])
    asks(db, queue, task["id"], 1, "Which guide?")
    path = f"/company/tasks/{task['id']}/transitions"

    def answer(reason):
        return client.post(path, json={"target": "ready", "reason": reason, "attempt": 1}, headers=headers())

    late = Held(monkeypatch, agent_os, lambda: answer("Use draft"))
    try:
        assert answer("Use published guide").status_code == 200
        reopened = client.post(path, json={"target": "in_review", "reason": "Review the answer"}, headers=headers())
        assert reopened.status_code == 200, reopened.text
        before = db.get_task(task["id"])
    finally:
        response = late.release()
    assert response.status_code == 409, response.text
    assert answer("Use draft").status_code == 409
    assert db.get_task(task["id"]) == before
    assert [step["reason"] for step in before["transitions"] if step.get("answers")] == ["Use published guide"]


def test_a_send_back_read_before_a_later_attempt_asked_does_not_answer_it(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    in_review(client, db, queue, task["id"])
    path = f"/company/tasks/{task['id']}"
    # An ordinary send-back of attempt 1, which finished and asked nothing: it names no attempt.
    stale = Held(
        monkeypatch,
        agent_os,
        lambda: client.post(
            path + "/transitions", json={"target": "ready", "reason": "Please fix the typo"}, headers=headers()
        ),
    )
    # Meanwhile someone else sends attempt 1 back, and attempt 2 ends in review with a question.
    other = client.post(
        path + "/transitions", json={"target": "ready", "reason": "Add the upgrade steps"}, headers=headers()
    )
    assert other.status_code == 200, other.text
    assert client.post(path + "/runs", headers=headers()).status_code == 202
    asks(db, queue, task["id"], 2, "Which deployment environment?")
    before, queued = db.get_task(task["id"]), jobs(queue)
    assert before["status"] == "in_review"

    refused = stale.release()
    assert refused.status_code == 409 and refused.json()["detail"] == "Task changed while transitioning"
    # The status is the one the request read. The run is not, and the write is bound to both.
    saved = db.get_task(task["id"])
    assert saved == before and jobs(queue) == queued
    asked = task_needs_input(saved)
    assert (asked["attempt"], asked["question"]) == (2, "Which deployment environment?")
    assert all(entry.get("reason") != "Please fix the typo" for entry in saved["transitions"])
    assert not any(entry.get("answers", {}).get("attempt") == 2 for entry in saved["transitions"])


def test_a_withdrawal_read_before_its_run_asked_does_not_answer_it(system, monkeypatch):  # noqa: F811
    client, db, agent_os, queue = system
    _, task = records(client)
    started(client, task["id"])
    assert db.get_task(task["id"])["status"] == "in_progress"
    path = f"/company/tasks/{task['id']}"
    stale = Held(
        monkeypatch,
        agent_os,
        lambda: client.post(
            path + "/transitions", json={"target": "ready", "reason": "Withdraw this attempt"}, headers=headers()
        ),
    )
    # Meanwhile that same run finishes and asks a person.
    asks(db, queue, task["id"], 1, "Which pricing source is approved?")
    before, queued = db.get_task(task["id"]), jobs(queue)

    refused = stale.release()
    assert refused.status_code == 409 and refused.json()["detail"] == "Task changed while transitioning"
    # The run is the one the request read. The status is not.
    assert db.get_task(task["id"]) == before
    # An automation tick starts nothing: the Task waits in review for its answer.
    tick(agent_os)
    saved = db.get_task(task["id"])
    assert saved == before and saved["status"] == "in_review"
    asked = task_needs_input(saved)
    assert (asked["attempt"], asked["question"]) == (1, "Which pricing source is approved?")
    assert not any("answers" in entry for entry in saved["transitions"])
    assert all(entry.get("reason") != "Withdraw this attempt" for entry in saved["transitions"])
    assert jobs(queue) == queued and asyncio.run(queue.store.get_job(task_run_id(task["id"], 2))) is None
