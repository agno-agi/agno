"""Cancelling a run paused for human input ends it.

The cancel endpoint used to store only cancellation intent, which a paused run never
reads, so the run stayed PAUSED and the chat showed its input form again on reload.
"""

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.response import ToolExecution
from agno.os import AgentOS
from agno.run.agent import RunOutput
from agno.run.base import CancellationStage, RunStatus
from agno.run.status_persist import apersist_run_transition
from agno.session import AgentSession

SESSION_ID = "session-1"


@pytest.fixture
def agent(tmp_path):
    return Agent(id="trip-agent", db=SqliteDb(db_file=str(tmp_path / "agno.db")), store_events=True)


async def _seed_run(agent: Agent, run_id: str, status: RunStatus) -> None:
    tool = ToolExecution(
        tool_call_id="call-1",
        tool_name="plan_trip",
        tool_args={"destination": "Lisbon"},
        requires_user_input=True,
    )
    agent.db.upsert_session(AgentSession(session_id=SESSION_ID, agent_id=agent.id))
    run = RunOutput(run_id=run_id, agent_id=agent.id, session_id=SESSION_ID, status=status, tools=[tool])
    await apersist_run_transition(agent, "agent", SESSION_ID, run, full_run=True)


def _cancel(agent: Agent, run_id: str) -> int:
    client = TestClient(AgentOS(agents=[agent]).get_app())
    return client.post(f"/agents/{agent.id}/runs/{run_id}/cancel").status_code


@pytest.mark.asyncio
async def test_cancel_ends_a_paused_run(agent):
    await _seed_run(agent, "run-paused", RunStatus.paused)

    assert _cancel(agent, "run-paused") == 200

    run = agent.db.get_run("run-paused")
    assert run.status == RunStatus.cancelled
    assert run.cancellation_stage == CancellationStage.paused
    assert run.events[-1].event == "RunCancelled"
    # The chat shows an input form for any tool still flagged as waiting
    assert run.tools[0].requires_user_input is False


@pytest.mark.asyncio
async def test_cancel_leaves_a_finished_run_alone(agent):
    await _seed_run(agent, "run-done", RunStatus.completed)

    assert _cancel(agent, "run-done") == 200

    assert agent.db.get_run("run-done").status == RunStatus.completed
