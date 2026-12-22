"""Steering over HTTP, and a steer surviving a queue retry.

The endpoint tests run a real Agent and Team behind a real AgentOS app. The retry tests run a
checkpointed run on the real queue worker, lose the worker after the steer was taken in, and
let a second worker resume the run.
"""

from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.job_queue.store import InMemoryQueueStore
from agno.os import AgentOS
from agno.os import steering as os_steering
from agno.run import RunStatus
from agno.run import steer as steer_module
from agno.run.steering_management import InMemoryRunSteeringManager, RunSteer
from agno.team.team import Team
from agno.tools import tool
from agno.workflow import Step, Workflow
from tests.unit.agent.test_steer_run import _ScriptedModel
from tests.unit.os.test_queue_resume_from_checkpoint import RUN_ID, SESSION_ID, _Harness

STEER = "skip the report, just send the summary"


@pytest.fixture(autouse=True)
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    return fresh


# -- Endpoints ----------------------------------------------------------------


class _Authorized(BaseHTTPMiddleware):
    """What the JWT middleware leaves on a request: a caller who may run every component, with no user isolation."""

    async def dispatch(self, request: Any, call_next: Any) -> Any:
        request.state.user_id = "caller"
        request.state.scopes = [
            "agents:agent-1:run",
            "agents:agent-2:run",
            "teams:team-1:run",
            "workflows:workflow-1:run",
        ]
        request.state.user_isolation_enabled = False
        request.state.authorization_enabled = True
        return await call_next(request)


class _App:
    """Two agents and a team behind an AgentOS app. One tool of the first agent steers its run over HTTP."""

    def __init__(
        self,
        authorized: bool = False,
        steer_through: str = "agents/agent-1",
        steer_in: str = "first",
        checkpoint: Optional[str] = None,
    ) -> None:
        self.responses: List[Any] = []
        self.model = _ScriptedModel([[("first", {})], [("second", {})]])
        self.steer_through = steer_through
        self.steer_session_id = SESSION_ID

        def _steer_in(batch: str) -> None:
            if batch == steer_in:
                self.responses.append(self.steer(self.steer_through, RUN_ID, session_id=self.steer_session_id))

        @tool
        def first() -> str:
            """The first batch."""
            _steer_in("first")
            return "first done"

        @tool
        def second() -> str:
            """The second batch."""
            _steer_in("second")
            return "second done"

        @tool(requires_confirmation=True)
        def send_email() -> str:
            """Needs a person's approval."""
            return "email sent"

        db = InMemoryDb()
        self.agent = Agent(
            id="agent-1",
            model=self.model,
            tools=[first, second, send_email],
            db=db,
            checkpoint=checkpoint,
            telemetry=False,
        )
        other = Agent(id="agent-2", model=_ScriptedModel([]), db=db, telemetry=False)
        self.other = other
        member = Agent(id="member", name="Member", model=_ScriptedModel([]), telemetry=False)
        self.team = Team(
            id="team-1",
            model=_ScriptedModel([[("first", {})], [("second", {})]]),
            tools=[first, second],
            members=[member],
            db=db,
            telemetry=False,
        )
        step_agent = Agent(id="step-agent", model=_ScriptedModel([]), telemetry=False)
        self.workflow = Workflow(id="workflow-1", steps=[Step(name="only", agent=step_agent)], db=db, telemetry=False)
        app = AgentOS(
            agents=[self.agent, other], teams=[self.team], workflows=[self.workflow], telemetry=False
        ).get_app()
        if authorized:
            app.add_middleware(_Authorized)
        self.client = TestClient(app, raise_server_exceptions=False)

    def steer(self, component: str, run_id: str, input: Optional[str] = STEER, session_id: Optional[str] = None) -> Any:
        data: Dict[str, Any] = {} if input is None else {"input": input}
        params = {"session_id": session_id} if session_id else {}
        return self.client.post(f"/{component}/runs/{run_id}/steer", data=data, params=params)


@pytest.fixture
def app() -> _App:
    return _App()


@pytest.fixture
def executing():
    """The run is registered as executing in this process, with nothing stored yet."""
    from agno.run.cancel import cleanup_run, register_run

    register_run(RUN_ID)
    yield
    cleanup_run(RUN_ID)


@pytest.fixture
def executing_elsewhere():
    """A cancellation manager shared between processes lists the run, which another process registered."""
    from agno.run.cancel import get_cancellation_manager

    get_cancellation_manager().register_run(RUN_ID)
    yield
    get_cancellation_manager().cleanup_run(RUN_ID)


def _pending(manager: InMemoryRunSteeringManager, run_id: str = RUN_ID) -> List[RunSteer]:
    return manager.get_pending_steers(run_id)


@pytest.mark.parametrize("component", ["agents/agent-1", "teams/team-1"])
def test_steer_is_accepted_and_held_for_the_run(app: _App, manager, executing, component: str):
    response = app.steer(component, RUN_ID)

    assert response.status_code == 202
    body = response.json()
    assert body["run_id"] == RUN_ID
    assert [(s.id, s.content) for s in _pending(manager)] == [(body["steer_id"], STEER)]


@pytest.mark.parametrize("component", ["agents/agent-1", "teams/team-1"])
def test_a_steer_sent_again_with_its_id_interrupts_once(app: _App, manager, executing, component: str):
    steer_id = app.steer(component, RUN_ID).json()["steer_id"]

    response = app.client.post(
        f"/{component}/runs/{RUN_ID}/steer",
        data={"input": STEER, "steer_id": steer_id, "interrupt": "true"},
    )

    assert response.status_code == 202
    assert response.json() == {"run_id": RUN_ID, "steer_id": steer_id}
    assert [(s.id, s.content, s.interrupt) for s in _pending(manager)] == [(steer_id, STEER, True)]


@pytest.mark.parametrize(
    "data", [{"steer_id": "s1"}, {"queued_run_id": "q1", "steer_id": "s1"}, {"input": STEER, "steer_id": "   "}]
)
def test_a_steer_id_needs_text_and_cannot_name_a_queued_run(app: _App, manager, executing, data: Dict[str, str]):
    response = app.client.post(f"/agents/agent-1/runs/{RUN_ID}/steer", data=data)

    assert response.status_code == 422
    assert _pending(manager) == []


@pytest.mark.parametrize("component", ["agents/agent-1", "teams/team-1"])
@pytest.mark.parametrize("sent, held", [(None, False), ("false", False), ("true", True)])
def test_steer_carries_whether_it_interrupts(
    app: _App, manager, executing, component: str, sent: Optional[str], held: bool
):
    data = {"input": STEER} if sent is None else {"input": STEER, "interrupt": sent}

    response = app.client.post(f"/{component}/runs/{RUN_ID}/steer", data=data)

    assert response.status_code == 202
    assert [steer.interrupt for steer in _pending(manager)] == [held]


def test_a_steer_held_in_this_process_needs_a_run_that_executes_in_it(app: _App, manager, executing_elsewhere):
    # The in-memory steering manager is read by this process only: the run would never take the steer in.
    response = app.steer("agents/agent-1", RUN_ID)

    assert response.status_code == 404
    assert _pending(manager) == []


def test_a_shared_manager_steers_a_run_that_executes_elsewhere(app: _App, monkeypatch, executing_elsewhere):
    class _Shared(InMemoryRunSteeringManager):
        reaches_other_processes = True

    shared = _Shared()
    monkeypatch.setattr(steer_module, "_steering_manager", shared)

    assert app.steer("agents/agent-1", RUN_ID).status_code == 202
    assert len(shared.get_pending_steers(RUN_ID)) == 1


def test_a_run_steered_over_http_takes_the_message_in(app: _App, manager):
    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [202]
    steer_id = app.responses[0].json()["steer_id"]
    assert app.model.calls[1][-2:] == [("tool", "first done"), ("user", STEER)]
    assert [m.id for m in done.messages].count(steer_id) == 1
    assert _pending(manager) == []


def test_a_run_nobody_knows_cannot_be_steered(app: _App, manager):
    # No stored row, no queue ticket, nothing executing: the steer would be held for nothing.
    response = app.steer("agents/agent-1", "no-such-run")

    assert response.status_code == 404
    assert _pending(manager, "no-such-run") == []


def test_a_run_that_executes_nowhere_this_process_reaches_cannot_be_steered(app: _App, manager, monkeypatch):
    # The row says the run is executing, and nothing in this process is: another process has it, or it died.
    async def _status(db: Any, run_id: str) -> str:
        return "RUNNING"

    monkeypatch.setattr(os_steering, "_aread_run_status", _status)

    response = app.steer("agents/agent-1", RUN_ID)

    assert response.status_code == 409
    assert "QueueConfig(redis=...)" in response.json()["detail"]
    assert _pending(manager) == []


def test_a_shared_manager_holds_a_steer_for_a_run_this_process_cannot_see(app: _App, monkeypatch):
    # Steers reach every process and the runs of other processes are not listed here: it cannot be told.
    class _Shared(InMemoryRunSteeringManager):
        reaches_other_processes = True

    shared = _Shared()
    monkeypatch.setattr(steer_module, "_steering_manager", shared)

    assert app.steer("agents/agent-1", RUN_ID).status_code == 202
    assert len(shared.get_pending_steers(RUN_ID)) == 1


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

    _queue_with(app, {"status": ticket_status} if ticket_status else None)

    assert app.steer("agents/agent-1", RUN_ID).status_code == expected
    assert len(_pending(manager)) == (1 if expected == 202 else 0)


def _queue_with(app: _App, ticket: Optional[Dict[str, Any]], shared: bool = False) -> None:
    """A queue whose ticket for the run is ``ticket``. ``shared``: other processes claim from it too."""

    class _Store(object if shared else InMemoryQueueStore):  # type: ignore[misc]
        async def get_job(self, job_id: str, strict: bool = False) -> Optional[Dict[str, Any]]:
            return {"id": job_id, **ticket} if ticket else None

    class _Worker:
        store = _Store()

    app.client.app.state.queue_worker = _Worker()  # type: ignore[attr-defined]


def test_a_steer_for_a_run_that_waits_in_a_shared_queue_is_refused(app: _App, manager):
    # A worker of any process may claim the run, and the in-memory manager is read by this process only.
    _queue_with(app, {"status": "queued"}, shared=True)

    response = app.steer("agents/agent-1", RUN_ID)

    assert response.status_code == 409
    assert "another process" in response.json()["detail"]
    assert _pending(manager) == []


def test_a_shared_manager_steers_a_run_that_waits_in_a_shared_queue(app: _App, monkeypatch):
    class _Shared(InMemoryRunSteeringManager):
        reaches_other_processes = True

    shared = _Shared()
    monkeypatch.setattr(steer_module, "_steering_manager", shared)
    _queue_with(app, {"status": "queued"}, shared=True)

    assert app.steer("agents/agent-1", RUN_ID).status_code == 202
    assert len(shared.get_pending_steers(RUN_ID)) == 1


def test_a_queue_store_says_for_itself_whether_other_processes_claim_from_it(app: _App, manager):
    # A custom store of one process is not taken for a shared one because of its class.
    class _OwnStore:
        reaches_other_processes = False

        async def get_job(self, job_id: str) -> Dict[str, Any]:
            return {"id": job_id, "status": "queued"}

    class _Worker:
        store = _OwnStore()

    app.client.app.state.queue_worker = _Worker()  # type: ignore[attr-defined]

    assert app.steer("agents/agent-1", RUN_ID).status_code == 202
    assert len(_pending(manager)) == 1


@pytest.mark.parametrize(
    "steers_reach, cancellation_reaches, out_of_reach",
    [
        (False, False, True),
        (False, True, True),
        (True, True, True),
        # A cancellation manager of one process cannot say a run it does not list executes nowhere.
        (True, False, False),
    ],
)
def test_a_cancellation_manager_says_for_itself_whether_it_lists_every_process(
    monkeypatch, steers_reach: bool, cancellation_reaches: bool, out_of_reach: bool
):
    from types import SimpleNamespace

    from agno.os import steering
    from agno.run import cancel as cancel_module

    class _Steering(InMemoryRunSteeringManager):
        reaches_other_processes = steers_reach

    monkeypatch.setattr(steer_module, "_steering_manager", _Steering())
    # Neither in-memory manager nor a subclass of one: only what the manager says of itself counts.
    custom = SimpleNamespace(reaches_other_processes=cancellation_reaches)
    monkeypatch.setattr(cancel_module, "_cancellation_manager", custom)

    assert steering._unregistered_run_is_out_of_reach() is out_of_reach


def test_the_managers_and_the_queue_store_say_which_processes_they_reach():
    from agno.run.cancellation_management.base import BaseRunCancellationManager
    from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager

    # A backend that does not say is taken to be shared.
    assert BaseRunCancellationManager.reaches_other_processes is True
    assert InMemoryRunCancellationManager.reaches_other_processes is False
    assert InMemoryQueueStore.reaches_other_processes is False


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
def test_a_steer_needs_text(app: _App, manager, executing, input: Optional[str], status: int):
    assert app.steer("agents/agent-1", RUN_ID, input=input).status_code == status
    assert _pending(manager) == []


@pytest.mark.parametrize("stream", [False, True])
def test_a_step_of_a_workflow_is_not_steered_under_the_run_id_of_its_workflow(app: _App, manager, stream: bool):
    # The step runs under its own run id and reads the steers sent to that one. A steer sent to the
    # workflow's run id through the step's agent was accepted, and nothing ever read it.
    workflow = Workflow(id="workflow-2", steps=[Step(name="only", agent=app.agent)], telemetry=False)
    app.model._plan = [[("first", {})]]

    result = workflow.run("go", run_id=RUN_ID, session_id=SESSION_ID, stream=stream)
    if stream:
        list(result)

    assert [r.status_code for r in app.responses] == [404]
    assert _pending(manager) == []


def test_a_steer_without_text_is_told_so_whatever_the_run(app: _App, manager):
    # The request is wrong whichever run it names: it is not answered as a run that was not found
    # or one that is not executing.
    assert app.steer("agents/agent-1", "no-such-run", input="   ").status_code == 400
    app.model._plan = []
    app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert app.steer("agents/agent-1", RUN_ID, input="   ").status_code == 400


@pytest.mark.parametrize("component", ["agents/agent-1", "teams/team-1"])
def test_a_run_that_is_being_cancelled_says_so(app: _App, manager, component: str):
    from agno.run.cancel import cancel_run

    owner = app.agent if component.startswith("agents") else app.team
    responses: List[Any] = []

    @tool
    def third() -> str:
        """Somebody cancels the run while this executes, and then a steer arrives."""
        cancel_run(RUN_ID)
        responses.append(app.steer(component, RUN_ID))
        return "third done"

    owner.tools = [third]
    owner.model._plan = [[("third", {})]]
    owner.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    # It was told to set up Redis, which is not what is in the way.
    assert [r.status_code for r in responses] == [409]
    assert "being cancelled" in responses[0].json()["detail"]
    assert "QueueConfig" not in responses[0].json()["detail"]
    assert _pending(manager) == []


@pytest.mark.parametrize("component, component_class", [("agents/agent-1", Agent), ("teams/team-1", Team)])
def test_the_steer_is_held_by_the_component_the_route_names(
    app: _App, manager, executing, monkeypatch, component: str, component_class: Any
):
    # The route requires the component to have asteer_run, so it is the one called.
    held: List[tuple] = []
    hold = component_class.asteer_run

    async def _asteer_run(run_id: str, input: str, interrupt: bool = False) -> RunSteer:
        held.append((run_id, input, interrupt))
        return await hold(run_id, input, interrupt=interrupt)

    monkeypatch.setattr(component_class, "asteer_run", staticmethod(_asteer_run))

    assert app.steer(component, RUN_ID).status_code == 202
    assert held == [(RUN_ID, STEER, False)]
    assert len(_pending(manager)) == 1


@pytest.mark.parametrize("component", ["agents/unknown", "teams/unknown"])
def test_unknown_component_is_not_found(app: _App, manager, component: str):
    assert app.steer(component, RUN_ID).status_code == 404
    assert _pending(manager) == []


def test_a_steer_that_cannot_be_held_is_refused(app: _App, executing, monkeypatch):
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


@pytest.mark.parametrize(
    "caller, session_id, route, expected",
    [
        ("owner", SESSION_ID, "agents/agent-1", 202),
        ("intruder", SESSION_ID, "agents/agent-1", 404),
        ("owner", "another-session", "agents/agent-1", 404),
        ("owner", SESSION_ID, "agents/agent-2", 404),
    ],
)
def test_a_scoped_caller_steers_their_own_run_before_it_stores_anything(
    manager, monkeypatch, caller: str, session_id: str, route: str, expected: int
):
    # A foreground run stores nothing until it ends. What it says while it executes ties it to its owner.
    app = _App()
    monkeypatch.setattr(os_steering, "get_scoped_user_id", lambda request: caller)
    app.steer_session_id = session_id
    app.steer_through = route

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID, user_id="owner")

    assert [r.status_code for r in app.responses] == [expected]
    assert (STEER in [m.content for m in done.messages]) == (expected == 202)
    assert _pending(manager) == []


# With authorization on, the caller was let through for the component in the path. The run they name
# has to be a run of that component: a steer puts a message in front of the run's model.


@pytest.mark.parametrize("route", ["agents/agent-2", "teams/team-1"])
def test_an_authorized_caller_cannot_steer_a_run_through_another_component(manager, route: str):
    # The run of agent-1 has stored nothing yet when the steer names it through another component.
    app = _App(authorized=True, steer_through=route)

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [404]
    assert STEER not in [m.content for m in done.messages]
    assert _pending(manager) == []


@pytest.mark.parametrize("route, expected", [("agents/agent-1", 202), ("agents/agent-2", 404), ("teams/team-1", 404)])
def test_an_authorized_caller_steers_a_stored_run_of_the_component(manager, route: str, expected: int):
    # The checkpoint after the first batch stored the run, so the second batch can be tied to agent-1.
    app = _App(authorized=True, steer_through=route, steer_in="second", checkpoint="tool-batch")

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [expected]
    assert (STEER in [m.content for m in done.messages]) == (expected == 202)
    assert _pending(manager) == []


@pytest.mark.parametrize(
    "component_type, component_id, expected",
    [("agent", "agent-1", 202), ("agent", "agent-2", 404), ("team", "agent-1", 404)],
)
def test_an_authorized_caller_steers_a_queued_run_of_the_component(
    manager, component_type: str, component_id: str, expected: int
):
    # A run the queue holds has a ticket that names its component before anything is stored.
    app = _App(authorized=True)

    _queue_with(app, {"status": "queued", "component_type": component_type, "component_id": component_id})

    assert app.steer("agents/agent-1", RUN_ID).status_code == expected
    assert len(_pending(manager)) == (1 if expected == 202 else 0)


@pytest.mark.parametrize("runs_as", ["agent", "team"])
def test_an_authorized_caller_steers_a_run_of_the_component_before_it_stores_anything(manager, runs_as: str):
    # A foreground run stores nothing until its first checkpoint, or until it ends without one.
    # Until then what the run says while it executes ties it to its component.
    app = _App(authorized=True, steer_through="agents/agent-1" if runs_as == "agent" else "teams/team-1")
    component = app.agent if runs_as == "agent" else app.team

    done = component.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [202]
    assert [m.id for m in done.messages].count(app.responses[0].json()["steer_id"]) == 1
    assert _pending(manager) == []


@pytest.mark.asyncio
async def test_an_authorized_caller_steers_an_async_run_before_it_stores_anything(manager):
    app = _App(authorized=True)

    done = await app.agent.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [202]
    assert [m.id for m in done.messages].count(app.responses[0].json()["steer_id"]) == 1


def test_an_authorized_caller_cannot_steer_a_run_whose_owner_is_not_kept(manager, monkeypatch):
    # A cancellation manager that keeps no owner leaves a run with no stored row tied to nothing:
    # the steer is refused rather than taken on trust.
    from agno.run import cancel as cancel_module
    from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager

    class _KeepsNoOwner(InMemoryRunCancellationManager):
        def set_run_owner(self, run_id: str, owner: Any) -> None:
            pass

    monkeypatch.setattr(cancel_module, "_cancellation_manager", _KeepsNoOwner())
    app = _App(authorized=True)

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [404]
    assert STEER not in [m.content for m in done.messages]
    assert _pending(manager) == []


# -- Two runs under one run id ------------------------------------------------
# A caller chooses the run_id of a new run. Steers, cancellation and who a run belongs to are keyed
# on it, so a run started under the id of another run must not let its caller act on that run.


class _SteersWhileItAnswers(_ScriptedModel):
    """The second run steers through its own component while it is in a model call."""

    def __init__(self, app: "_App", route: str, session_id: Optional[str] = None):
        super().__init__([])
        self._app, self._route, self._session_id = app, route, session_id

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> Any:
        self._app.responses.append(self._app.steer(self._route, RUN_ID, session_id=self._session_id))
        return super()._next(args, kwargs)


@pytest.mark.parametrize("route", ["agents/agent-2", "teams/team-1", "workflows/workflow-1"])
def test_a_run_cannot_be_started_over_http_under_the_id_of_an_executing_run(manager, route: str):
    from agno.run.cancel import get_run_owner

    app = _App(authorized=True, steer_in="never")
    started: List[Any] = []
    owners: List[Any] = []

    @tool
    def third() -> str:
        """Another caller starts a run under this run's id while it executes."""
        owners.append(get_run_owner(RUN_ID))
        started.append(app.client.post(f"/{route}/runs", data={"message": "go", "run_id": RUN_ID, "stream": "false"}))
        owners.append(get_run_owner(RUN_ID))
        return "third done"

    app.agent.tools = [third]
    app.model._plan = [[("third", {})]]

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in started] == [409]
    assert "run_id" in started[0].json()["detail"]
    # The run is still the first agent's, and still registered.
    assert owners[0] == owners[1] and owners[0].component_id == "agent-1"
    assert done.status == RunStatus.completed


def test_a_new_run_id_and_the_id_of_a_finished_run_are_accepted(app: _App, manager):
    app.model._plan = []
    app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    for run_id in (RUN_ID, "a-new-run"):
        response = app.client.post("/agents/agent-2/runs", data={"message": "go", "run_id": run_id, "stream": "false"})
        assert response.status_code == 200


@pytest.mark.parametrize("ticket_status, expected", [("queued", 409), ("running", 409), ("completed", 200)])
def test_a_run_cannot_be_started_under_the_id_of_a_queued_run(app: _App, ticket_status: str, expected: int):
    class _Store:
        async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
            return {"id": job_id, "status": ticket_status} if job_id == RUN_ID else None

    class _Worker:
        store = _Store()

    app.client.app.state.queue_worker = _Worker()  # type: ignore[attr-defined]
    data = {"message": "go", "run_id": RUN_ID, "stream": "false", "background": "false"}

    assert app.client.post("/agents/agent-2/runs", data=data).status_code == expected


@pytest.mark.parametrize("authorized", [True, False])
def test_a_second_run_under_the_same_id_cannot_steer_the_first(manager, authorized: bool):
    # Started in process, so nothing refuses the id. The first run stays the owner of the id.
    app = _App(authorized=authorized, steer_in="never")
    app.other.model = _SteersWhileItAnswers(app, "agents/agent-2")

    @tool
    def third() -> str:
        """A run of another agent starts under this run's id while it executes."""
        app.other.run("go", run_id=RUN_ID, session_id="another-session")
        return "third done"

    app.agent.tools = [third]
    app.model._plan = [[("third", {})]]

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [404]
    assert STEER not in [m.content for m in done.messages]
    assert _pending(manager) == []


def test_a_scoped_caller_cannot_steer_another_users_executing_run_through_a_row_of_their_own(manager, monkeypatch):
    # The intruder's run under the same id stored a row in a session of their own, which the store check passes.
    async def _passes(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(os_steering, "verify_run_in_session", _passes)
    monkeypatch.setattr(os_steering, "get_scoped_user_id", lambda request: "intruder")
    app = _App()
    app.steer_session_id = "the-intruders-session"

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID, user_id="owner")

    assert [r.status_code for r in app.responses] == [404]
    assert STEER not in [m.content for m in done.messages]
    assert _pending(manager) == []


def test_a_scoped_caller_cannot_steer_another_users_executing_run_through_a_factory_run_of_their_own(
    manager, monkeypatch
):
    # A factory's steer route checks the stored row without resolving a component. The intruder's
    # checkpointed factory run, started in process under the same id, stores one in a session of theirs.
    from agno.agent.factory import AgentFactory

    monkeypatch.setattr(os_steering, "get_scoped_user_id", lambda request: "intruder")
    app = _App(steer_in="never")
    db = app.agent.db
    intruders = Agent(id="fab", model=_ScriptedModel([]), tools=app.agent.tools[:1], db=db, checkpoint="tool-batch")
    factory = AgentFactory(id="fab", db=db, factory=lambda ctx: intruders)
    app.client = TestClient(AgentOS(agents=[app.agent, factory], telemetry=False).get_app())
    # It steers once its first batch is checkpointed, so the row the store check reads is there.
    intruders.model = _SteersWhileItAnswers(app, "agents/fab", session_id="the-intruders-session")
    intruders.model._plan = [[("first", {})]]

    @tool
    def third() -> str:
        """The intruder's run starts under this run's id while it executes."""
        intruders.run("go", run_id=RUN_ID, session_id="the-intruders-session", user_id="intruder")
        return "third done"

    app.agent.tools = [third]
    app.model._plan = [[("third", {})]]

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID, user_id="owner")

    assert [r.status_code for r in app.responses] == [404, 404]
    assert STEER not in [m.content for m in done.messages]
    assert _pending(manager) == []


@pytest.mark.parametrize("authorized", [True, False])
def test_a_factory_run_is_steered_through_its_factory(manager, authorized: bool):
    # The component a factory produces is given the factory's id, which is what its run says it belongs to.
    from agno.agent.factory import AgentFactory
    from agno.factory import RequestContext

    app = _App(authorized=authorized, steer_through="agents/agent-2")
    produced = Agent(id="named-otherwise", model=app.model, tools=app.agent.tools[:2], telemetry=False)
    factory = AgentFactory(id="agent-2", db=app.agent.db, factory=lambda ctx: produced)
    os_app = AgentOS(agents=[app.agent, factory], telemetry=False).get_app()
    if authorized:
        os_app.add_middleware(_Authorized)
    app.client = TestClient(os_app, raise_server_exceptions=False)

    done = factory.resolve(RequestContext(), Agent).run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert [r.status_code for r in app.responses] == [202]
    assert STEER in [m.content for m in done.messages]


@pytest.mark.parametrize("duplicate", ["of another agent", "of the same agent, session and user"])
def test_a_duplicate_run_that_ends_first_leaves_the_run_id_in_use(manager, duplicate: str):
    # A duplicate started in process is not refused. When it ends, the first run must still hold the
    # id: otherwise the next run under it becomes the owner, and its caller steers the first run.
    from agno.run.cancel import get_run_owner, is_run_executing

    app = _App(authorized=True, steer_in="never")
    if duplicate == "of another agent":
        short, session_id = Agent(id="agent-3", model=_ScriptedModel([]), db=app.agent.db, telemetry=False), "another"
    else:
        short, session_id = Agent(id="agent-1", model=_ScriptedModel([]), db=app.agent.db, telemetry=False), SESSION_ID
    app.other.model = _SteersWhileItAnswers(app, "agents/agent-2")
    app.other.checkpoint = "tool-batch"
    started: List[Any] = []
    held: List[Any] = []

    @tool
    def third() -> str:
        """A duplicate of this run ends, then another caller starts a run under the id over HTTP."""
        short.run("go", run_id=RUN_ID, session_id=session_id)
        held.append((is_run_executing(RUN_ID), getattr(get_run_owner(RUN_ID), "component_id", None)))
        started.append(
            app.client.post("/agents/agent-2/runs", data={"message": "go", "run_id": RUN_ID, "stream": "false"})
        )
        return "third done"

    app.agent.tools = [third]
    app.model._plan = [[("third", {})]]

    done = app.agent.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert held == [(True, "agent-1")]
    assert [r.status_code for r in started] == [409]
    assert [r.status_code for r in app.responses] == []
    assert STEER not in [m.content for m in done.messages]
    assert is_run_executing(RUN_ID) is False and get_run_owner(RUN_ID) is None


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

    # Taken in when the second attempt resumes, before the batch it repeats.
    run = await harness.stored_run()
    kept = [(m.role, m.content) for m in run.messages if m.role in ("user", "tool")]
    assert kept == [
        ("user", "go"),
        ("tool", "record A created"),
        ("user", STEER),
        ("tool", "slow step done"),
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
