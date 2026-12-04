"""What happens to a run when the MCP call that started it ends first.

A client ends a call early by cancelling it, by its own timeout, or by closing the connection.
A run that is stored goes on and is stored when it ends. A run that is not stored is cancelled
with the call. The plain-HTTP tool runner's time budget stops the run. In no case is a stored
run left as running after its work has ended.
"""

import asyncio
from typing import Any, AsyncIterator, Iterator, Optional

import pytest

pytest.importorskip("fastmcp")

from fastmcp import Client  # noqa: E402

import agno.os.mcp as mcp_mod  # noqa: E402
from agno.agent import Agent  # noqa: E402
from agno.db.in_memory import InMemoryDb  # noqa: E402
from agno.models.base import Model  # noqa: E402
from agno.models.message import MessageMetrics  # noqa: E402
from agno.models.response import ModelResponse  # noqa: E402
from agno.os import AgentOS  # noqa: E402
from agno.os.mcp import build_mcp_server  # noqa: E402
from agno.run.base import RunStatus  # noqa: E402


class _Component:
    """Stands for an agent, team or workflow: with or without a database, in a sandbox or not."""

    def __init__(self, db: Any = None, sandbox: Any = None):
        self.db = db
        self.sandbox = sandbox


class _Work:
    """A run that waits until it is released, and records how it ended."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.outcome: Optional[str] = None

    async def run(self) -> str:
        self.started.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.outcome = "cancelled"
            raise
        self.outcome = "finished"
        return "the answer"


async def _cancel_the_call(work: _Work, component: Any, run_id: Optional[str] = "run-1") -> None:
    """Start ``work`` as a run tool does, wait until it is running, and cancel the call."""
    call = asyncio.ensure_future(mcp_mod._outlive_the_call(work.run(), component, run_id))
    await work.started.wait()
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call


async def _runs_end() -> None:
    """Wait for every run that went on after its call."""
    while mcp_mod._runs_after_their_call:
        await asyncio.wait(list(mcp_mod._runs_after_their_call), timeout=5)


@pytest.fixture(autouse=True)
def _no_runs_left_behind():
    yield
    assert not mcp_mod._runs_after_their_call


# ==================== The rule ====================


async def test_a_run_that_finishes_returns_its_result():
    work = _Work()
    work.release.set()

    assert await mcp_mod._outlive_the_call(work.run(), _Component(db=object()), "run-1") == "the answer"


async def test_a_cancelled_call_leaves_a_stored_run_to_finish():
    work = _Work()

    await _cancel_the_call(work, _Component(db=object()))

    assert work.outcome is None, "the run must still be going after the call was cancelled"
    work.release.set()
    await _runs_end()
    assert work.outcome == "finished"


async def test_a_cancelled_call_stops_a_run_that_is_not_stored():
    """Nobody could read the answer of a run without a database, so it does not go on."""
    work = _Work()

    await _cancel_the_call(work, _Component(db=None))
    await _runs_end()

    assert work.outcome == "cancelled"


async def test_the_servers_own_budget_stops_a_stored_run(monkeypatch):
    work = _Work()

    async def cancel_component_run(target, run_id, auth_token=None):
        pass

    monkeypatch.setattr(mcp_mod.run_service, "cancel_component_run", cancel_component_run)
    stopping = mcp_mod._stop_run_with_the_call.set(True)
    try:
        await _cancel_the_call(work, _Component(db=object()))
    finally:
        mcp_mod._stop_run_with_the_call.reset(stopping)
    await _runs_end()

    assert work.outcome == "cancelled"


async def test_the_servers_own_budget_cancels_a_sandbox_run_by_its_id(monkeypatch):
    """Cancelling the task of a turn in a sandbox would leave the turn working there and the run
    stored as running. It is cancelled by id, and its task is left to end as the cancel reaches it."""
    work = _Work()
    component = _Component(db=object(), sandbox=object())
    cancelled = []

    async def cancel_component_run(target, run_id, auth_token=None):
        cancelled.append((target, run_id))
        # The cancel retires the computer, and the turn's task then ends by itself.
        work.release.set()

    monkeypatch.setattr(mcp_mod.run_service, "cancel_component_run", cancel_component_run)
    stopping = mcp_mod._stop_run_with_the_call.set(True)
    try:
        await _cancel_the_call(work, component, run_id="run-in-a-sandbox")
    finally:
        mcp_mod._stop_run_with_the_call.reset(stopping)
    await _runs_end()

    assert cancelled == [(component, "run-in-a-sandbox")]
    assert work.outcome == "finished", "the task must not be cancelled: that only detaches it from the sandbox"


async def test_the_servers_own_budget_cancels_by_id_before_the_task(monkeypatch):
    """A team or workflow can run a sandbox turn among its members or steps. That turn stops only when
    it sees the cancel intent, which the cancel by id records for every member, so the intent comes
    before the task is cancelled."""
    work = _Work()
    component = _Component(db=object())
    seen = []

    async def cancel_component_run(target, run_id, auth_token=None):
        seen.append((run_id, work.outcome))

    monkeypatch.setattr(mcp_mod.run_service, "cancel_component_run", cancel_component_run)
    stopping = mcp_mod._stop_run_with_the_call.set(True)
    try:
        await _cancel_the_call(work, component, run_id="team-run")
    finally:
        mcp_mod._stop_run_with_the_call.reset(stopping)
    await _runs_end()

    assert seen == [("team-run", None)], "the cancel by id must come while the run is still going"
    assert work.outcome == "cancelled"


async def test_a_run_reports_no_progress_once_its_call_has_ended():
    reported = []

    class _Context:
        async def report_progress(self, progress, total=None, message=None):
            reported.append(message)

    work = _Work()

    async def run() -> str:
        await mcp_mod._report_progress(_Context(), 0.0, "before the call ended")  # type: ignore[arg-type]
        answer = await work.run()
        await mcp_mod._report_progress(_Context(), 1.0, "after the call ended")  # type: ignore[arg-type]
        return answer

    call = asyncio.ensure_future(mcp_mod._outlive_the_call(run(), _Component(db=object()), "run-1"))
    await work.started.wait()
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call
    work.release.set()
    await _runs_end()

    assert reported == ["before the call ended"]


# ==================== A real agent, a real MCP client, a stored run ====================


class _SlowModel(Model):
    """An offline model that answers only when released."""

    def __init__(self) -> None:
        super().__init__(id="slow", name="slow", provider="test")
        self.asked = asyncio.Event()
        self.release = asyncio.Event()

    def _answer(self) -> ModelResponse:
        return ModelResponse(content="the answer", role="assistant", response_usage=MessageMetrics())

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._answer()

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self.asked.set()
        await self.release.wait()
        return self._answer()

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._answer()

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        self.asked.set()
        await self.release.wait()
        yield self._answer()

    def parse_args(self, *args: Any, **kwargs: Any) -> dict:
        return {}

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return self._answer()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return self._answer()


@pytest.fixture
def slow_agent(monkeypatch):
    """A stored agent on a slow model, resolved as the same instance so the test can release it."""
    model = _SlowModel()
    agent = Agent(id="demo-agent", name="Demo Agent", model=model, db=InMemoryDb(), telemetry=False)

    async def resolve(os, kind, component_id, **kwargs):
        return agent

    monkeypatch.setattr(mcp_mod, "_resolve_run_component", resolve)
    return agent, model


def _stored_run(agent: Agent, session_id: str):
    session = agent.get_session(session_id=session_id)
    assert session is not None and session.runs, "the run must be stored"
    assert len(session.runs) == 1
    return session.runs[0]


async def test_a_run_whose_client_cancelled_the_call_is_stored_as_completed(slow_agent):
    agent, model = slow_agent
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)

    async with Client(build_mcp_server(os)) as client:
        call = asyncio.ensure_future(
            client.call_tool("run_agent", {"agent_id": "demo-agent", "message": "hi", "session_id": "sess-1"})
        )
        await asyncio.wait_for(model.asked.wait(), timeout=5)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        # The server has ended the call and the run goes on without it.
        for _ in range(200):
            if mcp_mod._runs_after_their_call:
                break
            await asyncio.sleep(0.01)
        assert mcp_mod._runs_after_their_call, "the client's cancel must reach the server and leave the run going"

        model.release.set()
        await _runs_end()

    run = _stored_run(agent, "sess-1")
    assert run.status == RunStatus.completed
    assert run.content == "the answer"


async def test_a_run_stopped_by_the_servers_own_budget_is_stored_as_cancelled(slow_agent):
    agent, model = slow_agent
    os = AgentOS(agents=[agent], mcp_server=True, telemetry=False)
    mcp = build_mcp_server(os)

    stopping = mcp_mod._stop_run_with_the_call.set(True)
    try:
        with pytest.raises(asyncio.TimeoutError):
            await mcp_mod._call_within_the_budget(
                mcp.call_tool("run_agent", {"agent_id": "demo-agent", "message": "hi", "session_id": "sess-2"}),
                timeout_seconds=0.2,
            )
    finally:
        mcp_mod._stop_run_with_the_call.reset(stopping)
    await _runs_end()

    assert model.asked.is_set(), "the budget must run out while the model is working"
    assert _stored_run(agent, "sess-2").status == RunStatus.cancelled


async def test_run_tool_descriptions_say_what_happens_to_a_call_cut_short():
    stored = AgentOS(agents=[Agent(id="demo-agent", name="Demo Agent")], db=InMemoryDb(), mcp_server=True)
    async with Client(build_mcp_server(stored)) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
    for name in ("run_agent", "run_team", "run_workflow"):
        assert tools[name].description.endswith(
            "If a timeout or a stop cuts the call short, the run goes on and its result is stored. "
            "Read it with get_session_runs; get_sessions lists the newest session first. "
            "To stop a run, call cancel_run."
        )
    assert "cuts the call short" not in tools["continue_run"].description

    # Without a database no run is stored, so nothing is promised.
    unstored = AgentOS(agents=[Agent(id="demo-agent", name="Demo Agent")], mcp_server=True)
    async with Client(build_mcp_server(unstored)) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
    assert "cuts the call short" not in tools["run_agent"].description


# ==================== Finding the run ====================


async def test_workflow_progress_names_the_run_and_session(monkeypatch):
    """A workflow's first progress message carries the ids to find it with if the call ends early."""
    from agno.run.workflow import WorkflowCompletedEvent, WorkflowRunOutput
    from agno.workflow.step import Step
    from agno.workflow.workflow import Workflow

    workflow = Workflow(
        id="demo-wf", name="Demo WF", steps=[Step(agent=Agent(id="step-agent", telemetry=False))], db=InMemoryDb()
    )
    given = {}

    async def fake_arun(message, **kwargs):
        given.update(kwargs)
        output = WorkflowRunOutput(
            run_id=kwargs["run_id"], session_id=kwargs["session_id"], content="done", status=RunStatus.completed
        )
        yield WorkflowCompletedEvent(
            run_id=output.run_id, session_id=output.session_id, content="done", run_output=output
        )

    workflow.arun = fake_arun  # type: ignore[method-assign]

    async def resolve(os, kind, component_id, **kwargs):
        return workflow

    monkeypatch.setattr(mcp_mod, "_resolve_run_component", resolve)
    os = AgentOS(workflows=[workflow], mcp_server=True, telemetry=False)
    messages = []

    async def on_progress(progress, total, message):
        messages.append(message)

    async with Client(build_mcp_server(os)) as client:
        await client.call_tool(
            "run_workflow", {"workflow_id": "demo-wf", "message": "go"}, progress_handler=on_progress
        )

    assert given["run_id"], "the run tool must choose the workflow's run id"
    assert messages[0] == f"Workflow started: run_id {given['run_id']}, session_id {given['session_id']}"


async def _run_agent_description(os: AgentOS) -> str:
    async with Client(build_mcp_server(os)) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
    return tools["run_agent"].description or ""


async def test_run_tool_description_names_recovery_when_each_component_stores_its_runs():
    """Without an AgentOS database, a component with its own still stores its runs, so they go on."""
    own_db = Agent(id="own-db", name="Own DB", db=InMemoryDb(), telemetry=False)

    description = await _run_agent_description(AgentOS(agents=[own_db], mcp_server=True, telemetry=False))

    assert "the run goes on and its result is stored" in description


async def test_run_tool_description_promises_nothing_when_a_component_stores_no_runs():
    own_db = Agent(id="own-db", name="Own DB", db=InMemoryDb(), telemetry=False)
    no_db = Agent(id="no-db", name="No DB", telemetry=False)

    description = await _run_agent_description(AgentOS(agents=[own_db, no_db], mcp_server=True, telemetry=False))

    assert "the run goes on" not in description


def _remote_agent():
    from agno.agent.remote import RemoteAgent

    return RemoteAgent(base_url="http://downstream.invalid", agent_id="remote-agent")


async def test_run_tool_description_qualifies_the_promise_when_a_component_is_remote():
    """A remote agent's run ends as its own AgentOS decides, so the promise speaks only for local runs."""
    own_db = Agent(id="own-db", name="Own DB", db=InMemoryDb(), telemetry=False)

    for os in (
        AgentOS(agents=[own_db, _remote_agent()], mcp_server=True, telemetry=False),
        AgentOS(agents=[own_db, _remote_agent()], db=InMemoryDb(), mcp_server=True, telemetry=False),
    ):
        description = await _run_agent_description(os)

        assert "a run of a local agent, team or workflow goes on and its result is stored" in description
        assert "a remote one ends as the AgentOS it runs on decides" in description
        assert "the run goes on and its result is stored" not in description


async def test_run_tool_description_promises_nothing_when_every_component_is_remote():
    description = await _run_agent_description(
        AgentOS(agents=[_remote_agent()], db=InMemoryDb(), mcp_server=True, telemetry=False)
    )

    assert "goes on" not in description
