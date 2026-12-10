"""Steering over HTTP, and a steer surviving a queue retry.

The endpoint tests run a real Agent and Team behind a real AgentOS app. The retry tests run a
checkpointed run on the real queue worker, lose the worker after the steer was taken in, and
let a second worker resume the run.
"""

from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS
from agno.os import steering as os_steering
from agno.run import RunStatus
from agno.run import steer as steer_module
from agno.run.steering_management import InMemoryRunSteeringManager, RunSteer
from agno.team.team import Team
from agno.tools import tool
from tests.unit.agent.test_steer_run import _ScriptedModel
from tests.unit.os.test_queue_resume_from_checkpoint import RUN_ID, SESSION_ID, _Harness

STEER = "skip the report, just send the summary"


@pytest.fixture(autouse=True)
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    return fresh


# -- Endpoints ----------------------------------------------------------------


class _App:
    """An agent and a team behind an AgentOS app. The agent's first tool steers its run over HTTP."""

    def __init__(self) -> None:
        self.responses: List[Any] = []
        self.model = _ScriptedModel([[("first", {})], [("second", {})]])

        @tool
        def first() -> str:
            """The batch that is running when the steer arrives."""
            self.responses.append(self.steer("agents/agent-1", RUN_ID, session_id=SESSION_ID))
            return "first done"

        @tool
        def second() -> str:
            """The batch after the steer."""
            return "second done"

        @tool(requires_confirmation=True)
        def send_email() -> str:
            """Needs a person's approval."""
            return "email sent"

        self.agent = Agent(
            id="agent-1", model=self.model, tools=[first, second, send_email], db=InMemoryDb(), telemetry=False
        )
        member = Agent(id="member", name="Member", model=_ScriptedModel([]), telemetry=False)
        self.team = Team(id="team-1", model=_ScriptedModel([]), members=[member], db=InMemoryDb(), telemetry=False)
        app = AgentOS(agents=[self.agent], teams=[self.team], telemetry=False).get_app()
        self.client = TestClient(app, raise_server_exceptions=False)

    def steer(self, component: str, run_id: str, input: Optional[str] = STEER, session_id: Optional[str] = None) -> Any:
        data: Dict[str, Any] = {} if input is None else {"input": input}
        params = {"session_id": session_id} if session_id else {}
        return self.client.post(f"/{component}/runs/{run_id}/steer", data=data, params=params)


@pytest.fixture
def app() -> _App:
    return _App()


def _pending(manager: InMemoryRunSteeringManager, run_id: str = RUN_ID) -> List[RunSteer]:
    return manager.get_pending_steers(run_id)


@pytest.mark.parametrize("component", ["agents/agent-1", "teams/team-1"])
def test_steer_is_accepted_and_held_for_the_run(app: _App, manager, component: str):
    response = app.steer(component, RUN_ID)

    assert response.status_code == 202
    body = response.json()
    assert body["run_id"] == RUN_ID
    assert [(s.id, s.content) for s in _pending(manager)] == [(body["steer_id"], STEER)]


@pytest.mark.parametrize("component", ["agents/agent-1", "teams/team-1"])
@pytest.mark.parametrize("sent, held", [(None, False), ("false", False), ("true", True)])
def test_steer_carries_whether_it_interrupts(app: _App, manager, component: str, sent: Optional[str], held: bool):
    data = {"input": STEER} if sent is None else {"input": STEER, "interrupt": sent}

    response = app.client.post(f"/{component}/runs/any-run/steer", data=data)

    assert response.status_code == 202
    assert [steer.interrupt for steer in manager.get_pending_steers("any-run")] == [held]


def test_a_run_steered_over_http_takes_the_message_in(app: _App, manager):
    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [202]
    steer_id = app.responses[0].json()["steer_id"]
    assert app.model.calls[1][-2:] == [("tool", "first done"), ("user", STEER)]
    assert [m.id for m in done.messages].count(steer_id) == 1
    assert _pending(manager) == []


def test_a_finished_run_cannot_be_steered(app: _App, manager):
    app.model._plan = []
    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert done.status == RunStatus.completed

    response = app.steer("agents/agent-1", RUN_ID)

    assert response.status_code == 409
    assert "COMPLETED" in response.json()["detail"]
    assert _pending(manager) == []


def test_a_paused_run_cannot_be_steered(app: _App, manager):
    app.model._plan = [[("send_email", {})]]
    paused = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert paused.status == RunStatus.paused

    response = app.steer("agents/agent-1", RUN_ID)

    assert response.status_code == 409
    assert _pending(manager) == []


def test_a_paused_run_that_is_being_continued_can_be_steered(app: _App, manager):
    # A foreground continue does not store the run before it executes: its row still reads PAUSED.
    app.model._plan = [[("send_email", {})], [("first", {})]]
    paused = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert paused.status == RunStatus.paused
    for requirement in paused.active_requirements:
        requirement.confirm()

    done = app.agent.continue_run(run_id=RUN_ID, session_id=SESSION_ID, requirements=paused.requirements)

    assert [r.status_code for r in app.responses] == [202]
    steer_id = app.responses[0].json()["steer_id"]
    assert done.status == RunStatus.completed
    assert [m.id for m in done.messages].count(steer_id) == 1
    assert _pending(manager) == []


@pytest.mark.parametrize(
    "stored, executing, expected",
    [
        ("PAUSED", True, 202),
        ("ERROR", True, 202),  # continued after a failure
        ("PAUSED", False, 409),
        ("ERROR", False, 409),
        ("COMPLETED", True, 409),  # a finished run is finished, whatever is still registered
        ("CANCELLED", True, 409),
    ],
)
def test_only_a_run_that_can_be_continued_is_taken_as_executing_again(
    app: _App, manager, monkeypatch, stored: str, executing: bool, expected: int
):
    from agno.run.cancel import cleanup_run, register_run

    async def _status(db: Any, run_id: str) -> str:
        return stored

    monkeypatch.setattr(os_steering, "_aread_run_status", _status)
    if executing:
        register_run(RUN_ID)
    try:
        assert app.steer("agents/agent-1", RUN_ID).status_code == expected
    finally:
        cleanup_run(RUN_ID)


@pytest.mark.parametrize("ticket_status, expected", [("queued", 202), ("running", 202), ("paused", 409), (None, 409)])
def test_a_run_the_queue_still_has_work_on_can_be_steered(
    app: _App, manager, ticket_status: Optional[str], expected: int
):
    # The run row reads PAUSED, as it does while a continue waits for a worker.
    app.model._plan = [[("send_email", {})]]
    app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    class _Store:
        async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
            return {"id": job_id, "status": ticket_status} if ticket_status else None

    class _Worker:
        store = _Store()

    app.client.app.state.queue_worker = _Worker()  # type: ignore[attr-defined]

    assert app.steer("agents/agent-1", RUN_ID).status_code == expected
    assert len(_pending(manager)) == (1 if expected == 202 else 0)


def _hold_run_with(app: _App, locked_by: str, worker_id: str) -> None:
    """A queue ticket that says a worker is executing the run."""

    class _Store:
        async def get_job(self, job_id: str) -> Dict[str, Any]:
            return {"id": job_id, "status": "running", "locked_by": locked_by}

    class _Worker:
        store = _Store()

    _Worker.worker_id = worker_id  # type: ignore[attr-defined]
    app.client.app.state.queue_worker = _Worker()  # type: ignore[attr-defined]


def test_a_steer_this_process_cannot_deliver_is_refused(app: _App, manager):
    # Another process's worker holds the run, and the in-memory manager is read by this process only.
    _hold_run_with(app, locked_by="worker-b", worker_id="worker-a")

    response = app.steer("agents/agent-1", RUN_ID)

    assert response.status_code == 409
    assert "another process" in response.json()["detail"]
    assert _pending(manager) == []


def test_a_run_this_process_holds_is_steered(app: _App, manager):
    _hold_run_with(app, locked_by="worker-a", worker_id="worker-a")

    assert app.steer("agents/agent-1", RUN_ID).status_code == 202
    assert len(_pending(manager)) == 1


def test_a_shared_manager_steers_a_run_another_process_holds(app: _App, monkeypatch):
    class _Shared(InMemoryRunSteeringManager):
        reaches_other_processes = True

    shared = _Shared()
    monkeypatch.setattr(steer_module, "_steering_manager", shared)
    _hold_run_with(app, locked_by="worker-b", worker_id="worker-a")

    assert app.steer("agents/agent-1", RUN_ID).status_code == 202
    assert len(shared.get_pending_steers(RUN_ID)) == 1


@pytest.mark.parametrize("input, status", [("   ", 400), (None, 422)])
def test_a_steer_needs_text(app: _App, manager, input: Optional[str], status: int):
    assert app.steer("agents/agent-1", RUN_ID, input=input).status_code == status
    assert _pending(manager) == []


@pytest.mark.parametrize("component", ["agents/unknown", "teams/unknown"])
def test_unknown_component_is_not_found(app: _App, manager, component: str):
    assert app.steer(component, RUN_ID).status_code == 404
    assert _pending(manager) == []


def test_a_steer_that_cannot_be_held_is_refused(app: _App, monkeypatch):
    class _Down(InMemoryRunSteeringManager):
        async def aadd_steer(self, run_id: str, steer: RunSteer) -> None:
            raise ConnectionError("down")

    monkeypatch.setattr(steer_module, "_steering_manager", _Down())

    assert app.steer("agents/agent-1", RUN_ID).status_code == 503


def test_a_scoped_caller_must_own_the_run(app: _App, manager, monkeypatch):
    # The run belongs to another user's session.
    app.model._plan = [[("second", {})]]
    app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID, user_id="owner")
    monkeypatch.setattr(os_steering, "get_scoped_user_id", lambda request: "intruder")

    assert app.steer("agents/agent-1", RUN_ID).status_code == 400  # no session_id
    assert app.steer("agents/agent-1", RUN_ID, session_id=SESSION_ID).status_code == 404
    assert app.steer("teams/team-1", RUN_ID, session_id=SESSION_ID).status_code == 404
    assert _pending(manager) == []

    # The owner gets past the ownership check; the run has finished, which is what they are told.
    monkeypatch.setattr(os_steering, "get_scoped_user_id", lambda request: "owner")
    assert app.steer("agents/agent-1", RUN_ID, session_id=SESSION_ID).status_code == 409


def test_steer_routes_are_documented(app: _App):
    paths = app.client.get("/openapi.json").json()["paths"]

    assert paths["/agents/{agent_id}/runs/{run_id}/steer"]["post"]["operationId"] == "steer_agent_run"
    assert paths["/teams/{team_id}/runs/{run_id}/steer"]["post"]["operationId"] == "steer_team_run"


# -- A steer and a queue retry ------------------------------------------------


def _steer_messages(run: Any, steer: RunSteer) -> List[Any]:
    return [m for m in run.messages if m.id == steer.id]


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_resumed_run_keeps_the_steer_it_had_taken_in(component_type: str, manager):
    harness = _Harness(component_type)
    await harness.enqueue()
    steer = await Agent.asteer_run(RUN_ID, STEER)

    # Attempt 1 takes the steer in after its first batch, checkpoints, and is lost in the second.
    await harness.lose_first_worker_mid_run()
    assert len(_steer_messages(await harness.stored_run(), steer)) == 1
    assert _pending(manager) == []

    ticket = await harness.run_second_attempt()

    assert harness.tool_calls == ["create_record", "slow_step", "slow_step", "finish"]
    assert (ticket["status"], ticket["attempt"]) == ("completed", 2)
    run = await harness.stored_run()
    assert run.status == RunStatus.completed
    kept = [(m.role, m.content) for m in run.messages if m.role in ("user", "tool")]
    assert kept[:3] == [("user", "go"), ("tool", "record A created"), ("user", STEER)]
    assert len(_steer_messages(run, steer)) == 1


@pytest.mark.asyncio
async def test_resumed_run_does_not_take_an_unacknowledged_steer_in_twice(manager):
    harness = _Harness()
    await harness.enqueue()
    steer = await Agent.asteer_run(RUN_ID, STEER)
    await harness.lose_first_worker_mid_run()
    # The worker was lost after the checkpoint and before the acknowledgement.
    manager.add_steer(RUN_ID, steer)

    await harness.run_second_attempt()

    run = await harness.stored_run()
    assert run.status == RunStatus.completed
    assert len(_steer_messages(run, steer)) == 1
    assert _pending(manager) == []


@pytest.mark.asyncio
async def test_steer_sent_while_no_worker_holds_the_run_reaches_the_next_attempt(manager):
    harness = _Harness()
    await harness.enqueue()
    await harness.lose_first_worker_mid_run()
    steer = await Agent.asteer_run(RUN_ID, STEER)

    await harness.run_second_attempt()

    # Taken in after the batch the second attempt repeats.
    run = await harness.stored_run()
    kept = [(m.role, m.content) for m in run.messages if m.role in ("user", "tool")]
    assert kept == [
        ("user", "go"),
        ("tool", "record A created"),
        ("tool", "slow step done"),
        ("user", STEER),
        ("tool", "finished"),
    ]
    assert len(_steer_messages(run, steer)) == 1
    assert _pending(manager) == []


@pytest.mark.asyncio
async def test_run_without_checkpointing_loses_the_steer_when_it_starts_over(manager):
    harness = _Harness(checkpoint=None)
    await harness.enqueue()
    steer = await Agent.asteer_run(RUN_ID, STEER)
    await harness.lose_first_worker_mid_run()

    await harness.run_second_attempt()

    # Nothing of the first attempt is kept, the steer it had taken in included.
    run = await harness.stored_run()
    assert run.status == RunStatus.completed
    assert _steer_messages(run, steer) == []
