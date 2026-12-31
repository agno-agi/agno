"""Editing a run that is still waiting in the durable queue.

A queued message is two records: the ticket (what a worker executes) and the
PENDING run row (what a UI lists). An edit replaces the input on both, keeps
the run's id and its place in the session, and is refused once a worker has
claimed the ticket.

The HTTP tests drive the real routers through TestClient with a real
QueueWorker that is never started, so nothing claims a ticket unless the test
says so. No model calls.
"""

import asyncio
from types import SimpleNamespace
from typing import Any, Dict, Optional

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from agno.agent import Agent
from agno.db.schemas.jobs import QueuedJob, job_is_editable
from agno.db.sqlite import SqliteDb
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.os import AgentOS
from agno.os.job_queue import QueueWorker, aedit_queued_run, ticket_matches_caller
from agno.team import Team
from agno.workflow import Workflow
from agno.workflow.types import StepInput, StepOutput

SESSION_ID = "s-edit"

COMPONENTS = [
    pytest.param("agents", "qa-agent", id="agent"),
    pytest.param("teams", "qa-team", id="team"),
    pytest.param("workflows", "qa-workflow", id="workflow"),
]


def echo(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(step_input.input))


def make_worker(store: Any, components: Dict[Any, Any]) -> QueueWorker:
    return QueueWorker(
        store=store,
        resolve_component=lambda component_type, component_id, scope=None: components.get(
            (component_type, component_id)
        ),
        config=QueueConfig(durable=True, poll_interval=0.02),
    )


@pytest.fixture()
def harness(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "t.db"))
    agent = Agent(id="qa-agent", name="QA Agent", db=db)
    team = Team(id="qa-team", name="QA Team", members=[Agent(id="qa-member", name="Member")], db=db)
    workflow = Workflow(id="qa-workflow", name="QA Workflow", db=db, steps=[echo])
    app = AgentOS(agents=[agent], teams=[team], workflows=[workflow], telemetry=False).get_app()
    store = InMemoryQueueStore()
    app.state.queue_worker = make_worker(
        store, {("agent", "qa-agent"): agent, ("team", "qa-team"): team, ("workflow", "qa-workflow"): workflow}
    )
    return SimpleNamespace(app=app, store=store, client=TestClient(app, raise_server_exceptions=False))


def submit(harness, plural: str, component_id: str, message: str = "first draft") -> str:
    resp = harness.client.post(
        f"/{plural}/{component_id}/runs",
        data={"message": message, "stream": "false", "background": "true", "session_id": SESSION_ID},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()["run_id"]


def edit(harness, plural: str, component_id: str, run_id: str, message: str = "final wording", **form: str):
    return harness.client.post(
        f"/{plural}/{component_id}/runs/{run_id}/edit", data={"message": message, "session_id": SESSION_ID, **form}
    )


def shown_input(harness, plural: str, component_id: str, run_id: str) -> Any:
    """The input a client reads back from the run poll."""
    resp = harness.client.get(f"/{plural}/{component_id}/runs/{run_id}", params={"session_id": SESSION_ID})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "PENDING"
    run_input = body["run_input"] if "run_input" in body else body["input"]
    return run_input["input_content"] if isinstance(run_input, dict) else run_input


class TestEditRoute:
    @pytest.mark.parametrize("plural,component_id", COMPONENTS)
    def test_edit_replaces_the_input_on_the_ticket_and_the_pending_run(self, harness, plural, component_id):
        run_id = submit(harness, plural, component_id)
        before = dict(harness.store._jobs[run_id]["payload"])
        assert shown_input(harness, plural, component_id, run_id) == "first draft"

        resp = edit(harness, plural, component_id, run_id)

        assert resp.status_code == 200, resp.text
        assert resp.json() == {"run_id": run_id, "session_id": SESSION_ID, "status": "PENDING"}
        ticket = harness.store._jobs[run_id]
        assert ticket["status"] == "queued" and ticket["attempt"] == 0
        assert ticket["payload"] == {**before, "input": "final wording"}, "only the input may change"
        assert shown_input(harness, plural, component_id, run_id) == "final wording"

    @pytest.mark.parametrize("plural,component_id", COMPONENTS)
    def test_edit_is_refused_once_a_worker_has_claimed_the_run(self, harness, plural, component_id):
        run_id = submit(harness, plural, component_id)
        harness.store._jobs[run_id].update(status="running", attempt=1, locked_by="w1")

        resp = edit(harness, plural, component_id, run_id)

        assert resp.status_code == 409, resp.text
        assert harness.store._jobs[run_id]["payload"]["input"] == "first draft"
        resp = harness.client.get(f"/{plural}/{component_id}/runs/{run_id}", params={"session_id": SESSION_ID})
        assert "final wording" not in resp.text, "a refused edit must not show on the run"

    def test_edit_is_refused_for_a_cancelled_run(self, harness):
        run_id = submit(harness, "agents", "qa-agent")
        assert harness.client.post(f"/agents/qa-agent/runs/{run_id}/cancel").status_code == 200

        assert edit(harness, "agents", "qa-agent", run_id).status_code == 409

    def test_unknown_run_is_404(self, harness):
        assert edit(harness, "agents", "qa-agent", "no-such-run").status_code == 404

    def test_a_run_is_not_editable_through_another_component(self, harness):
        run_id = submit(harness, "agents", "qa-agent")

        assert edit(harness, "teams", "qa-team", run_id).status_code == 404
        assert harness.store._jobs[run_id]["payload"]["input"] == "first draft"

    def test_a_run_is_not_editable_through_another_session(self, harness):
        run_id = submit(harness, "agents", "qa-agent")

        assert edit(harness, "agents", "qa-agent", run_id, session_id="someone-elses").status_code == 404
        assert harness.store._jobs[run_id]["payload"]["input"] == "first draft"

    def test_no_queue_means_no_queued_run(self, harness):
        harness.app.state.queue_worker = None

        assert edit(harness, "agents", "qa-agent", "any-run").status_code == 404


# -- The door and the worker, without HTTP ------------------------------------


class Topic(BaseModel):
    topic: str


class RowlessAgent:
    """Component double with no run row: only the ticket carries the input."""

    def __init__(self, input_schema: Any = None) -> None:
        self.id = "agent-1"
        self.input_schema = input_schema
        self.calls: list = []

    async def aget_run_output(self, run_id: str, session_id: Optional[str] = None, user_id: Optional[str] = None):
        return None

    async def arun(self, **kwargs: Any) -> SimpleNamespace:
        from agno.run.base import RunStatus

        self.calls.append(kwargs)
        return SimpleNamespace(status=RunStatus.completed, content="done")


def make_ticket(run_id: str = "r1", **overrides: Any) -> dict:
    fields: Dict[str, Any] = dict(
        id=run_id,
        component_type="agent",
        component_id="agent-1",
        session_id="s1",
        user_id="alice",
        payload={"input": "first draft", "kwargs": {}},
    )
    fields.update(overrides)
    return QueuedJob(**fields).to_dict()


async def door(worker: QueueWorker, run_id: str = "r1", input: Any = "final wording", **overrides: Any) -> dict:
    call: Dict[str, Any] = dict(session_id="s1", user_id="alice", user_scoped=True)
    call.update(overrides)
    return await aedit_queued_run(worker, "agent", "agent-1", run_id, input, **call)


async def stored_input(store: Any, run_id: str = "r1") -> Any:
    return (await store.get_job(run_id))["payload"]["input"]


class TestEditDoor:
    @pytest.mark.asyncio
    async def test_the_owner_edits_their_queued_run(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent()})

        assert await door(worker) == {"run_id": "r1", "session_id": "s1", "status": "PENDING"}
        assert await stored_input(store) == "final wording"

    @pytest.mark.asyncio
    async def test_another_users_queued_run_is_hidden(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent()})

        with pytest.raises(HTTPException) as refused:
            await door(worker, user_id="mallory")

        assert refused.value.status_code == 404
        assert await stored_input(store) == "first draft"

    @pytest.mark.asyncio
    async def test_a_scoped_caller_must_name_the_session(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent()})

        with pytest.raises(HTTPException) as refused:
            await door(worker, session_id=None)

        assert refused.value.status_code == 400
        assert await stored_input(store) == "first draft"

    @pytest.mark.asyncio
    async def test_an_unscoped_caller_edits_without_a_session(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent()})

        await door(worker, session_id=None, user_id=None, user_scoped=False)

        assert await stored_input(store) == "final wording"

    @pytest.mark.asyncio
    async def test_an_edit_must_pass_the_components_input_schema(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket(payload={"input": {"topic": "queues"}, "kwargs": {}}))
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent(input_schema=Topic)})

        with pytest.raises(HTTPException) as refused:
            await door(worker, input={"subject": "not a topic"})

        assert refused.value.status_code == 400
        assert await stored_input(store) == {"topic": "queues"}
        await door(worker, input={"topic": "edits"})
        assert await stored_input(store) == {"topic": "edits"}

    @pytest.mark.asyncio
    async def test_an_input_json_cannot_carry_is_400(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent()})

        with pytest.raises(HTTPException) as refused:
            await door(worker, input=object())

        assert refused.value.status_code == 400
        assert await stored_input(store) == "first draft"

    @pytest.mark.asyncio
    async def test_a_store_that_cannot_edit_is_501(self):
        inner = InMemoryQueueStore()
        await inner.enqueue_job(make_ticket())
        # A custom store that predates edit_job: only the lookup is forwarded.
        worker = make_worker(SimpleNamespace(get_job=inner.get_job), {("agent", "agent-1"): RowlessAgent()})

        with pytest.raises(HTTPException) as refused:
            await door(worker)

        assert refused.value.status_code == 501
        assert await stored_input(inner) == "first draft"

    @pytest.mark.asyncio
    async def test_a_sandboxed_agents_run_is_501(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        agent = RowlessAgent()
        agent.sandbox = object()
        seen: list = []
        agent.aget_run_output = lambda *args, **kwargs: seen.append(args)  # type: ignore[method-assign]
        worker = make_worker(store, {("agent", "agent-1"): agent})

        with pytest.raises(HTTPException) as refused:
            await door(worker)

        assert refused.value.status_code == 501
        assert await stored_input(store) == "first draft"
        assert seen == [], "the run row must not be touched either"

    @pytest.mark.asyncio
    async def test_a_company_task_run_is_not_editable(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket(payload={"input": "do the task", "company_task_id": "t1"}))
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent()})

        with pytest.raises(HTTPException) as refused:
            await door(worker)

        assert refused.value.status_code == 409
        assert await stored_input(store) == "do the task"

    @pytest.mark.asyncio
    async def test_a_run_whose_component_is_gone_is_not_editable(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        worker = make_worker(store, {})

        with pytest.raises(HTTPException) as refused:
            await door(worker)

        assert refused.value.status_code == 409
        assert await stored_input(store) == "first draft"


class TestEditWorker:
    @pytest.mark.asyncio
    async def test_a_claim_that_wins_the_race_refuses_the_edit(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        worker = make_worker(store, {("agent", "agent-1"): RowlessAgent()})
        real_edit = store.edit_job

        async def claim_first(job_id: str, input: Any):
            assert (await store.claim_job("w-other"))["id"] == job_id
            return await real_edit(job_id, input)

        store.edit_job = claim_first  # type: ignore[method-assign]

        assert await worker.aedit_queued("r1", "final wording") is None
        assert await stored_input(store) == "first draft", "the claimed run executes what it was claimed with"

    @pytest.mark.asyncio
    async def test_the_worker_executes_the_edited_input(self):
        store = InMemoryQueueStore()
        await store.enqueue_job(make_ticket())
        agent = RowlessAgent()
        worker = make_worker(store, {("agent", "agent-1"): agent})
        assert await worker.aedit_queued("r1", "final wording") is not None

        await worker.start()
        try:
            for _ in range(200):
                if agent.calls:
                    break
                await asyncio.sleep(0.02)
        finally:
            await worker.stop()

        assert [call["input"] for call in agent.calls] == ["final wording"]


class TestPredicates:
    @pytest.mark.parametrize(
        "changes,editable",
        [
            ({}, True),
            ({"status": "running"}, False),
            ({"status": "paused"}, False),
            ({"status": "cancelled"}, False),
            ({"attempt": 1}, False),
            ({"job_type": "other"}, False),
            ({"payload": {"input": "x", "continue": {"input": "more"}}}, False),
        ],
    )
    def test_job_is_editable(self, changes, editable):
        assert job_is_editable({**make_ticket(), **changes}) is editable

    @pytest.mark.parametrize(
        "caller,matches",
        [
            (dict(component_type="agent", component_id="agent-1", session_id="s1", user_id="alice"), True),
            (dict(component_type="team", component_id="agent-1", session_id="s1", user_id="alice"), False),
            (dict(component_type="agent", component_id="agent-2", session_id="s1", user_id="alice"), False),
            (dict(component_type="agent", component_id="agent-1", session_id="s2", user_id="alice"), False),
            (dict(component_type="agent", component_id="agent-1", session_id="s1", user_id="mallory"), False),
            (dict(component_type="agent", component_id="agent-1", session_id=None, user_id="alice"), True),
        ],
    )
    def test_ticket_matches_caller_when_scoped(self, caller, matches):
        assert ticket_matches_caller(make_ticket(), **caller, user_scoped=True) is matches

    def test_an_unscoped_caller_sees_any_users_ticket(self):
        assert ticket_matches_caller(make_ticket(), "agent", "agent-1", "s1", None, user_scoped=False)

    def test_an_ownerless_ticket_is_visible_to_a_scoped_caller(self):
        assert ticket_matches_caller(make_ticket(user_id=None), "agent", "agent-1", "s1", "alice", user_scoped=True)


class TestScopes:
    @pytest.mark.parametrize("plural", ["agents", "teams", "workflows"])
    def test_editing_a_queued_run_needs_the_run_scope_not_the_write_scope(self, plural):
        from agno.os.scopes import get_default_scope_mappings, get_required_scopes_for_route

        required = get_required_scopes_for_route(get_default_scope_mappings(), "POST", f"/{plural}/c1/runs/r1/edit")

        assert required == [f"{plural}:run"]
