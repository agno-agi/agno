"""Evidence read from the run, Task state for Super Agent, and a sent-back Task starting again from the reply."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.company.evidence import MAX_ITEMS, NO_EVIDENCE, run_evidence
from agno.db.schemas.tasks import task_run_id
from agno.db.sqlite import SqliteDb
from agno.job_queue import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.os import AgentOS, CompanyConfig
from agno.os.authz import Authorization
from agno.os.authz.provider import AuthorizationContext
from agno.os.authz.scope_provider import ScopeAuthorizationProvider
from agno.os.job_queue import QueueWorker
from agno.os.manager.background_runs import RESULT_LENGTH
from agno.os.manager.company_tasks import CompanyTaskTools
from agno.os.routers.company.runs import _task_state
from agno.registry import Registry
from agno.run import RunContext
from agno.run.authorization import RunAuthorization

SECRET = "company-continuation-tests-secret-at-least-32-bytes"
SCOPES = [
    "goals:read",
    "goals:write",
    "projects:write",
    "tasks:read",
    "tasks:write",
    "wiki:read",
    "agents:writer:run",
]


# ---------------------------------------------------------------------------
# Evidence read from the run
# ---------------------------------------------------------------------------
def test_evidence_records_what_the_run_did():
    run = {
        "tools": [
            {
                "tool_name": "Bash",
                "tool_args": {"command": "pytest -q"},
                "result": "3 passed",
                "tool_call_error": False,
            },
            {"tool_name": "shell", "tool_args": {"command": "git diff"}, "result": "x" * 5000},
            {"tool_name": "search_docs", "tool_args": {"query": "export"}, "result": "found", "tool_call_error": True},
        ],
        "member_responses": [{"agent_id": "tester", "tools": [{"tool_name": "Read", "tool_args": {"path": "a.py"}}]}],
        "step_results": [{"step_name": "Reproduce", "content": "fails on main", "success": False}],
        "files": [{"filename": "report.md"}],
        "metadata": {
            "sandbox": {"repository": {"url": "https://github.com/o/r", "branch": "main", "commit": "abc123"}}
        },
    }
    evidence, note = run_evidence(run)
    assert note is None
    assert [item["kind"] for item in evidence] == ["command", "command", "tool", "tool", "step", "file", "checkout"]
    # Outputs stay in the run; the summary has names, inputs and whether each failed.
    assert evidence[0] == {"kind": "command", "name": "Bash", "input": "pytest -q", "error": False}
    assert all("output" not in item for item in evidence)
    assert evidence[2]["error"] is True and json.loads(evidence[2]["input"]) == {"query": "export"}
    assert evidence[3]["member"] == "tester"
    assert run_evidence({"tools": [{"tool_name": "list_roles", "tool_args": {}}]})[0][0]["input"] is None
    assert evidence[4]["error"] is True and evidence[6]["input"] == "main@abc123"
    long_input = run_evidence({"tools": [{"tool_name": "write", "tool_args": {"text": "x" * 5000}}]})[0][0]["input"]
    assert long_input.endswith("more characters]") and len(long_input) < 400


def test_missing_and_excess_evidence_is_said_plainly():
    assert run_evidence({"content": "All good"}) == ([], NO_EVIDENCE)
    many = {"tools": [{"tool_name": "Bash", "tool_args": {"command": f"echo {i}"}} for i in range(MAX_ITEMS + 5)]}
    evidence, note = run_evidence(many)
    assert len(evidence) == MAX_ITEMS and note and str(MAX_ITEMS + 5) in note


# ---------------------------------------------------------------------------
# Task state for Super Agent
# ---------------------------------------------------------------------------
def task_row(**overrides):
    row = {
        "id": "t1",
        "title": "Investigate",
        "status": "in_progress",
        "executor_id": "writer",
        "job_id": "r2",
        "transitions": [
            {"attempt": 1, "started_by": "alice", "requested_from": {"session_id": "chat-1"}},
            {"attempt": 2, "started_by": "bob", "follow_up": {"message": "Go with A", "in_reply_to_attempt": 1}},
        ],
        "result": None,
    }
    return {**row, **overrides}


def test_state_reports_waiting_runs_and_recorded_results():
    paused = _task_state(task_row(), {"status": "paused"})
    assert paused["run_status"] == "PAUSED" and "approve" in paused["waiting_on"]
    assert paused["attempt"] == 2 and "review_feedback" not in paused

    finished = _task_state(
        task_row(status="in_review", result={"run_id": "r2", "status": "COMPLETED", "content": "Done"})
    )
    assert finished["meaning"] == "finished, waiting for review" and finished["run_status"] == "COMPLETED"
    assert finished["result"] == {"content": "Done"}
    # The state holds the saved result whole, however long.
    long = task_row(status="in_review", result={"run_id": "r2", "status": "COMPLETED", "content": "x" * 20000})
    assert _task_state(long)["result"] == {"content": "x" * 20000}

    # A reviewer's reason stays on the state until the next attempt reaches review again.
    sent_back = task_row(
        status="ready",
        transitions=[
            {"attempt": 1, "from": "ready", "target": "in_progress"},
            {"from": "in_progress", "target": "in_review"},
            {"from": "in_review", "target": "ready", "reason": "Go with A"},
        ],
    )
    assert _task_state(sent_back)["review_feedback"] == "Go with A"


# ---------------------------------------------------------------------------
# A reply on a finished Task: send it back, then start it
# ---------------------------------------------------------------------------
def headers():
    token = jwt.encode(
        {
            "sub": "alice",
            "aud": "company-continuation",
            "scopes": SCOPES,
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        SECRET,
        algorithm="HS256",
    )
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def system(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    writer = Agent(id="writer", db=db)
    agent_os = AgentOS(
        id="company-continuation",
        db=db,
        registry=Registry(agents=[writer]),
        company=CompanyConfig(),
        telemetry=False,
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256"),
    )
    app = agent_os.get_app()
    queue = QueueWorker(InMemoryQueueStore(), lambda *a, **k: writer, QueueConfig(durable=True), authorization_app=app)
    queue._company_db = db
    app.state.queue_worker = queue
    agent_os._company_app = app
    yield TestClient(app), db, agent_os, queue
    db.close()


def reviewed_task(client, db, queue, content="Found it. Fix A or B?"):
    goal = client.post("/company/goals", json={"name": "SDK"}, headers=headers()).json()
    project = client.post(
        "/company/projects", json={"goal_id": goal["id"], "name": "Release"}, headers=headers()
    ).json()
    client.post(
        f"/company/projects/{project['id']}/transitions",
        json={"target": "active", "reason": "Approved"},
        headers=headers(),
    )
    task = client.post(
        "/company/tasks",
        json={"goal_id": goal["id"], "project_id": project["id"], "title": "Investigate", "brief": "Find why"},
        headers=headers(),
    ).json()
    client.post(
        f"/company/tasks/{task['id']}/transitions",
        json={"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": "writer"},
        headers=headers(),
    ).raise_for_status()
    assert client.post(f"/company/tasks/{task['id']}/runs", headers=headers()).status_code == 202
    first = task_run_id(task["id"], 1)
    # Settle attempt 1 as a worker would: its ticket finishes and its result is saved.
    queue.store._jobs[first]["status"] = "completed"
    db.complete_task_run(
        task["id"],
        first,
        {"run_id": first, "status": "COMPLETED", "content": content},
        expected_transitions=db.get_task(task["id"])["transitions"],
    )
    return db.get_task(task["id"])


def context(scopes=SCOPES):
    authority = RunAuthorization(
        ScopeAuthorizationProvider(), AuthorizationContext(principal_id="alice", scopes=scopes, claims={"sub": "alice"})
    )
    return RunContext(run_id="chat-run", session_id="chat-1", user_id="alice", authorization=authority)


def test_a_sent_back_task_starts_again_with_the_reply_and_its_previous_result(system):
    client, db, agent_os, queue = system
    task = reviewed_task(client, db, queue)
    tools = CompanyTaskTools(agent_os)
    # Starting is not replying: start refuses a Task waiting for review.
    assert "sends it back" in asyncio.run(tools.astart_company_task(task["id"], _agno_run_context=context()))

    # The reply is a review decision (it pauses for the person in chat), then the next attempt is started.
    sent = asyncio.run(
        tools.areview_company_task(
            "Investigate", "send_back", "Go with A", task["id"], task["job_id"], _agno_run_context=context()
        )
    )
    assert db.get_task(task["id"])["status"] == "ready", sent
    reply = asyncio.run(tools.astart_company_task(task["id"], _agno_run_context=context()))
    second = task_run_id(task["id"], 2)
    assert reply.startswith("Queued 'Investigate'") and second in reply

    job = asyncio.run(queue.store.get_job(second))
    assert job["session_id"] == task["session_id"]
    payload = json.loads(job["payload"]["input"])
    assert payload["review_feedback"] == "Go with A"
    # Executors without session history still see what the reply answers.
    assert payload["previous_result"] == {"status": "COMPLETED", "content": "Found it. Fix A or B?"}
    assert "act on review_feedback" in payload["execution_context"]["instructions"]
    assert db.get_task(task["id"])["transitions"][-1]["requested_from"]["session_id"] == "chat-1"

    state = json.loads(asyncio.run(tools.aget_company_task_status(task["id"], _agno_run_context=context())))
    assert state["attempt"] == 2 and state["review_feedback"] == "Go with A" and state["run_status"] == "PENDING"
    # Evidence is read from the run when asked; attempt 2 is queued and has recorded nothing yet.
    assert state["evidence"] == [] and state["evidence_note"] == NO_EVIDENCE


def saved_result(system, content):
    """Read a reviewed Task whose saved result is this text, at each offset asked for, and its run."""
    client, db, agent_os, queue = system
    task = reviewed_task(client, db, queue, content)
    tools = CompanyTaskTools(agent_os)

    def result(**arguments):
        status = asyncio.run(tools.aget_company_task_status(task["id"], _agno_run_context=context(), **arguments))
        return json.loads(status)["result"]

    return result, task["job_id"]


def test_a_result_that_fits_one_read_is_returned_whole_with_no_note(system):
    report = "Five sources.\n" + "x" * 4000 + "\nLast line."
    read, _ = saved_result(system, report)
    assert read() == {"content": report}


def test_a_long_result_says_it_is_part_of_a_longer_one_and_the_offset_reads_the_rest(system):
    report = "a" * RESULT_LENGTH + "b" * 500 + "Verdict: merge-ready."
    result, run = saved_result(system, report)

    first = result()
    assert first["content"] == "a" * RESULT_LENGTH
    assert first["note"] == (
        f"The result is long: this is the first {RESULT_LENGTH} of {len(report)} characters. "
        f"Read on with offset={RESULT_LENGTH} and run_id={run}."
    )
    rest = result(offset=RESULT_LENGTH, run_id=run)
    assert rest["content"] == "b" * 500 + "Verdict: merge-ready."
    assert rest["note"] == (
        f"The result is long: this is characters {RESULT_LENGTH} to {len(report)} of {len(report)} characters. "
        "This is the end of the result."
    )
    assert first["content"] + rest["content"] == report


NO_RUN_ID = (
    f"Not read: reading on from offset {RESULT_LENGTH} needs the run_id the note named with it. "
    "Call again with both, or leave out offset to read the Task's latest result from the start."
)


def test_reading_on_needs_the_run_id_even_on_the_same_attempt(system):
    client, db, agent_os, queue = system
    task = reviewed_task(client, db, queue, "a" * RESULT_LENGTH + "Verdict: merge-ready.")
    tools = CompanyTaskTools(agent_os)

    def read(**arguments):
        return asyncio.run(tools.aget_company_task_status(task["id"], _agno_run_context=context(), **arguments))

    assert read(offset=RESULT_LENGTH) == NO_RUN_ID
    rest = json.loads(read(offset=RESULT_LENGTH, run_id=task["job_id"]))["result"]
    assert rest["content"] == "Verdict: merge-ready."


def test_reading_on_after_a_new_attempt_returns_no_part_of_it(system):
    client, db, agent_os, queue = system
    first_report = "a" * RESULT_LENGTH + "Verdict: do not merge."
    task = reviewed_task(client, db, queue, first_report)
    tools = CompanyTaskTools(agent_os)

    def read(**arguments):
        return asyncio.run(tools.aget_company_task_status(task["id"], _agno_run_context=context(), **arguments))

    first = json.loads(read())["result"]
    assert first["note"].endswith(f"Read on with offset={RESULT_LENGTH} and run_id={task['job_id']}.")

    # The person sends the Task back and attempt 2 starts before the rest of attempt 1 is read.
    asyncio.run(
        tools.areview_company_task(
            "Investigate", "send_back", "Try again", task["id"], task["job_id"], _agno_run_context=context()
        )
    )
    asyncio.run(tools.astart_company_task(task["id"], _agno_run_context=context()))
    second = task_run_id(task["id"], 2)
    changed = (
        f"The Task's result changed since you read it: attempt 2 (run {second}) is now the latest. "
        "Read it from the start."
    )
    # Twice: while attempt 2 runs, and after it saved a different result. An offset without the run_id
    # is refused too: it would otherwise read on into attempt 2's result as if it were attempt 1's.
    assert read(offset=RESULT_LENGTH, run_id=task["job_id"]) == changed
    assert read(offset=RESULT_LENGTH) == NO_RUN_ID
    queue.store._jobs[second]["status"] = "completed"
    db.complete_task_run(
        task["id"],
        second,
        {"run_id": second, "status": "COMPLETED", "content": "b" * RESULT_LENGTH + "Verdict: merge-ready."},
        expected_transitions=db.get_task(task["id"])["transitions"],
    )
    assert read(offset=RESULT_LENGTH, run_id=task["job_id"]) == changed
    assert read(offset=RESULT_LENGTH) == NO_RUN_ID

    # Read from the start, attempt 2's result names its own run to read on with.
    latest = json.loads(read())["result"]
    assert latest["content"] == "b" * RESULT_LENGTH and f"run_id={second}." in latest["note"]
    assert json.loads(read(offset=RESULT_LENGTH, run_id=second))["result"]["content"] == "Verdict: merge-ready."


def test_an_empty_offset_from_the_model_reads_from_the_start(system):
    from agno.tools.function import FunctionCall

    client, db, agent_os, queue = system
    report = "a" * RESULT_LENGTH + "b" * 500
    task = reviewed_task(client, db, queue, report)
    # Called as a model's tool call is, so the arguments are validated against the signature first.
    function = CompanyTaskTools(agent_os).get_async_functions()["get_company_task_status"]
    function.process_entrypoint()
    function._run_context = context()
    for offset in ("", None):
        call = FunctionCall(function=function, arguments={"task_id": task["id"], "offset": offset})
        outcome = asyncio.run(call.aexecute())
        assert outcome.status == "success", outcome.error
        assert json.loads(outcome.result)["result"]["content"] == "a" * RESULT_LENGTH


def test_a_first_attempt_has_no_reply_or_previous_result(system):
    client, db, agent_os, queue = system
    task = reviewed_task(client, db, queue)
    payload = json.loads(asyncio.run(queue.store.get_job(task["job_id"]))["payload"]["input"])
    assert "review_feedback" not in payload and "previous_result" not in payload
    assert "act on review_feedback" not in payload["execution_context"]["instructions"]


def test_status_reads_evidence_from_the_run(system, monkeypatch):
    from agno.os.routers.company.runs import _TaskStarter

    client, db, agent_os, queue = system
    task = reviewed_task(client, db, queue)
    run = {"run_data": {"tools": [{"tool_name": "list_roles", "tool_args": {"scope": "billing"}, "result": "secret"}]}}

    class RunStore:
        def get_run(self, run_id, deserialize=False):
            assert run_id == task["job_id"] and deserialize is False
            return run

    monkeypatch.setattr(_TaskStarter, "run_database", lambda self, value: RunStore())
    state = json.loads(
        asyncio.run(CompanyTaskTools(agent_os).aget_company_task_status(task["id"], _agno_run_context=context()))
    )
    assert state["evidence"] == [
        {"kind": "tool", "name": "list_roles", "input": '{"scope": "billing"}', "error": False}
    ]
    # Outputs never reach the model's context.
    assert "secret" not in json.dumps(state)
