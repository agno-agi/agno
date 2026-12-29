"""A person tells Super Agent to give a Task to another executor, to cancel it, or to bring it back,
and Super Agent does it: the run that is going is stopped, and the Task records who did what."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from agno.agent import Agent
from agno.company import CompanyConfig
from agno.company.execution import _automatic_task, _review_feedback
from agno.db.schemas.scheduler import COMPANY_TASK_METADATA_KEY, RESERVED_RUN_METADATA_KEYS
from agno.db.schemas.tasks import (
    task_run_fields,
    task_run_id,
    task_sessions,
    task_transition_fields,
    task_worker,
)
from agno.db.sqlite import SqliteDb
from agno.job_queue import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.authz import Authorization
from agno.os.job_queue import QueueWorker
from agno.os.manager import company_tasks
from agno.os.manager.company_tasks import CompanyTaskTools
from agno.os.manager.finished_work import FinishedWorkReports
from agno.os.manager.linked_work import LINKED_WORK_KEY, _line
from agno.os.manager.prompts import COMPANY_INSTRUCTIONS
from agno.os.routers.company.runs import _TaskStarter
from agno.registry import Registry
from agno.registry._reserved import MINI_AGENT_ID
from agno.run.cancel import is_cancelled
from tests.unit.os.test_company_decision_tools import (
    SCOPES,
    SECRET,
    automated_callers,
    call,
    context,
    db_update_time,
    finish,
    headers,
    records,
)

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

EVERYONE = [*SCOPES, "agents:editor:run", "agents:typed:run"]


class Ticket(BaseModel):
    """The input of an agent that takes a ticket number and nothing else."""

    ticket_number: int


@pytest.fixture(autouse=True)
def fresh_run_counts():
    company_tasks._accepted_in_run.clear()
    yield
    company_tasks._accepted_in_run.clear()


@pytest.fixture(params=[False, True], ids=["shared", "isolated"])
def system(request, tmp_path):
    """An AgentOS with Company and two agents a Task can be with: the writer and the editor."""
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    agents = {
        "writer": Agent(id="writer", db=db),
        "editor": Agent(id="editor", db=db),
        "typed": Agent(id="typed", db=db, input_schema=Ticket),
    }
    agent_os = AgentOS(
        id="company-task-reassign",
        db=db,
        registry=Registry(agents=list(agents.values())),
        company=CompanyConfig(model=OpenAIResponses(id="gpt-5.6-luna")),
        telemetry=False,
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256"),
        user_isolation=request.param,
    )
    app = agent_os.get_app()
    queue = QueueWorker(
        InMemoryQueueStore(),
        lambda kind, component_id, *a, **k: agents.get(component_id),
        QueueConfig(durable=True),
        authorization_app=app,
    )
    queue._company_db = db
    app.state.queue_worker = queue
    agent_os._company_app = app
    yield TestClient(app), db, agent_os, queue
    db.close()


def person(user="alice", **fields):
    run_context = context(scopes=EVERYONE, user=user, **fields)
    run_context.session_state = {}
    return run_context


def accepted(client, task_id, executor_id="writer"):
    response = client.post(
        f"/company/tasks/{task_id}/transitions",
        json={"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": executor_id},
        headers=headers(scopes=EVERYONE),
    )
    assert response.status_code == 200, response.text
    return response.json()


def queued(client, task_id):
    """Accept a Task for the writer and queue its first run."""
    accepted(client, task_id)
    assert client.post(f"/company/tasks/{task_id}/runs", headers=headers(scopes=EVERYONE)).status_code == 202
    return task_run_id(task_id, 1)


def running(client, queue, task_id):
    """Queue the Task's first run and claim it, as the queue worker does when it starts executing."""
    run_id = queued(client, task_id)
    job = asyncio.run(queue.store.claim_job(queue.worker_id, queue.config.lock_grace_seconds))
    assert job is not None and job["id"] == run_id and job["status"] == "running"
    return run_id


def reassign(agent_os, run_context, task_id, executor_id="editor", executor_type="agent", **arguments):
    return call(
        agent_os,
        "reassign_company_task",
        run_context,
        task_id=task_id,
        executor_type=executor_type,
        executor_id=executor_id,
        **arguments,
    )


def cancel(agent_os, run_context, task_id, **arguments):
    return call(agent_os, "cancel_company_task", run_context, task_id=task_id, **arguments)


def restore(agent_os, run_context, task_id):
    return call(agent_os, "restore_company_task", run_context, task_id=task_id)


def ticket(queue, run_id):
    return asyncio.run(queue.store.get_job(run_id))


# ----------------------------------------------------------------- the lifecycle rule


def task_row(**fields):
    return {
        "id": "task-1",
        "status": "ready",
        "executor_type": "agent",
        "executor_id": "writer",
        "session_id": "session-1",
        "job_id": None,
        "result": None,
        "transitions": [{"from": "backlog", "target": "ready", "reason": "Accepted", "created_at": 1}],
        **fields,
    }


def after_attempt(**fields):
    """A Task whose writer ran one attempt, which finished and waits in review."""
    ready = task_row()
    ran = {**ready, **task_run_fields(ready, 1, "alice")}
    return {
        **ran,
        "status": "in_review",
        "result": {"run_id": ran["job_id"], "status": "COMPLETED", "content": "Draft"},
        "transitions": [*ran["transitions"], {"from": "in_progress", "target": "in_review", "reason": "Ended"}],
        **fields,
    }


# A request to change the executor, as Super Agent has passed it on for a reason.
PERSONS_SENTENCE = "Change of plan: give that task to the editor instead. Still don't start it."


def test_a_ready_task_changes_executor_in_place_and_keeps_its_session():
    existing = task_row()
    fields = task_transition_fields(existing, "ready", "Given to the editor", "bob", "agent", "editor")
    assert (fields["status"], fields["executor_id"], fields["accepted_by"]) == ("ready", "editor", "bob")
    # No attempt ran, so there is no session to leave and no run to forget.
    assert "session_id" not in fields and "job_id" not in fields and "result" not in fields
    entry = fields["transitions"][-1]
    assert entry["from"] == "ready" and entry["user_id"] == "bob"
    assert entry["worker_changed"] == {"from": {"executor_type": "agent", "executor_id": "writer"}}


def test_a_ready_task_is_not_accepted_again_for_the_executor_it_has():
    with pytest.raises(ValueError, match="already Ready for that executor"):
        task_transition_fields(task_row(), "ready", "Again", "bob", "agent", "writer")


def test_a_change_of_executor_keeps_the_hold_of_a_task_that_waits_to_be_started():
    held = task_row(transitions=[{"from": "backlog", "target": "ready", "reason": "Added", "start_on_request": True}])
    assert task_transition_fields(held, "ready", "Given", "bob", "agent", "editor")["transitions"][-1][
        "start_on_request"
    ]
    free = task_transition_fields(task_row(), "ready", "Given", "bob", "agent", "editor")["transitions"][-1]
    assert "start_on_request" not in free


def test_an_executor_that_takes_a_task_that_ran_gets_a_new_session():
    existing = after_attempt()
    attempt = existing["transitions"][1]
    # The attempt records who ran it and where its runs are.
    assert (attempt["executor_type"], attempt["executor_id"], attempt["session_id"]) == (
        "agent",
        "writer",
        "session-1",
    )
    fields = task_transition_fields(existing, "ready", "Given to the editor", "bob", "agent", "editor")
    assert fields["session_id"] not in (None, "session-1")
    assert fields["job_id"] is None and fields["result"] is None
    assert fields["transitions"][-1]["worker_changed"] == {
        "from": {"executor_type": "agent", "executor_id": "writer"},
        "session_id": "session-1",
    }
    changed = {**existing, **fields}
    assert task_sessions(changed) == ["session-1", fields["session_id"]]
    assert task_worker(changed) == ("agent", "editor")
    # The same change always names the same session.
    again = task_transition_fields(existing, "ready", "Given to the editor", "bob", "agent", "editor")
    assert again["session_id"] == fields["session_id"]
    # The editor has run nothing yet: a third executor takes the Task without another session.
    third = task_transition_fields(changed, "ready", "Given back", "bob", "agent", MINI_AGENT_ID)
    assert "session_id" not in third and third["transitions"][-1]["worker_changed"] == {
        "from": {"executor_type": "agent", "executor_id": "editor"}
    }


def test_an_acceptance_for_the_same_executor_keeps_the_session():
    existing = after_attempt()
    fields = task_transition_fields(existing, "ready", "Add a section", "bob", "agent", "writer")
    assert "session_id" not in fields and "worker_changed" not in fields["transitions"][-1]


def test_a_task_returned_to_backlog_and_accepted_for_another_executor_gets_a_new_session():
    existing = after_attempt()
    backlog = {**existing, **task_transition_fields(existing, "backlog", "Rethink")}
    # The return withdraws the acceptance and keeps the executor.
    assert (backlog["executor_type"], backlog["executor_id"]) == ("agent", "writer")
    assert backlog["accepted_by"] is None and backlog["accepted_at"] is None
    assert task_worker(backlog) == ("agent", "writer")
    fields = task_transition_fields(backlog, "ready", "Accepted", "bob", "agent", "editor")
    assert fields["session_id"] != "session-1" and fields["transitions"][-1]["worker_changed"]["session_id"]
    # A proposal that only suggests an executor is with nobody: accepting it for another changes nothing else.
    proposal = task_row(status="backlog", transitions=[])
    plain = task_transition_fields(proposal, "ready", "Accepted", "bob", "agent", "editor")
    assert "worker_changed" not in plain["transitions"][-1] and "session_id" not in plain


def test_a_cancelled_proposal_is_with_nobody_and_keeps_what_it_suggests():
    proposal = task_row(status="backlog", transitions=[])
    cancelled = {**proposal, **task_transition_fields(proposal, "cancelled", "Dropped", "bob")}
    assert cancelled["executor_id"] == "writer" and task_worker(cancelled) is None
    # Accepted for another executor, it changes no worker: the writer never had it.
    accepted_for = task_transition_fields(cancelled, "ready", "Accepted", "bob", "agent", "editor")
    assert "worker_changed" not in accepted_for["transitions"][-1]
    # Brought back, it suggests what it suggested. A Task that was accepted keeps its executor in Backlog too.
    back = task_transition_fields(cancelled, "backlog", "Brought back", "bob")
    assert "executor_id" not in back and back["accepted_by"] is None
    dropped = {**task_row(), **task_transition_fields(task_row(), "cancelled", "Dropped", "bob")}
    assert task_worker(dropped) == ("agent", "writer")
    rethought = task_transition_fields(dropped, "backlog", "Rethink", "bob")
    assert "executor_id" not in rethought and rethought["accepted_by"] is None


def test_a_proposal_cancelled_after_a_run_goes_to_its_next_executor_in_a_new_session():
    # The writer ran it. Returned to Backlog it suggests the editor, is cancelled, and is given to the editor.
    existing = after_attempt()
    backlog = {**existing, **task_transition_fields(existing, "backlog", "Rethink")}
    suggested = {**backlog, "executor_type": "agent", "executor_id": "editor"}
    cancelled = {**suggested, **task_transition_fields(suggested, "cancelled", "Dropped", "bob")}
    assert task_worker(cancelled) == ("agent", "writer")
    fields = task_transition_fields(cancelled, "ready", "Brought back", "bob", "agent", "editor")
    assert fields["session_id"] != "session-1" and fields["result"] is None and fields["job_id"] is None
    assert fields["transitions"][-1]["worker_changed"]["from"]["executor_id"] == "writer"


def test_an_attempt_stored_without_its_executor_keeps_the_tasks_one_session():
    existing = after_attempt()
    for entry in existing["transitions"]:
        entry.pop("executor_type", None)
        entry.pop("executor_id", None)
    backlog = {**existing, **task_transition_fields(existing, "backlog", "Rethink")}
    fields = task_transition_fields(backlog, "ready", "Accepted", "bob", "agent", "editor")
    assert "session_id" not in fields and "worker_changed" not in fields["transitions"][-1]


def test_a_task_brought_back_from_cancelled_waits_to_be_started():
    cancelled = {**task_row(), **task_transition_fields(task_row(), "cancelled", "Dropped", "bob")}
    back = task_transition_fields(cancelled, "ready", "Brought back", "carol", "agent", "writer")
    assert back["transitions"][-1]["start_on_request"] is True and back["transitions"][-1]["user_id"] == "carol"


def test_a_new_executor_is_given_no_reason_of_the_change_and_no_reply_made_to_the_earlier_one():
    existing = after_attempt()
    replied = {**existing, **task_transition_fields(existing, "ready", "Add a section", "bob", "agent", "writer")}
    assert _review_feedback(replied) == "Add a section"
    # The writer runs again and reaches review. Its reply is spent.
    ran = {**replied, **task_run_fields(replied, 2, "bob")}
    reviewed = {**ran, "status": "in_review", "result": {"run_id": ran["job_id"], "status": "COMPLETED"}}
    reviewed["transitions"] = [*ran["transitions"], {"from": "in_progress", "target": "in_review", "reason": "Ended"}]
    # Given to the editor with a reason: the reason stays on the record and the editor is given nothing.
    given = {**reviewed, **task_transition_fields(reviewed, "ready", PERSONS_SENTENCE, "bob", "agent", "editor")}
    assert given["transitions"][-1]["reason"] == PERSONS_SENTENCE and _review_feedback(given) is None
    # A reply the writer never acted on is not the editor's either.
    pending = {**existing, **task_transition_fields(existing, "ready", "Add a section", "bob", "agent", "writer")}
    moved = {**pending, **task_transition_fields(pending, "ready", PERSONS_SENTENCE, "bob", "agent", "editor")}
    assert _review_feedback(moved) is None
    noted = {
        **existing,
        **task_transition_fields(existing, "ready", "Given to another executor in chat", "bob", "agent", "editor"),
    }
    assert _review_feedback(noted) is None
    # The first executor's result goes to nobody: the Task holds none after the change.
    assert given["result"] is None and noted["result"] is None
    # What the person says to the editor after its own attempt is a reply to the editor.
    again = {**given, **task_run_fields(given, 3, "bob")}
    again = {**again, "status": "in_review", "result": {"run_id": again["job_id"], "status": "COMPLETED"}}
    again["transitions"] = [*again["transitions"], {"from": "in_progress", "target": "in_review", "reason": "Ended"}]
    sent_back = {**again, **task_transition_fields(again, "ready", "Make it shorter", "bob", "agent", "editor")}
    assert _review_feedback(sent_back) == "Make it shorter"


def test_a_task_accepted_again_or_brought_back_for_another_executor_carries_no_reason():
    existing = after_attempt()
    backlog = {**existing, **task_transition_fields(existing, "backlog", "Rethink")}
    accepted_again = {**backlog, **task_transition_fields(backlog, "ready", "Approved", "bob", "agent", "editor")}
    assert accepted_again["transitions"][-1]["worker_changed"] and _review_feedback(accepted_again) is None
    cancelled = {**existing, **task_transition_fields(existing, "cancelled", "Dropped", "bob")}
    back = {**cancelled, **task_transition_fields(cancelled, "ready", PERSONS_SENTENCE, "bob", "agent", "editor")}
    assert back["transitions"][-1]["worker_changed"] and _review_feedback(back) is None
    # Brought back for the executor it had, nothing changed hands and nothing is passed on.
    same = {**cancelled, **task_transition_fields(cancelled, "ready", "Brought back in chat", "bob", "agent", "writer")}
    assert "worker_changed" not in same["transitions"][-1] and _review_feedback(same) is None


def test_a_request_cannot_name_the_task_of_its_run():
    assert COMPANY_TASK_METADATA_KEY in RESERVED_RUN_METADATA_KEYS


# ----------------------------------------------------------------- give a Task to another executor


def test_a_task_that_was_not_started_changes_executor_and_stays_not_started(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    before = accepted(client, task["id"])
    run_context = person("bob")

    reply = reassign(agent_os, run_context, task["id"])
    assert reply == (
        f"Gave 'Draft' (Task {task['id']}) to agent editor. It was with agent writer. It is Ready and not started."
    )
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"], stored["accepted_by"]) == ("ready", "editor", "bob")
    # The same Task: its ID, brief and session are what they were, and nothing was queued.
    assert (stored["brief"], stored["session_id"]) == (before["brief"], before["session_id"])
    assert not queue.store._jobs
    last = stored["transitions"][-1]
    assert last["user_id"] == "bob" and last["reason"] == "Given to another executor in chat"
    assert last["worker_changed"] == {"from": {"executor_type": "agent", "executor_id": "writer"}}
    assert [entry["id"] for entry in run_context.session_state[LINKED_WORK_KEY]] == [task["id"]]


def test_a_running_task_is_stopped_and_starts_again_with_the_new_executor(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    before = db.get_task(task["id"])
    run_context = person("bob")

    reply = reassign(agent_os, run_context, task["id"])
    second = task_run_id(task["id"], 2)
    assert reply.startswith(
        f"Gave 'Draft' (Task {task['id']}) to agent editor. It was with agent writer. "
        f"The run {first} of agent writer was told to stop and ends at its next step. "
        f"Queued 'Draft' (Task {task['id']}, run {second})."
    ), reply
    # The writer's run is told to stop. It ends at its next step.
    assert is_cancelled(first)
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"], stored["job_id"]) == ("in_progress", "editor", second)
    assert stored["session_id"] != before["session_id"]
    assert task_sessions(stored) == [before["session_id"], stored["session_id"]]
    # The editor's run is queued in its own session while the writer's is still stopping.
    job = ticket(queue, second)
    assert (job["component_id"], job["session_id"], job["status"]) == ("editor", stored["session_id"], "queued")
    sent = json.loads(job["payload"]["input"])
    assert sent["brief"] == "Write" and "review_feedback" not in sent and "previous_result" not in sent
    assert job["payload"]["kwargs"]["metadata"][COMPANY_TASK_METADATA_KEY] == task["id"]
    attempts = [entry for entry in stored["transitions"] if entry.get("attempt")]
    assert [(entry["attempt"], entry["executor_id"], entry["session_id"]) for entry in attempts] == [
        (1, "writer", before["session_id"]),
        (2, "editor", stored["session_id"]),
    ]
    assert attempts[1]["started_by"] == "bob"
    # The writer's run ends later. It cannot write to a Task that has moved on.
    late = {"run_id": first, "status": "CANCELLED", "content": "Run cancelled"}
    assert db.complete_task_run(task["id"], first, late, expected_transitions=before["transitions"]) is None
    assert db.get_task(task["id"])["status"] == "in_progress"
    # The conversation that stopped the run is given no report of its end.
    listed = run_context.session_state[LINKED_WORK_KEY][0]
    assert listed["stopped"] == [first]
    session = {"session_data": {"session_state": run_context.session_state}}
    work = {"kind": "task", "id": task["id"], "run_id": first, "status": "CANCELLED"}
    assert FinishedWorkReports._listed(session, work) is None
    # The end of the editor's run is reported as any other.
    assert FinishedWorkReports._listed(session, {**work, "run_id": second, "status": "COMPLETED"}) is listed


def test_a_queued_attempt_is_withdrawn_and_the_new_executor_starts(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = queued(client, task["id"])

    reply = reassign(agent_os, person("bob"), task["id"])
    second = task_run_id(task["id"], 2)
    assert f"The run {first} of agent writer was told to stop" in reply and f"run {second}" in reply, reply
    assert "was stopped" not in reply
    assert ticket(queue, first)["status"] == "cancelled"
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"], stored["job_id"]) == ("in_progress", "editor", second)
    assert ticket(queue, second)["component_id"] == "editor"


def test_a_task_in_review_starts_again_with_the_new_executor_from_the_brief(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    queued(client, task["id"])
    finish(db, queue, task["id"])
    before = db.get_task(task["id"])

    reply = reassign(agent_os, person("bob"), task["id"])
    second = task_run_id(task["id"], 2)
    assert "told to stop" not in reply and f"Queued 'Draft' (Task {task['id']}, run {second})" in reply, reply
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"]) == ("in_progress", "editor")
    assert stored["session_id"] != before["session_id"] and stored["result"] is None
    sent = json.loads(ticket(queue, second)["payload"]["input"])
    # Nothing of the writer's result is passed on.
    assert "previous_result" not in sent and "review_feedback" not in sent
    assert "Draft written" not in json.dumps(sent)


def test_what_the_person_said_about_the_change_is_recorded_and_never_sent_to_the_new_executor(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    queued(client, task["id"])
    finish(db, queue, task["id"])

    # Super Agent sometimes passes the person's whole request as the reason.
    reply = reassign(agent_os, person("bob"), task["id"], reason=PERSONS_SENTENCE)
    assert "reason" not in reply, reply
    stored = db.get_task(task["id"])
    assert stored["transitions"][-2]["reason"] == PERSONS_SENTENCE
    payload = ticket(queue, task_run_id(task["id"], 2))["payload"]["input"]
    sent = json.loads(payload)
    assert "review_feedback" not in sent and "previous_result" not in sent
    assert "instead" not in payload and "start it" not in payload and "Draft written" not in payload
    said = sent["execution_context"]["instructions"]
    assert "review_feedback" not in said and "another executor" not in said


def test_a_reason_given_for_a_task_that_was_not_started_is_not_in_its_first_run(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    reassign(agent_os, person("bob"), task["id"], reason=PERSONS_SENTENCE)
    assert not queue.store._jobs
    assert db.get_task(task["id"])["transitions"][-1]["reason"] == PERSONS_SENTENCE
    started = client.post(f"/company/tasks/{task['id']}/runs", headers=headers(scopes=EVERYONE))
    assert started.status_code == 202, started.text
    payload = ticket(queue, task_run_id(task["id"], 1))["payload"]["input"]
    assert "review_feedback" not in json.loads(payload) and "instead" not in payload and "start it" not in payload


def test_a_proposal_given_to_someone_stays_a_proposal(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    reply = reassign(agent_os, person("bob"), task["id"])
    assert reply.startswith(f"'Draft' (Task {task['id']}) is a proposal, and it now suggests agent editor."), reply
    assert "edit_company_task" not in reply
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_type"], stored["executor_id"]) == ("backlog", "agent", "editor")
    assert stored["accepted_by"] is None
    # What the person said about the change is not sent on to the brief either.
    reply = reassign(agent_os, person("bob"), task["id"], "writer", reason=PERSONS_SENTENCE)
    assert "edit_company_task" not in reply and "reason" not in reply, reply
    assert db.get_task(task["id"])["brief"] == stored["brief"]


def test_a_cancelled_proposal_given_to_someone_comes_back_as_a_proposal(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    cancel(agent_os, person("bob"), task["id"])
    reply = reassign(agent_os, person("carol"), task["id"], reason="Include every date")
    assert reply.startswith(
        f"'Draft' (Task {task['id']}) is a proposal, brought back from Cancelled, and it now suggests agent editor."
    ), reply
    # Nothing is accepted without the person's confirmation.
    assert "It is not accepted" in reply and "edit_company_task" not in reply
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"], stored["accepted_by"]) == ("backlog", "editor", None)
    last = stored["transitions"][-1]
    assert (last["from"], last["target"], last["user_id"]) == ("cancelled", "backlog", "carol")
    assert not queue.store._jobs
    # The confirmed tool does not accept one either.
    cancel(agent_os, person("bob"), task["id"])
    before = db.get_task(task["id"])
    assert "is a cancelled proposal" in confirm(agent_os, person("carol"), before, None)
    assert db.get_task(task["id"]) == before


@pytest.mark.parametrize("state", ["running", "queued", "in review"])
def test_the_input_checked_before_the_stop_is_the_input_the_new_executor_is_sent(system, monkeypatch, state):
    client, db, agent_os, queue = system
    _, task = records(client)
    if state == "running":
        running(client, queue, task["id"])
    else:
        queued(client, task["id"])
        if state == "in review":
            finish(db, queue, task["id"])
    checked = []
    monkeypatch.setattr("agno.os.job_queue.validate_seam_input", lambda component, sent: checked.append(sent))
    reassign(agent_os, person("bob"), task["id"], reason="Keep it to one page")
    sent = ticket(queue, task_run_id(task["id"], 2))["payload"]["input"]
    assert checked == [sent]
    assert "review_feedback" not in sent and "one page" not in sent and "previous_result" not in sent


def test_what_reassign_refuses_changes_nothing(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    before = db.get_task(task["id"])
    assert (
        reassign(agent_os, person(), task["id"], "writer")
        == f"'Draft' (Task {task['id']}) is already with agent writer."
    )
    assert reassign(agent_os, person(), task["id"], "nobody").startswith("Not done: ")
    assert reassign(agent_os, person(), task["id"], "editor", "engineer").startswith("Not done: name the executor")
    # A person who may not run the new executor does not give it the work.
    without = context(scopes=SCOPES)
    assert reassign(agent_os, without, task["id"]).startswith("Not done: ")
    # Nor does one who may not change Tasks.
    readonly = context(scopes=[scope for scope in EVERYONE if scope != "tasks:write"])
    assert reassign(agent_os, readonly, task["id"]).startswith("Not done: ")
    assert reassign(agent_os, person(), "missing").startswith("Not done: ")
    assert db.get_task(task["id"]) == before and not is_cancelled(first)


def test_a_done_task_is_not_given_to_another_executor(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    queued(client, task["id"])
    finish(db, queue, task["id"])
    done = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "done", "reason": "Good"},
        headers=headers(scopes=EVERYONE),
    )
    assert done.status_code == 200, done.text
    reply = reassign(agent_os, person(), task["id"])
    assert reply.startswith(f"Not done: 'Draft' (Task {task['id']}) is done"), reply
    assert "Add a new Task for agent editor instead." in reply
    assert db.get_task(task["id"])["status"] == "done"
    assert cancel(agent_os, person(), task["id"]).startswith("Not done: ")


def confirm(agent_os, run_context, task, stops_run_id, executor_id="editor", **arguments):
    return call(
        agent_os,
        "confirm_reassign_company_task",
        run_context,
        task_title=task["title"],
        executor_type="agent",
        executor_id=executor_id,
        stops_run_id=stops_run_id,
        updated_at=task.get("updated_at"),
        task_id=task["id"],
        **arguments,
    )


def pushes(monkeypatch, executor_id="editor"):
    monkeypatch.setattr(
        "agno.company.sandbox._is_sandboxed", lambda component: getattr(component, "id", "") == executor_id
    )


def test_an_executor_that_pushes_code_is_confirmed_before_the_run_is_stopped(system, monkeypatch):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    before = db.get_task(task["id"])
    pushes(monkeypatch)

    reply = reassign(agent_os, person("bob"), task["id"], reason="Open a pull request for it")
    assert reply.startswith("Not done, and nothing changed: agent editor runs in a sandbox and can push code"), reply
    # The answer names the tool that pauses, the run it stops, and the reason to record.
    assert f"confirm_reassign_company_task with task_title 'Draft', task_id {task['id']}" in reply
    assert (
        f"executor agent editor, stops_run_id {first}, updated_at {before['updated_at']}, and the same reason" in reply
    )
    assert f"then gives the Task to agent editor and stops its run {first}." in reply
    # Nothing was stopped and nothing changed before the person confirmed.
    assert db.get_task(task["id"]) == before and not is_cancelled(first)

    confirmed = confirm(agent_os, person("bob"), before, first, reason="Open a pull request for it")
    assert confirmed.startswith(f"Gave 'Draft' (Task {task['id']}) to agent editor."), confirmed
    assert is_cancelled(first)
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"]) == ("in_progress", "editor")
    # The reason the person confirmed is on the record. The editor is given the brief alone.
    assert stored["transitions"][-2]["reason"] == "Open a pull request for it"
    payload = ticket(queue, stored["job_id"])["payload"]["input"]
    assert "review_feedback" not in json.loads(payload) and "pull request" not in payload


def test_a_confirmation_covers_only_the_run_the_person_saw(system, monkeypatch):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    pushes(monkeypatch)
    shown = db.get_task(task["id"])
    # The person was shown a Task with no run going. Someone starts it before they confirm.
    assert "stops_run_id null" in reassign(agent_os, person("bob"), task["id"])
    assert client.post(f"/company/tasks/{task['id']}/runs", headers=headers(scopes=EVERYONE)).status_code == 202
    first = task_run_id(task["id"], 1)
    before = db.get_task(task["id"])
    reply = confirm(agent_os, person("bob"), shown, None)
    assert reply.startswith("Not done: the run of 'Draft'") and f"now run {first} is going" in reply, reply
    assert db.get_task(task["id"]) == before and ticket(queue, first)["status"] == "queued"
    # A run the person confirmed that has ended since left a result they have not seen.
    finish(db, queue, task["id"])
    before = db.get_task(task["id"])
    reply = confirm(agent_os, person("bob"), shown, first)
    assert reply.startswith("Not done: the run of 'Draft'") and "now no run is going" in reply, reply
    assert db.get_task(task["id"]) == before
    # The title the person confirmed must be the Task's, and a proposal is accepted, not confirmed here.
    assert "is titled 'Draft'" in confirm(agent_os, person("bob"), {**shown, "title": "Other"}, None)
    _, proposal = records(client)
    assert "is a proposal" in confirm(agent_os, person("bob"), proposal, None)


@pytest.mark.parametrize("meanwhile", ["finished", "cancelled"])
def test_a_confirmation_left_open_does_not_cover_a_task_that_moved_on(system, monkeypatch, meanwhile):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    pushes(monkeypatch)
    shown = db.get_task(task["id"])
    assert f"stops_run_id null, updated_at {shown['updated_at']}" in reassign(agent_os, person("bob"), task["id"])
    # The dialog stays open. No run is going when the person answers, as when they were asked.
    if meanwhile == "finished":
        assert client.post(f"/company/tasks/{task['id']}/runs", headers=headers(scopes=EVERYONE)).status_code == 202
        finish(db, queue, task["id"])
    else:
        cancel(agent_os, person("carol"), task["id"])
    # Those writes were made later than the one the person saw.
    db_update_time(db, task["id"], shown["updated_at"] + 60)
    before = db.get_task(task["id"])
    reply = confirm(agent_os, person("bob"), shown, None)
    words = "finished, waiting for review" if meanwhile == "finished" else "cancelled"
    assert reply.startswith("Not done: 'Draft'") and f"changed since the person saw it: it is now {words}" in reply
    assert db.get_task(task["id"]) == before
    assert len(queue.store._jobs) == (1 if meanwhile == "finished" else 0)


def test_the_new_executors_input_is_checked_before_the_run_is_stopped(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    before = db.get_task(task["id"])
    # The typed agent takes a ticket number. A Task's input is not one, so its run could never start.
    reply = reassign(agent_os, person("bob"), task["id"], "typed")
    assert reply.startswith("Not done: Input failed schema validation"), reply
    assert db.get_task(task["id"]) == before and not is_cancelled(first)
    # A Task that was not started needs no input yet: it changes executor, and its start is refused.
    _, later = records(client)
    accepted(client, later["id"])
    assert "It is Ready and not started." in reassign(agent_os, person("bob"), later["id"], "typed")


def test_a_cancelled_task_given_to_another_executor_records_the_reason_and_sends_none(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    cancel(agent_os, person("bob"), task["id"])
    reply = reassign(agent_os, person("bob"), task["id"], reason="Check every date against the source.")
    assert reply == f"Brought back 'Draft' (Task {task['id']}) for agent editor. It is Ready and not started."
    stored = db.get_task(task["id"])
    last = stored["transitions"][-1]
    assert (last["from"], last["reason"]) == ("cancelled", "Check every date against the source.")
    assert last["worker_changed"]["from"]["executor_id"] == "writer" and last["start_on_request"] is True
    assert client.post(f"/company/tasks/{task['id']}/runs", headers=headers(scopes=EVERYONE)).status_code == 202
    payload = ticket(queue, task_run_id(task["id"], 1))["payload"]["input"]
    assert "review_feedback" not in json.loads(payload) and "every date" not in payload


def test_the_accept_tool_still_takes_only_a_proposal(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    queued(client, task["id"])
    finish(db, queue, task["id"])
    before = db.get_task(task["id"])
    reply = call(
        agent_os,
        "accept_company_task",
        person("bob"),
        tasks=[{"title": before["title"], "task_id": before["id"], "updated_at": before["updated_at"]}],
        executor_type="agent",
        executor_id="editor",
    )
    assert "only a proposal can be accepted" in reply, reply
    assert db.get_task(task["id"]) == before


def test_what_the_start_needs_is_checked_before_the_run_is_stopped(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    before = db.get_task(task["id"])
    without_wiki = context(scopes=[scope for scope in EVERYONE if scope != "wiki:read"], user="bob")
    reply = reassign(agent_os, without_wiki, task["id"])
    assert reply.startswith("Not done: ") and "wiki" in reply, reply
    assert db.get_task(task["id"]) == before and not is_cancelled(first)


@pytest.mark.parametrize("caller", ["routine-run", "task-run", "service-account", "scheduler", "automation-tick"])
def test_only_a_person_reassigns_cancels_or_brings_back(system, caller):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    before = db.get_task(task["id"])
    token = _automatic_task.set({"id": "task"}) if caller == "automation-tick" else None
    try:
        for tool in (reassign, cancel, restore):
            reply = tool(agent_os, automated_callers()[caller], task["id"])
            assert reply.startswith("Not done") and "human" in reply, (tool.__name__, reply)
    finally:
        if token is not None:
            _automatic_task.reset(token)
    assert db.get_task(task["id"]) == before and not is_cancelled(first)


def test_the_sync_tools_change_nothing(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    before = db.get_task(task["id"])
    tools = CompanyTaskTools(agent_os)
    assert "asynchronous run" in tools.reassign_company_task(task["id"], "agent", "editor")
    assert "asynchronous run" in tools.cancel_company_task(task["id"])
    assert "asynchronous run" in tools.restore_company_task(task["id"])
    assert db.get_task(task["id"]) == before


def test_none_of_the_three_pauses_for_a_confirmation(system):
    _, _, agent_os, _ = system
    tools = CompanyTaskTools(agent_os)
    for name in ("reassign_company_task", "cancel_company_task", "restore_company_task"):
        assert name in tools.async_functions and name in tools.functions
        assert not tools.async_functions[name].requires_confirmation, name
    assert tools.async_functions["confirm_reassign_company_task"].requires_confirmation is True
    assert "asynchronous run" in tools.confirm_reassign_company_task("Draft", "agent", "editor", None, None, "task")


# ----------------------------------------------------------------- cancel a Task and bring it back


def test_a_teammate_cancels_a_running_task_and_the_record_says_who(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    before = db.get_task(task["id"])
    assert before["accepted_by"] == "alice"

    reply = cancel(agent_os, person("bob"), task["id"], reason="No longer needed")
    assert reply == (
        f"Cancelled 'Draft' (Task {task['id']}). Its run {first} with agent writer was told to stop and ends "
        "at its next step. "
        "It can be brought back with restore_company_task."
    )
    assert is_cancelled(first)
    stored = db.get_task(task["id"])
    assert stored["status"] == "cancelled"
    last = stored["transitions"][-1]
    assert (last["from"], last["user_id"], last["reason"]) == ("in_progress", "bob", "No longer needed")
    assert isinstance(last["created_at"], int)
    # The run ends later and cannot move a cancelled Task to review.
    late = {"run_id": first, "status": "CANCELLED", "content": "Run cancelled"}
    assert db.complete_task_run(task["id"], first, late, expected_transitions=before["transitions"]) is None
    assert db.get_task(task["id"])["status"] == "cancelled"
    # What another conversation is shown of it.
    assert _line(stored, False, False).endswith("Cancelled by bob.")
    assert cancel(agent_os, person("bob"), task["id"]) == f"'Draft' (Task {task['id']}) is already cancelled."


def test_the_last_run_of_a_cancelled_task_is_running_until_its_run_ends(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    task_id = task["id"]
    run_id = running(client, queue, task_id)

    def shown():
        value = client.get(f"/company/tasks/{task_id}", headers=headers(scopes=EVERYONE)).json()
        allowed = {option["target"]: option["allowed"] for option in value["allowed_transitions"]}
        return value["last_run"]["status"], allowed

    assert cancel(agent_os, person(), task_id).startswith("Cancelled")
    status, while_running = shown()
    assert status == "RUNNING"
    for target in ("done", "in_review"):
        # A Task is not closed while its run still executes.
        response = client.post(
            f"/company/tasks/{task_id}/transitions",
            json={"target": target, "reason": "Close it"},
            headers=headers(scopes=EVERYONE),
        )
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == "The previous Task run is still active"
        assert not while_running[target]
    assert while_running["ready"] and while_running["backlog"]
    assert restore(agent_os, person(), task_id).startswith("Brought back")
    assert shown()[0] == "RUNNING"
    assert cancel(agent_os, person(), task_id).startswith("Cancelled")
    attempt = ticket(queue, run_id)["attempt"]
    assert asyncio.run(queue.store.complete_job(run_id, queue.worker_id, attempt, "cancelled"))
    status, after = shown()
    assert status == "CANCELLED" and after == {**while_running, "done": True, "in_review": True}


def test_a_queued_run_is_withdrawn_when_its_task_is_cancelled(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = queued(client, task["id"])
    reply = cancel(agent_os, person("bob"), task["id"])
    assert reply.startswith(f"Cancelled 'Draft' (Task {task['id']}). Its run {first}"), reply
    assert ticket(queue, first)["status"] == "cancelled"
    stored = db.get_task(task["id"])
    assert stored["status"] == "cancelled" and stored["transitions"][-1]["reason"] == "Cancelled in chat"


def test_a_task_that_was_not_started_is_cancelled_with_no_run_to_stop(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    reply = cancel(agent_os, person("bob"), task["id"])
    assert reply == f"Cancelled 'Draft' (Task {task['id']}). It can be brought back with restore_company_task."
    assert db.get_task(task["id"])["status"] == "cancelled"


def test_cancelling_a_run_that_has_ended_is_refused_first_to_a_person_who_may_not_run_its_executor(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    run_id = queued(client, task["id"])
    finish(db, queue, task["id"])
    without = [scope for scope in EVERYONE if scope != "agents:writer:run"]
    refused = client.post(f"/company/runs/{run_id}/cancel", headers=headers(scopes=without))
    assert refused.status_code == 403, refused.text
    ended = client.post(f"/company/runs/{run_id}/cancel", headers=headers(scopes=EVERYONE))
    assert ended.status_code == 409, ended.text
    assert ended.json()["detail"] == "Company run has already ended"


def test_a_cancelled_task_comes_back_accepted_and_not_started(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    running(client, queue, task["id"])
    cancel(agent_os, person("bob"), task["id"])
    before = db.get_task(task["id"])

    reply = restore(agent_os, person("carol"), task["id"])
    assert reply == f"Brought back 'Draft' (Task {task['id']}) for agent writer. It is Ready and not started."
    stored = db.get_task(task["id"])
    assert (stored["status"], stored["executor_id"], stored["accepted_by"]) == ("ready", "writer", "carol")
    assert stored["session_id"] == before["session_id"]
    last = stored["transitions"][-1]
    assert (last["from"], last["user_id"], last["reason"]) == ("cancelled", "carol", "Brought back in chat")
    # Nobody asked for it to start: the automation leaves it for a person.
    assert last["start_on_request"] is True and "worker_changed" not in last
    assert restore(agent_os, person("carol"), task["id"]).endswith("only a cancelled Task is brought back.")


def test_a_task_cancelled_while_its_run_was_queued_comes_back_not_started(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    queued(client, task["id"])
    cancel(agent_os, person("bob"), task["id"])
    stored = db.get_task(task["id"])
    # The withdrawn run moved the Task through review on its way to Cancelled. Nothing ran.
    assert stored["transitions"][-1]["from"] == "in_review" and stored["result"]["status"] == "CANCELLED"
    reply = restore(agent_os, person("carol"), task["id"])
    assert reply == f"Brought back 'Draft' (Task {task['id']}) for agent writer. It is Ready and not started."
    assert db.get_task(task["id"])["status"] == "ready"


def test_a_cancelled_proposal_and_a_cancelled_review_come_back_where_they_were(system):
    client, db, agent_os, queue = system
    _, proposal = records(client)
    # The proposal suggests the editor.
    reassign(agent_os, person("bob"), proposal["id"])
    cancel(agent_os, person("bob"), proposal["id"])
    assert restore(agent_os, person("bob"), proposal["id"]) == (
        f"Brought back 'Draft' (Task {proposal['id']}). It is proposed, not accepted."
    )
    back = db.get_task(proposal["id"])
    assert (back["status"], back["executor_type"], back["executor_id"]) == ("backlog", "agent", "editor")

    reviewed = client.post(
        "/company/tasks", json={"title": "Notes", "brief": "Write notes"}, headers=headers(scopes=EVERYONE)
    ).json()
    queued(client, reviewed["id"])
    finish(db, queue, reviewed["id"])
    cancel(agent_os, person("bob"), reviewed["id"])
    assert restore(agent_os, person("bob"), reviewed["id"]) == (
        f"Brought back 'Notes' (Task {reviewed['id']}). It is finished, waiting for review."
    )
    stored = db.get_task(reviewed["id"])
    assert stored["status"] == "in_review" and stored["result"]["content"] == "Draft written"


# ----------------------------------------------------------------- the Task stays whole for the pages


class Runs:
    """A run store that holds the rows it is given."""

    def __init__(self, rows):
        self.rows = rows

    def get_runs(self, session_id=None, limit=None, page=None, deserialize=False, **_):
        found = [row for row in self.rows if row["session_id"] == session_id]
        return found[(page - 1) * limit : page * limit], len(found)

    def get_run(self, run_id, deserialize=False):
        return next((row for row in self.rows if row["run_id"] == run_id), None)


def test_the_run_list_covers_every_session_of_the_task_in_order(system, monkeypatch):
    client, db, agent_os, queue = system
    _, task = records(client)
    running(client, queue, task["id"])
    first_session = db.get_task(task["id"])["session_id"]
    reassign(agent_os, person("bob"), task["id"])
    stored = db.get_task(task["id"])
    rows = [
        *({"run_id": f"w{n}", "session_id": first_session, "agent_id": "writer"} for n in range(3)),
        *({"run_id": f"e{n}", "session_id": stored["session_id"], "agent_id": "editor"} for n in range(2)),
    ]
    starter = _TaskStarter(agent_os)
    monkeypatch.setattr(starter, "run_database", lambda value: Runs(rows))

    def page(limit, number):
        found, total = asyncio.run(starter.runs(stored, limit, number))
        assert total == 5
        return [row["run_id"] for row in found]

    assert page(20, 1) == ["w0", "w1", "w2", "e0", "e1"]
    assert [page(2, 1), page(2, 2), page(2, 3), page(2, 4)] == [["w0", "w1"], ["w2", "e0"], ["e1"], []]
    assert [page(4, 1), page(4, 2)] == [["w0", "w1", "w2", "e0"], ["e1"]]
    # A Task that never ran lists nothing.
    assert asyncio.run(starter.runs({"transitions": []}, 20, 1)) == ([], 0)


def test_a_run_of_an_earlier_session_is_still_found_as_the_tasks(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    first_session = db.get_task(task["id"])["session_id"]
    reassign(agent_os, person("bob"), task["id"])
    starter = _TaskStarter(agent_os)
    attempt = {
        "run_id": first,
        "session_id": first_session,
        "run_type": "agent",
        "agent_id": "writer",
        "status": "CANCELLED",
        "run_data": {"metadata": {COMPANY_TASK_METADATA_KEY: task["id"]}},
    }
    member = {"run_id": "member", "session_id": first_session, "parent_run_id": first, "run_data": {}}
    store = Runs([attempt, member])
    assert asyncio.run(starter._task_of_run(store, attempt))["id"] == task["id"]
    # A run the attempt started is found through the attempt.
    assert asyncio.run(starter._task_of_run(store, member))["id"] == task["id"]
    # A run that names the Task from a session the Task never had is not the Task's.
    stray = {**attempt, "run_id": "stray", "session_id": "another-session"}
    assert asyncio.run(starter._task_of_run(Runs([stray]), stray)) is None
    unnamed = {**attempt, "run_data": {}}
    assert asyncio.run(starter._task_of_run(Runs([unnamed]), unnamed)) is None
    # A run cancelled while queued, and one stored before attempts carried the key, name their Task in their input.
    sent = json.dumps({"brief": "Write", "execution_context": {"task_id": task["id"]}})
    by_input = {**attempt, "run_data": {"input": {"input_content": sent}}}
    assert asyncio.run(starter._task_of_run(Runs([by_input]), by_input))["id"] == task["id"]
    # An executor with an input schema stores that input as an object.
    typed = {**attempt, "run_data": {"input": {"input_content": json.loads(sent)}}}
    assert asyncio.run(starter._task_of_run(Runs([typed]), typed))["id"] == task["id"]
    # An input that names the Task proves nothing: the run id must be one of the Task's attempts.
    forged = {**by_input, "run_id": "some-other-run"}
    assert asyncio.run(starter._task_of_run(Runs([forged]), forged)) is None
    forged_key = {**attempt, "run_id": "some-other-run"}
    assert asyncio.run(starter._task_of_run(Runs([forged_key]), forged_key)) is None


def test_the_task_routes_show_who_has_the_task_and_who_ran_each_attempt(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = running(client, queue, task["id"])
    reassign(agent_os, person("bob"), task["id"])
    shown = client.get(f"/company/tasks/{task['id']}", headers=headers(scopes=EVERYONE)).json()
    assert (shown["executor_id"], shown["status"]) == ("editor", "in_progress")
    assert shown["last_run"]["run_id"] == task_run_id(task["id"], 2) and shown["last_run"]["attempt"] == 2
    attempts = [entry for entry in shown["transitions"] if entry.get("attempt")]
    assert [(entry["attempt"], entry["executor_id"]) for entry in attempts] == [(1, "writer"), (2, "editor")]
    change = next(entry for entry in shown["transitions"] if entry.get("worker_changed"))
    assert change["user_id"] == "bob" and change["worker_changed"]["from"]["executor_id"] == "writer"
    # The writer's run is still found as this Task's, and can still be cancelled by its id.
    found = client.get(f"/company/runs/{first}", headers=headers(scopes=EVERYONE))
    assert found.status_code == 200, found.text
    again = client.post(f"/company/runs/{first}/cancel", headers=headers(scopes=EVERYONE))
    assert again.status_code == 200, again.text
    assert db.get_task(task["id"])["executor_id"] == "editor"


def test_a_run_withdrawn_while_queued_is_still_opened_after_its_ticket_is_gone(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    first = queued(client, task["id"])
    reassign(agent_os, person("bob"), task["id"])
    # The withdrawn run never executed, so it carries no metadata. Its ticket is cleaned up later.
    assert COMPANY_TASK_METADATA_KEY not in (db.get_run(first, deserialize=False)["run_data"].get("metadata") or {})
    del queue.store._jobs[first]
    listed = client.get(f"/company/tasks/{task['id']}/runs", headers=headers(scopes=EVERYONE)).json()
    assert first in [row["run_id"] for row in listed["data"]]
    found = client.get(f"/company/runs/{first}", headers=headers(scopes=EVERYONE))
    assert found.status_code == 200 and found.json()["status"] == "CANCELLED", found.text


def test_the_api_keeps_the_result_when_the_new_executor_keeps_its_runs_elsewhere(system, tmp_path):
    client, db, agent_os, queue = system
    _, task = records(client)
    queued(client, task["id"])
    finish(db, queue, task["id"])
    other = SqliteDb(db_file=str(tmp_path / "other.db"), id="other")
    agent_os.registry.agents.append(Agent(id="elsewhere", db=other))
    before = db.get_task(task["id"])
    response = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "Try it", "executor_type": "agent", "executor_id": "elsewhere"},
        headers=headers(scopes=[*EVERYONE, "agents:elsewhere:run"]),
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "A Task's runs must stay in the database of its first run"
    assert db.get_task(task["id"]) == before


def test_a_ready_task_changes_executor_through_the_api_too(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    changed = accepted(client, task["id"], "editor")
    assert changed["executor_id"] == "editor" and changed["transitions"][-1]["worker_changed"]
    again = client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "Again", "executor_type": "agent", "executor_id": "editor"},
        headers=headers(scopes=EVERYONE),
    )
    assert again.status_code == 409 and "already Ready for that executor" in again.text
    # The pages are offered the same moves as before: none from Ready to Ready.
    assert "ready" not in [option["target"] for option in changed["allowed_transitions"]]


# ----------------------------------------------------------------- what Super Agent is told


def test_the_prompt_sends_nobody_to_the_company_pages_for_a_task():
    said = " ".join(COMPANY_INSTRUCTIONS.split())
    assert "Tasks are reassigned" not in said
    assert (
        "To change a Routine’s instructions or schedule, tell the person which Routine to open in the Company pages."
        in said
    )
    # Reassigning, cancelling and restoring are done from the chat, with no confirmation of its own.
    assert "reassign it, cancel it or bring it back" in said
    assert "Use the existing Task and act on the request without asking for confirmation again." in said
    # A run is told to stop and ends later; the reply does not say it has stopped.
    assert "If an action asks an active run to stop, tell the person it will stop at its next step." in said
    assert "what was stopped" not in said


def test_the_work_list_says_who_gave_a_task_to_its_executor(system):
    client, db, agent_os, queue = system
    _, task = records(client)
    accepted(client, task["id"])
    reassign(agent_os, person("bob"), task["id"])
    line = _line(db.get_task(task["id"]), False, False)
    assert line.endswith("Given to this executor by bob; it was with writer.")
