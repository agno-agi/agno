"""A Task run that pauses for an approval shows it on the Task, and the decision continues the run."""

import asyncio

import pytest

from agno.approval import approval
from agno.company.execution import continue_task_run_after_approval
from agno.db.schemas.tasks import task_run_id
from agno.job_queue.store import InMemoryQueueStore
from agno.run.authorization import AUTHORIZATION_KEY
from agno.tools import tool
from tests.unit.os.test_mini_agent_tasks import SCOPES, ScriptedModel, System, headers

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

STARTER = [*SCOPES, "agents:helper:run", "agents:helper:read"]
# An approver decides approvals and can read Tasks. They cannot run the executor.
APPROVER = ["approvals:read", "approvals:write", "tasks:read"]


@approval
@tool
def publish_release() -> str:
    """Publish the release."""
    return "published"


@pytest.fixture
def system(tmp_path):
    value = System(tmp_path, pausing="agent")
    value.helper.tools = [publish_release]
    value.helper.model = ScriptedModel([("publish_release", {})])
    yield value
    value.db.close()


def paused_task(system):
    """A Task whose executor paused on its approval tool, with the run of that attempt."""
    proposal = system.proposal()
    accepted = system.client.post(
        f"/company/tasks/{proposal['id']}/transitions",
        json={"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": "helper"},
        headers=headers(STARTER),
    )
    assert accepted.status_code == 200, accepted.text
    task = system.execute(proposal["id"], scopes=STARTER)
    run_id = task_run_id(task["id"], 1)
    assert task["status"] == "in_progress" and ticket(system, run_id)["status"] == "paused"
    return task, run_id


def ticket(system, run_id):
    return asyncio.run(system.queue.store.get_job(run_id))


def pending(system, run_id):
    listed = system.client.get(
        "/approvals", params={"run_id": run_id, "status": "pending"}, headers=headers(APPROVER, user="admin")
    )
    assert listed.status_code == 200, listed.text
    return listed.json()["data"]


def resolve(system, approval_id, status):
    response = system.client.post(
        f"/approvals/{approval_id}/resolve", json={"status": status}, headers=headers(APPROVER, user="admin")
    )
    assert response.status_code == 200, response.text
    return response.json()


def run_queued(system):
    async def run():
        job = await system.queue.store.claim_job(system.queue.worker_id, system.queue.config.lock_grace_seconds)
        assert job is not None
        await system.queue._execute_claimed(job)

    asyncio.run(run())


def read_task(system, task_id):
    response = system.client.get(f"/company/tasks/{task_id}", headers=headers(STARTER))
    assert response.status_code == 200, response.text
    return response.json()


# ----------------------------------------------------------------- the link


def test_a_paused_task_shows_its_approval_and_the_approval_names_the_task(system):
    task, run_id = paused_task(system)
    waiting = pending(system, run_id)
    assert len(waiting) == 1 and waiting[0]["context"]["company_task_id"] == task["id"]

    shown = read_task(system, task["id"])
    assert shown["last_run"]["status"] == "PAUSED"
    assert shown["pending_approvals"] == [
        {
            "id": waiting[0]["id"],
            "tool_names": ["publish_release"],
            "pause_type": "confirmation",
            "created_at": waiting[0]["created_at"],
        }
    ]
    listed = system.client.get("/company/tasks", headers=headers(STARTER)).json()["data"]
    assert [row["pending_approvals"][0]["id"] for row in listed if row["id"] == task["id"]] == [waiting[0]["id"]]


def test_an_approval_of_a_run_outside_a_task_names_no_task(system):
    run = asyncio.run(system.helper.arun("Publish", session_id="chat", user_id="alice"))
    assert run.is_paused
    rows, _ = system.db.get_approvals(run_id=run.run_id)
    assert "company_task_id" not in rows[0]["context"]


# ----------------------------------------------------------------- the decision


def test_approving_continues_the_run_and_the_task_reaches_review(system):
    task, run_id = paused_task(system)
    resolve(system, pending(system, run_id)[0]["id"], "approved")
    # The decision put the run back on its ticket. Nobody called the continue route.
    assert ticket(system, run_id)["status"] == "queued"

    run_queued(system)
    done = read_task(system, task["id"])
    assert done["status"] == "in_review" and done["result"]["status"] == "COMPLETED"
    assert done["result"]["content"] == "published"
    assert done["pending_approvals"] == [] and ticket(system, run_id)["status"] == "completed"


def test_rejecting_continues_the_run_with_the_refusal(system):
    task, run_id = paused_task(system)
    resolve(system, pending(system, run_id)[0]["id"], "rejected")
    assert ticket(system, run_id)["status"] == "queued"

    run_queued(system)
    done = read_task(system, task["id"])
    assert done["status"] == "in_review" and done["result"]["status"] == "COMPLETED"
    # The tool did not run: the model was told the call was rejected.
    assert "rejected" in done["result"]["content"] and "published" not in done["result"]["content"]


def test_the_continued_run_keeps_the_authority_the_task_was_started_with(system):
    task, run_id = paused_task(system)
    started_with = ticket(system, run_id)["payload"][AUTHORIZATION_KEY]
    assert started_with["context"]["principal_id"] == "alice"

    resolve(system, pending(system, run_id)[0]["id"], "approved")
    continued = ticket(system, run_id)["payload"]["continue"]
    assert continued[AUTHORIZATION_KEY] == started_with
    # The approver cannot run the executor. The run still finishes, as the person who started it.
    run_queued(system)
    assert read_task(system, task["id"])["result"]["content"] == "published"


# ----------------------------------------------------------------- what is left alone


class Worker:
    def __init__(self, job):
        self.store = InMemoryQueueStore()
        self.store._jobs[job["id"]] = job


class Approvals:
    def __init__(self, pending=0):
        self.pending = pending

    def get_approvals(self, **filters):
        assert filters["status"] == "pending" and filters["run_id"] == "run"
        return [], self.pending


def task_ticket(**overrides):
    job = {"id": "run", "job_type": "run", "status": "paused", "component_type": "agent", "component_id": "helper"}
    return {**job, "session_id": "s", "attempt": 1, "payload": {"company_task_id": "task"}, **overrides}


def decided(**overrides):
    tool_call = {"tool_name": "publish_release", "approval_type": "required"}
    row = {"id": "a", "run_id": "run", "approval_type": "required", "requirements": [{"tool_execution": tool_call}]}
    return {**row, **overrides}


def continued(job, record, pending=0):
    worker = Worker(job)
    accepted = asyncio.run(continue_task_run_after_approval(worker, Approvals(pending), record))
    return accepted, worker.store._jobs[job["id"]]["status"]


def test_only_a_task_run_with_nothing_else_to_answer_is_continued():
    assert continued(task_ticket(), decided()) == (True, "queued")
    # A run a person started in a chat is continued by that chat.
    assert continued(task_ticket(payload={}), decided()) == (False, "paused")
    # Another approval of the same run is still open.
    assert continued(task_ticket(), decided(), pending=1) == (False, "paused")
    # A tool that paused beside the approved one waits on a person's own answer.
    asks = {"tool_execution": {"tool_name": "ask", "requires_user_input": True, "approval_type": None}}
    both = decided(requirements=[*decided()["requirements"], asks])
    assert continued(task_ticket(), both) == (False, "paused")
    # An audit record is written after the decision: it resolves nothing.
    assert continued(task_ticket(), decided(approval_type="audit")) == (False, "paused")
    assert asyncio.run(continue_task_run_after_approval(None, Approvals(), decided())) is False


def test_a_decision_that_arrives_before_the_ticket_is_parked_waits_for_it(monkeypatch):
    worker = Worker(task_ticket(status="running"))
    waits = []

    async def park(seconds):
        # The leg that paused parks its ticket while the decision waits.
        waits.append(seconds)
        worker.store._jobs["run"]["status"] = "paused"

    monkeypatch.setattr("agno.company.execution.asyncio.sleep", park)
    assert asyncio.run(continue_task_run_after_approval(worker, Approvals(), decided())) is True
    assert len(waits) == 1 and worker.store._jobs["run"]["status"] == "queued"
