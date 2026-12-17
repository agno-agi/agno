"""A Task run that pauses for an approval shows it on the Task, and the decision continues the run."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.approval import approval
from agno.company.execution import continue_decided_task_run
from agno.db.schemas.tasks import task_run_id
from agno.db.sqlite import SqliteDb
from agno.job_queue import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse, ToolExecution
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.authz import Authorization
from agno.os.job_queue import QueueWorker
from agno.run.agent import RunOutput
from agno.run.authorization import AUTHORIZATION_KEY
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.run.workflow import WorkflowRunOutput
from agno.tools import tool
from agno.tools.function import UserInputField
from agno.workflow import Step
from agno.workflow.types import ErrorRequirement, StepRequirement
from tests.unit.os.test_mini_agent_tasks import SCOPES, SECRET, ScriptedModel, System, headers

pytestmark = pytest.mark.usefixtures("unavailable_manager_docs")

STARTER = [*SCOPES, "agents:helper:run", "agents:helper:read", "teams:crew:run", "teams:crew:read"]
STARTER += ["workflows:pipeline:run", "workflows:pipeline:read"]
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


def paused_task(system, executor=("agent", "helper")):
    """A Task whose executor paused on its approval tool, with the run of that attempt."""
    proposal = system.proposal()
    accepted = system.client.post(
        f"/company/tasks/{proposal['id']}/transitions",
        json={"target": "ready", "reason": "Approved", "executor_type": executor[0], "executor_id": executor[1]},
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


def resolve(system, approval_id, status, **resolution_data):
    body = {"status": status, **({"resolution_data": resolution_data} if resolution_data else {})}
    response = system.client.post(
        f"/approvals/{approval_id}/resolve", json=body, headers=headers(APPROVER, user="admin")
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


class SplitSystem(System):
    """Company records in one database, the executor's runs and approvals in another."""

    def __init__(self, tmp_path):
        self.db = SqliteDb(db_file=str(tmp_path / "company.db"))
        self.run_db = SqliteDb(db_file=str(tmp_path / "runs.db"))
        script = ScriptedModel([("publish_release", {})])
        self.helper = Agent(id="helper", name="Helper", db=self.run_db, model=script, tools=[publish_release])
        self.os = AgentOS(
            id="mini-agent-tasks",
            db=self.run_db,
            agents=[self.helper],
            manager=OSManager(model=ScriptedModel()),
            company=CompanyConfig(db=self.db, model=ScriptedModel()),
            telemetry=False,
            authorization=Authorization(verification_keys=[SECRET], algorithm="HS256"),
        )
        self.mini = self.os._mini_agent
        self.app = self.os.get_app()
        self.queue = QueueWorker(
            InMemoryQueueStore(),
            lambda kind, id, scope=None: self.helper if id == "helper" else None,
            QueueConfig(durable=True),
            authorization_app=self.app,
        )
        self.queue._company_db = self.db
        self.queue._company_schedule_db = self.run_db
        self.app.state.queue_worker = self.queue
        self.os._company_app = self.app
        self.client = TestClient(self.app)


def test_the_task_reads_its_approvals_from_the_database_of_its_runs(tmp_path):
    system = SplitSystem(tmp_path)
    try:
        task, run_id = paused_task(system)
        waiting, _ = system.run_db.get_approvals(run_id=run_id, status="pending")
        assert len(waiting) == 1 and system.db.get_approvals(run_id=run_id)[1] == 0
        assert [entry["id"] for entry in read_task(system, task["id"])["pending_approvals"]] == [waiting[0]["id"]]
    finally:
        system.db.close()
        system.run_db.close()


# ----------------------------------------------------------------- a team whose member asks


def test_an_approval_a_team_member_raised_shows_on_the_task_and_continues_the_team_run(tmp_path):
    system = System(tmp_path, pausing="team")
    try:
        system.helper.tools = [publish_release]
        system.helper.model = ScriptedModel([("publish_release", {})])
        task, run_id = paused_task(system, executor=("team", "crew"))
        waiting, _ = system.db.get_approvals(status="pending")
        # The record carries the member's run, not the team's run the ticket holds. It still names the Task.
        assert len(waiting) == 1 and waiting[0]["run_id"] != run_id
        assert waiting[0]["context"]["company_task_id"] == task["id"]
        assert [entry["id"] for entry in read_task(system, task["id"])["pending_approvals"]] == [waiting[0]["id"]]

        resolve(system, waiting[0]["id"], "approved")
        assert ticket(system, run_id)["status"] == "queued"
        run_queued(system)
        done = read_task(system, task["id"])
        assert done["status"] == "in_review" and "published" in done["result"]["content"]
        assert done["pending_approvals"] == []
    finally:
        system.db.close()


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


# ----------------------------------------------------------------- a decision before the ticket parks


def test_a_decision_made_before_the_ticket_parks_continues_the_run_when_it_parks(system, monkeypatch):
    proposal = system.proposal()
    accept = {"target": "ready", "reason": "Approved", "executor_type": "agent", "executor_id": "helper"}
    system.client.post(
        f"/company/tasks/{proposal['id']}/transitions", json=accept, headers=headers(STARTER)
    ).raise_for_status()
    run_id = task_run_id(proposal["id"], 1)
    park = system.queue._asettle_ticket
    seen = []

    async def decide_then_park(job_id, attempt, status, *args, **kwargs):
        # The approval is decided while the leg that paused still holds its ticket.
        rows, _ = system.db.get_approvals(run_id=run_id, status="pending")
        system.db.update_approval(rows[0]["id"], expected_status="pending", status="approved", resolved_at=1)
        seen.append(await continue_decided_task_run(system.queue, run_id))
        return await park(job_id, attempt, status, *args, **kwargs)

    monkeypatch.setattr(system.queue, "_asettle_ticket", decide_then_park)
    task = system.execute(proposal["id"], scopes=STARTER)
    # The decision could not continue a ticket still held. Parking it did.
    assert seen == [False] and ticket(system, run_id)["status"] == "queued"

    monkeypatch.setattr(system.queue, "_asettle_ticket", park)
    run_queued(system)
    assert read_task(system, task["id"])["result"]["content"] == "published"


# ----------------------------------------------------------------- what is left alone


@approval(type="audit")
@tool(requires_confirmation=True)
def notify_customers() -> str:
    """Notify the customers."""
    return "notified"


class BothAtOnce(ScriptedModel):
    """Call every scripted tool in the first turn."""

    def invoke(self, messages, tools=None, **kwargs):
        if any(message.role == "tool" for message in messages):
            return super().invoke(messages, tools=tools, **kwargs)
        calls = [
            {"id": f"call-{index}", "type": "function", "function": {"name": name, "arguments": "{}"}}
            for index, (name, _) in enumerate(self.script)
        ]
        return ModelResponse(role="assistant", tool_calls=calls, response_usage=MessageMetrics())


def test_an_audit_tool_that_paused_beside_the_approval_keeps_the_run_paused(system):
    system.helper.tools = [publish_release, notify_customers]
    system.helper.model = BothAtOnce([("publish_release", {}), ("notify_customers", {})])
    task, run_id = paused_task(system)
    waiting = pending(system, run_id)
    # The record names the approval tool only. The audit tool still waits on a person.
    assert [entry["tool_execution"]["tool_name"] for entry in waiting[0]["requirements"]] == ["publish_release"]

    resolve(system, waiting[0]["id"], "approved")
    assert ticket(system, run_id)["status"] == "paused"
    run = system.helper.get_run_output(run_id, session_id=task["session_id"], user_id="alice")
    audit = next(tool for tool in run.tools if tool.tool_name == "notify_customers")
    assert run.status == RunStatus.paused and audit.confirmed is None


@approval
@tool(requires_user_input=True, user_input_fields=["address"])
def ship_release(address: str) -> str:
    """Ship the release to an address."""
    return f"shipped to {address}"


def test_an_approval_given_without_the_input_its_tool_needs_keeps_the_run_paused(system):
    system.helper.tools = [ship_release]
    system.helper.model = ScriptedModel([("ship_release", {})])
    task, run_id = paused_task(system)
    resolve(system, pending(system, run_id)[0]["id"], "approved")
    # The tool still has no address: the run waits for it, and is not run without one.
    assert ticket(system, run_id)["status"] == "paused"
    run = system.helper.get_run_output(run_id, session_id=task["session_id"], user_id="alice")
    assert run.status == RunStatus.paused and run.tools[0].result is None


def test_an_approval_given_with_the_input_its_tool_needs_continues_the_run(system):
    system.helper.tools = [ship_release]
    system.helper.model = ScriptedModel([("ship_release", {})])
    task, run_id = paused_task(system)
    resolve(system, pending(system, run_id)[0]["id"], "approved", values={"address": "1 Main St"})
    assert ticket(system, run_id)["status"] == "queued"
    run_queued(system)
    assert read_task(system, task["id"])["result"]["content"] == "shipped to 1 Main St"


# ----------------------------------------------------------------- a workflow whose step agent asks


@pytest.fixture
def pipeline(tmp_path):
    value = System(tmp_path, pausing="workflow")
    value.stepper.tools = [publish_release]
    value.stepper.model = ScriptedModel([("publish_release", {})])
    value.pipeline.steps = [Step(name="publish", agent=value.stepper)]
    yield value
    value.db.close()


def paused_pipeline(system):
    task, run_id = paused_task(system, executor=("workflow", "pipeline"))
    waiting, _ = system.db.get_approvals(status="pending")
    return task, run_id, waiting


def test_an_approval_a_workflow_step_raised_shows_on_the_task(pipeline):
    task, run_id, waiting = paused_pipeline(pipeline)
    # The record carries the step agent's run, in the Task's session. It still names the Task.
    assert len(waiting) == 1 and waiting[0]["run_id"] != run_id
    assert waiting[0]["session_id"] == task["session_id"]
    assert waiting[0]["context"]["company_task_id"] == task["id"]

    shown = read_task(pipeline, task["id"])
    assert shown["last_run"]["status"] == "PAUSED"
    assert shown["pending_approvals"] == [
        {
            "id": waiting[0]["id"],
            "tool_names": ["publish_release"],
            "pause_type": "confirmation",
            "created_at": waiting[0]["created_at"],
        }
    ]


def test_approving_continues_a_workflow_run_and_the_task_reaches_review(pipeline):
    task, run_id, waiting = paused_pipeline(pipeline)
    resolve(pipeline, waiting[0]["id"], "approved")
    parked = ticket(pipeline, run_id)
    assert parked["status"] == "queued"
    # The ticket carries the step's requirements with the decision applied, as a client would send them.
    sent = json.loads(json.dumps(parked["payload"]["continue"]["step_requirements"]))
    assert [entry["confirmation"] for entry in sent[0]["executor_requirements"]] == [True]

    run_queued(pipeline)
    done = read_task(pipeline, task["id"])
    assert done["status"] == "in_review" and done["result"]["status"] == "COMPLETED"
    assert done["result"]["content"] == "published"
    assert done["pending_approvals"] == [] and ticket(pipeline, run_id)["status"] == "completed"


def test_rejecting_continues_a_workflow_run_with_the_refusal(pipeline):
    task, run_id, waiting = paused_pipeline(pipeline)
    resolve(pipeline, waiting[0]["id"], "rejected")
    assert ticket(pipeline, run_id)["status"] == "queued"

    run_queued(pipeline)
    done = read_task(pipeline, task["id"])
    assert done["status"] == "in_review" and done["result"]["status"] == "COMPLETED"
    # The tool did not run: the step's model was told the call was rejected.
    assert "rejected" in done["result"]["content"] and "published" not in done["result"]["content"]


def test_a_second_approval_of_the_same_step_continues_the_workflow_run_again(pipeline):
    pipeline.stepper.model = ScriptedModel([("publish_release", {}), ("publish_release", {})])
    task, run_id, waiting = paused_pipeline(pipeline)
    resolve(pipeline, waiting[0]["id"], "approved")
    run_queued(pipeline)
    # The step's agent asked again: the run parks, and the Task shows the new approval only.
    again, _ = pipeline.db.get_approvals(status="pending")
    assert ticket(pipeline, run_id)["status"] == "paused" and len(again) == 1 and again[0]["id"] != waiting[0]["id"]
    assert [entry["id"] for entry in read_task(pipeline, task["id"])["pending_approvals"]] == [again[0]["id"]]

    resolve(pipeline, again[0]["id"], "approved")
    assert ticket(pipeline, run_id)["status"] == "queued"
    run_queued(pipeline)
    done = read_task(pipeline, task["id"])
    assert done["status"] == "in_review" and done["result"]["content"] == "published\npublished"


def test_a_tool_that_paused_beside_the_approval_keeps_a_workflow_run_paused(pipeline):
    pipeline.stepper.tools = [publish_release, notify_customers]
    pipeline.stepper.model = BothAtOnce([("publish_release", {}), ("notify_customers", {})])
    task, run_id, waiting = paused_pipeline(pipeline)
    assert [entry["tool_execution"]["tool_name"] for entry in waiting[0]["requirements"]] == ["publish_release"]
    assert [entry["id"] for entry in read_task(pipeline, task["id"])["pending_approvals"]] == [waiting[0]["id"]]

    resolve(pipeline, waiting[0]["id"], "approved")
    # The audit tool still waits on a person: the run is not continued past it.
    assert ticket(pipeline, run_id)["status"] == "paused"
    stored = pipeline.pipeline.get_run_output(run_id, session_id=task["session_id"])
    asked = {entry["tool_execution"]["tool_name"]: entry for entry in stored.step_requirements[0].executor_requirements}
    assert stored.status == RunStatus.paused and asked["notify_customers"]["tool_execution"]["confirmed"] is None
    assert read_task(pipeline, task["id"])["pending_approvals"] == []


class Records:
    def __init__(self, **records):
        self.records = records

    def get_approval(self, approval_id):
        record = self.records.get(approval_id)
        if record is None:
            return None
        return {"id": approval_id, **({"status": record} if isinstance(record, str) else record)}


class Component:
    def __init__(self, **statuses):
        self.db = Records(**statuses)


class Worker:
    def __init__(self, job, run, **statuses):
        self.store = InMemoryQueueStore()
        self.store._jobs[job["id"]] = job
        self.run = run
        self.component = Component(**statuses)

    async def _aread_job_run(self, job):
        return self.component, self.run


def task_ticket(**overrides):
    job = {"id": "run", "job_type": "run", "status": "paused", "component_type": "agent", "component_id": "helper"}
    return {**job, "session_id": "s", "attempt": 1, "payload": {"company_task_id": "task"}, **overrides}


def waits_on(approval_id="a", **fields):
    call = {"tool_name": "publish_release", "requires_confirmation": True, "approval_type": "required", **fields}
    call["approval_id"] = approval_id
    return RunRequirement(tool_execution=ToolExecution(tool_call_id="call-" + call["tool_name"], **call))


def paused_run(*requirements, status=RunStatus.paused):
    return RunOutput(run_id="run", session_id="s", status=status, requirements=list(requirements))


def continued(job, run, **statuses):
    worker = Worker(job, run, **statuses)
    accepted = asyncio.run(continue_decided_task_run(worker, job["id"]))
    return accepted, worker.store._jobs[job["id"]]["status"]


def test_only_a_task_run_with_every_approval_decided_and_nothing_else_to_answer_is_continued():
    assert continued(task_ticket(), paused_run(waits_on()), a="approved") == (True, "queued")
    assert continued(task_ticket(), paused_run(waits_on()), a="rejected") == (True, "queued")
    # A run a person started in a chat is continued by that chat.
    assert continued(task_ticket(payload={}), paused_run(waits_on()), a="approved") == (False, "paused")
    # An approval of the run is still open, or has no record.
    other = {"tool_name": "delete_release", "approval_id": "b"}
    both = [(task_ticket(), paused_run(waits_on(), waits_on(**other))) for _ in range(2)]
    assert continued(*both[0], a="approved", b="pending") == (False, "paused")
    assert continued(*both[1], a="approved") == (False, "paused")
    # A tool that paused beside the approved one waits on a person's own answer.
    for kind in ("audit", None):
        beside = waits_on(tool_name="notify_customers", approval_type=kind, approval_id=None)
        assert continued(task_ticket(), paused_run(waits_on(), beside), a="approved") == (False, "paused")
    # A run that paused for another reason has no decision to act on.
    assert continued(task_ticket(), paused_run()) == (False, "paused")
    # The leg that paused still holds its ticket, or has not saved the pause: parking the ticket asks again.
    assert continued(task_ticket(status="running"), paused_run(waits_on()), a="approved") == (False, "running")
    running = paused_run(waits_on(), status=RunStatus.running)
    assert continued(task_ticket(), running, a="approved") == (False, "paused")
    assert asyncio.run(continue_decided_task_run(None, "run")) is False


def test_an_approval_that_leaves_its_tool_unanswered_keeps_the_run_paused():
    def asks():
        address = UserInputField(name="address", field_type=str)
        fields = {"requires_confirmation": False, "requires_user_input": True, "user_input_schema": [address]}
        return paused_run(waits_on(tool_name="ship_release", **fields))

    def runs_elsewhere():
        fields = {"requires_confirmation": False, "external_execution_required": True}
        return paused_run(waits_on(tool_name="deploy_release", **fields))

    address = {"status": "approved", "resolution_data": {"values": {"address": "1 Main St"}}}
    assert continued(task_ticket(), asks(), a="approved") == (False, "paused")
    assert continued(task_ticket(), asks(), a=address) == (True, "queued")
    result = {"status": "approved", "resolution_data": {"result": "deployed"}}
    assert continued(task_ticket(), runs_elsewhere(), a="approved") == (False, "paused")
    assert continued(task_ticket(), runs_elsewhere(), a=result) == (True, "queued")
    # A rejection leaves nothing to answer.
    for build in (asks, runs_elsewhere):
        assert continued(task_ticket(), build(), a="rejected") == (True, "queued")


def step_waits_on(*requirements, **fields):
    waits = [requirement.to_dict() for requirement in requirements]
    return StepRequirement(step_id="publish", requires_executor_input=True, executor_requirements=waits, **fields)


def paused_workflow_run(*steps):
    return WorkflowRunOutput(run_id="run", session_id="s", status=RunStatus.paused, step_requirements=list(steps))


def continued_workflow(*steps, **statuses):
    job = task_ticket(component_type="workflow", component_id="pipeline")
    worker = Worker(job, paused_workflow_run(*steps), **statuses)
    accepted = asyncio.run(continue_decided_task_run(worker, job["id"]))
    parked = worker.store._jobs[job["id"]]
    return accepted, parked["status"], ((parked["payload"].get("continue") or {}).get("step_requirements"))


def test_a_workflow_run_is_continued_only_when_its_steps_wait_on_decided_approvals_alone():
    def confirmations(sent):
        return [entry["confirmation"] for step in sent for entry in step.get("executor_requirements") or []]

    accepted, status, sent = continued_workflow(step_waits_on(waits_on()), a="approved")
    assert (accepted, status) == (True, "queued") and confirmations(sent) == [True]
    accepted, status, sent = continued_workflow(step_waits_on(waits_on()), a="rejected")
    assert (accepted, status) == (True, "queued") and confirmations(sent) == [False]
    # An approval of the step is still open, or has no record.
    other = waits_on(tool_name="delete_release", approval_id="b")
    assert continued_workflow(step_waits_on(waits_on()), a="pending")[:2] == (False, "paused")
    assert continued_workflow(step_waits_on(waits_on(), other), a="approved", b="pending")[:2] == (False, "paused")
    assert continued_workflow(step_waits_on(waits_on(), other), a="approved")[:2] == (False, "paused")
    # A tool that paused beside the approved one waits on a person's own answer.
    for kind in ("audit", None):
        beside = waits_on(tool_name="notify_customers", approval_type=kind, approval_id=None)
        assert continued_workflow(step_waits_on(waits_on(), beside), a="approved")[:2] == (False, "paused")
    # A step that waits on a person keeps the run paused, with or without a decided approval beside it.
    review = StepRequirement(step_id="review", requires_confirmation=True)
    assert continued_workflow(review)[:2] == (False, "paused")
    assert continued_workflow(review, step_waits_on(waits_on()), a="approved")[:2] == (False, "paused")
    asks = step_waits_on(waits_on(), requires_output_review=True)
    assert continued_workflow(asks, a="approved")[:2] == (False, "paused")
    # A step a person already answered is history: it is sent back as it was.
    answered = StepRequirement(step_id="review", requires_confirmation=True, confirmed=True)
    accepted, status, sent = continued_workflow(answered, step_waits_on(waits_on()), a="approved")
    assert (accepted, status) == (True, "queued")
    assert [step["step_id"] for step in sent] == ["review", "publish"] and sent[0]["confirmed"] is True
    # A run with no step requirements has no decision to act on.
    assert continued_workflow()[:2] == (False, "paused")
    # A step that failed waits on a person to retry or skip it.
    job = task_ticket(component_type="workflow", component_id="pipeline")
    failed = paused_workflow_run(step_waits_on(waits_on()))
    failed.error_requirements = [ErrorRequirement(step_id="publish", error_message="The step failed")]
    assert continued(job, failed, a="approved") == (False, "paused")
