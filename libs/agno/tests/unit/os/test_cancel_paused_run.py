"""Cancelling a paused run saves it as cancelled: it is not running anywhere, so nothing else would."""

import json
from typing import Any, AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.db.json import JsonDb
from agno.db.sqlite import SqliteDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.os import AgentOS
from agno.run.base import CancellationStage, RunStatus
from agno.run.cancel import acancel_paused_run
from agno.team import Team
from agno.tools import tool
from agno.workflow import Step, Workflow
from agno.workflow.types import HumanReview, StepInput, StepOutput


class CallsDeleteFile(Model):
    """Calls delete_file once, then answers."""

    def __init__(self) -> None:
        super().__init__(id="scripted", name="scripted", provider="test")

    def _next(self, messages: Any = None) -> ModelResponse:
        response = ModelResponse(role="assistant", response_usage=MessageMetrics())
        if any(getattr(m, "role", None) == "tool" for m in messages or []):
            response.content = "done"
        else:
            arguments = json.dumps({"path": "a.txt"})
            response.tool_calls = [
                {"id": "call-1", "type": "function", "function": {"name": "delete_file", "arguments": arguments}}
            ]
        return response

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(kwargs.get("messages"))

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(kwargs.get("messages"))

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._next(kwargs.get("messages"))

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self._next(kwargs.get("messages"))

    def parse_args(self, *args: Any, **kwargs: Any) -> dict:
        return {}

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return self._next()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._next()


@tool(requires_confirmation=True)
def delete_file(path: str) -> str:
    """Delete a file."""
    return f"deleted {path}"


def _deploy(step_input: StepInput) -> StepOutput:
    return StepOutput(content="deployed")


def _component(kind: str, db: Any) -> Any:
    """A component that pauses for a confirmation."""
    if kind == "agents":
        return Agent(id="ops", model=CallsDeleteFile(), tools=[delete_file], db=db, telemetry=False)
    if kind == "teams":
        helper = Agent(id="helper", model=CallsDeleteFile(), telemetry=False)
        return Team(id="ops", model=CallsDeleteFile(), members=[helper], tools=[delete_file], db=db, telemetry=False)
    step = Step(name="deploy", executor=_deploy, human_review=HumanReview(requires_confirmation=True))
    return Workflow(id="ops", steps=[step], db=db, telemetry=False)


def _os(kind: str, db: Any) -> AgentOS:
    """An AgentOS serving one component that pauses for a confirmation."""
    return AgentOS(**{kind: [_component(kind, db)]}, telemetry=False)


@pytest.fixture(params=["sqlite", "in_memory", "json"])
def db(request, tmp_path) -> Any:
    """SQLite has the atomic conditional update a paused run's cancel needs; the in-memory and JSON adapters do not."""
    if request.param == "sqlite":
        return SqliteDb(db_file=str(tmp_path / "runs.db"))
    if request.param == "in_memory":
        return InMemoryDb()
    return JsonDb(db_path=str(tmp_path / "json"))


def _cancels_atomically(db: Any) -> bool:
    return callable(getattr(db, "update_run_if_matches", None))


@pytest.mark.parametrize("kind", ["agents", "teams", "workflows"])
def test_cancelling_a_paused_run_over_rest_saves_it_as_cancelled(kind, db):
    with TestClient(_os(kind, db).get_app()) as client:
        created = client.post(f"/{kind}/ops/runs", data={"message": "go", "session_id": "s1", "stream": "false"})
        assert created.status_code == 200, created.text
        run_id = created.json()["run_id"]
        assert db.get_run(run_id).status == RunStatus.paused

        cancelled = client.post(f"/{kind}/ops/runs/{run_id}/cancel", params={"session_id": "s1"})
        assert cancelled.status_code == 200, cancelled.text

        stored = db.get_run(run_id)
        if not _cancels_atomically(db):
            # Without an atomic check the run stays paused, as before: a read then a write could overwrite a continue
            assert stored.status == RunStatus.paused
            return
        assert stored.status == RunStatus.cancelled
        assert stored.cancellation_stage == CancellationStage.paused

        # A cancelled run is not continued
        refused = client.post(f"/{kind}/ops/runs/{run_id}/continue", data={"session_id": "s1", "stream": "false"})
        assert refused.status_code >= 400
        assert db.get_run(run_id).status == RunStatus.cancelled


@pytest.mark.parametrize("kind", ["agents", "teams", "workflows"])
def test_a_rest_cancel_naming_another_session_leaves_the_paused_run(kind, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    with TestClient(_os(kind, db).get_app()) as client:
        created = client.post(f"/{kind}/ops/runs", data={"message": "go", "session_id": "s1", "stream": "false"})
        run_id = created.json()["run_id"]

        client.post(f"/{kind}/ops/runs/{run_id}/cancel", params={"session_id": "another-session"})
        assert db.get_run(run_id).status == RunStatus.paused


async def _paused_agent_run(db: Any) -> Any:
    agent = Agent(id="ops", model=CallsDeleteFile(), tools=[delete_file], db=db, telemetry=False)
    run = await agent.arun("go", session_id="s1")
    assert run.status == RunStatus.paused
    return run


@pytest.mark.asyncio
async def test_a_continue_that_saved_the_run_first_wins(db, monkeypatch):
    run = await _paused_agent_run(db)
    paused = db.get_run(run.run_id)

    # A continue saved the run, with its progress, after the cancel read it as paused and before it wrote
    continued = db.get_run(run.run_id)
    continued.status = RunStatus.running
    continued.content = "progress the continue saved"
    db.upsert_run(continued, session_id="s1", user_id=continued.user_id)
    monkeypatch.setattr(db, "get_run", lambda run_id, **kwargs: paused)

    assert not await acancel_paused_run(db, run.run_id, component_type="agent", component_id="ops")
    monkeypatch.undo()
    stored = db.get_run(run.run_id)
    assert stored.status == RunStatus.running
    assert stored.content == "progress the continue saved"


@pytest.mark.asyncio
async def test_only_the_components_own_paused_run_in_the_named_session_is_cancelled(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    run = await _paused_agent_run(db)

    assert not await acancel_paused_run(db, run.run_id, component_type="agent", component_id="other")
    assert not await acancel_paused_run(db, run.run_id, component_type="team", component_id="ops")
    assert not await acancel_paused_run(
        db, run.run_id, component_type="agent", component_id="ops", session_id="another-session"
    )
    assert not await acancel_paused_run(db, "missing-run", component_type="agent", component_id="ops")
    assert db.get_run(run.run_id).status == RunStatus.paused

    assert await acancel_paused_run(db, run.run_id, component_type="agent", component_id="ops", session_id="s1")
    # Already cancelled: nothing more to do
    assert not await acancel_paused_run(db, run.run_id, component_type="agent", component_id="ops")
    assert db.get_run(run.run_id).status == RunStatus.cancelled


@pytest.mark.parametrize("kind", ["agents", "teams", "workflows"])
def test_cancelling_a_paused_run_from_the_sdk_saves_it_as_cancelled(kind, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    component = _component(kind, db)
    run = component.run("go", session_id="s1")
    assert db.get_run(run.run_id).status == RunStatus.paused

    assert component.cancel_run(run.run_id)
    stored = db.get_run(run.run_id)
    assert stored.status == RunStatus.cancelled
    assert stored.cancellation_stage == CancellationStage.paused


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "teams", "workflows"])
async def test_acancel_run_from_the_sdk_saves_a_paused_run_as_cancelled(kind, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    component = _component(kind, db)
    run = await component.arun("go", session_id="s1")
    assert db.get_run(run.run_id).status == RunStatus.paused

    assert await component.acancel_run(run.run_id)
    assert db.get_run(run.run_id).status == RunStatus.cancelled


@pytest.mark.parametrize("component_class", [Agent, Team])
def test_cancel_run_on_the_class_only_stores_the_cancel(component_class, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    kind = "agents" if component_class is Agent else "teams"
    run = _component(kind, db).run("go", session_id="s1")

    # No instance means no db: the cancel is stored for a running run, and the saved run is left as it is
    component_class.cancel_run(run.run_id)
    assert db.get_run(run.run_id).status == RunStatus.paused


class AgentWithOwnCancel(Agent):
    """Overrides acancel_run with the older run_id-only signature."""

    cancelled: list = []

    async def acancel_run(self, run_id: str) -> bool:  # type: ignore[override]
        AgentWithOwnCancel.cancelled.append(run_id)
        return True


@pytest.mark.parametrize("params", [{}, {"session_id": "s1"}])
def test_a_rest_cancel_still_calls_a_subclass_override_with_run_id_only(params, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent = AgentWithOwnCancel(id="ops", model=CallsDeleteFile(), tools=[delete_file], db=db, telemetry=False)
    AgentWithOwnCancel.cancelled = []
    with TestClient(AgentOS(agents=[agent], telemetry=False).get_app()) as client:
        cancelled = client.post("/agents/ops/runs/run-1/cancel", params=params)
        assert cancelled.status_code == 200, cancelled.text
    assert AgentWithOwnCancel.cancelled == ["run-1"]


class AgentCancelThatCallsSuper(Agent):
    """Overrides acancel_run with the older run_id-only signature and delegates to super()."""

    async def acancel_run(self, run_id: str) -> bool:  # type: ignore[override]
        return await super().acancel_run(run_id)


def test_a_rest_cancel_keeps_the_session_check_through_an_override_that_calls_super(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "runs.db"))
    agent = AgentCancelThatCallsSuper(id="ops", model=CallsDeleteFile(), tools=[delete_file], db=db, telemetry=False)
    with TestClient(AgentOS(agents=[agent], telemetry=False).get_app()) as client:
        created = client.post("/agents/ops/runs", data={"message": "go", "session_id": "s1", "stream": "false"})
        run_id = created.json()["run_id"]

        assert client.post(f"/agents/ops/runs/{run_id}/cancel", params={"session_id": "other"}).status_code == 200
        assert db.get_run(run_id).status == RunStatus.paused

        assert client.post(f"/agents/ops/runs/{run_id}/cancel", params={"session_id": "s1"}).status_code == 200
        assert db.get_run(run_id).status == RunStatus.cancelled
