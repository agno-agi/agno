"""A steer sent with interrupt=True stops the model call or the tool batch a run is in.

Each test runs a real Agent or Team on a scripted model. Nothing sleeps: a tool or a model
call signals that it is waiting, the test steers, and the wait is what the steer has to stop.
"""

import asyncio
import json
import threading
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional

import pytest

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.exceptions import ModelProviderError
from agno.media import Audio, Image
from agno.models.base import Model
from agno.models.message import Citations, UrlCitation
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.run import RunStatus
from agno.run import steer as steer_module
from agno.run.steering_management import InMemoryRunSteeringManager, RunSteer
from agno.team.team import Team
from agno.tools import tool

RUN_ID = "r1"
SESSION_ID = "s1"
STEER = "stop, just send the summary"
INTERRUPTED = "was interrupted by a new message from the user"


@pytest.fixture(autouse=True)
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    return fresh


class _Signals:
    """What the tools and the model tell the test, and what the test tells them."""

    def __init__(self) -> None:
        self.waiting = asyncio.Event()  # a tool or a model call started to wait
        self.release = asyncio.Event()  # lets a waiting tool return
        self.cancelled: List[str] = []  # what received a cancellation
        self.started: List[str] = []  # the approved tools that began to run


class _Model(Model):
    """Calls ``tools`` once, then answers. Answers the steer as soon as it reads it.

    With ``hang`` the first call waits until it is cancelled, after streaming ``partial``.
    Records the messages each call was given.
    """

    def __init__(
        self,
        signals: _Signals,
        tools: Optional[List[tuple]] = None,
        hang: bool = False,
        partial: Optional[List[str]] = None,
    ):
        super().__init__(id="scripted", name="scripted", provider="test")
        self.signals = signals
        self.tools = tools or []
        self.hang = hang
        self.partial = partial or []
        self.calls: List[List[tuple]] = []

    def _answer(self, messages: List[Any]) -> ModelResponse:
        from agno.metrics import MessageMetrics

        response = ModelResponse(role="assistant")
        steered = any(m.role == "user" and m.content == STEER for m in messages)
        ran = any(m.role == "tool" for m in messages)
        if self.tools and not ran and not steered:
            response.tool_calls = [
                {
                    "id": f"call_{uuid.uuid4().hex[:8]}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)},
                }
                for name, args in self.tools
            ]
        else:
            response.content = "answer to the steer" if steered else "answer"
            response.event = ModelResponseEvent.assistant_response.value
        response.response_usage = MessageMetrics(input_tokens=1, output_tokens=1, total_tokens=2)
        return response

    async def _wait_until_cancelled(self) -> None:
        self.signals.waiting.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.signals.cancelled.append("model")
            raise

    def _record(self, args: tuple, kwargs: Dict[str, Any]) -> List[Any]:
        messages = kwargs.get("messages") or (args[0] if args else [])
        self.calls.append([(m.role, m.content) for m in messages if m.role != "system"])
        return messages

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        messages = self._record(args, kwargs)
        if self.hang and len(self.calls) == 1:
            await self._wait_until_cancelled()
        return self._answer(messages)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        messages = self._record(args, kwargs)
        if self.hang and len(self.calls) == 1:
            for text in self.partial:
                yield ModelResponse(role="assistant", content=text, event=ModelResponseEvent.assistant_response.value)
            await self._wait_until_cancelled()
        yield self._answer(messages)

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._answer(self._record(args, kwargs))

    def invoke_stream(self, *args, **kwargs):
        yield self._answer(self._record(args, kwargs))

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()


def _tools(signals: _Signals) -> List[Any]:
    @tool
    async def fast() -> str:
        """Returns at once."""
        return "fast done"

    @tool
    async def slow() -> str:
        """Waits until the test lets it return."""
        signals.waiting.set()
        try:
            await signals.release.wait()
        except asyncio.CancelledError:
            signals.cancelled.append("slow")
            raise
        return "slow done"

    @tool(stop_after_tool_call=True)
    async def finish() -> str:
        """Ends the run once it returned."""
        return "finished"

    @tool(interruptible=False)
    async def payment() -> str:
        """Must not be stopped halfway."""
        signals.waiting.set()
        await signals.release.wait()
        return "payment done"

    @tool(requires_confirmation=True)
    async def approved() -> str:
        """Needs a person's approval. Once it has it, waits until the test lets it return."""
        signals.started.append("approved")
        signals.waiting.set()
        try:
            await signals.release.wait()
        except asyncio.CancelledError:
            signals.cancelled.append("approved")
            raise
        return "approved done"

    @tool(requires_confirmation=True)
    async def approved_next() -> str:
        """Needs a person's approval, and is resumed after ``approved``."""
        signals.started.append("approved_next")
        return "approved next done"

    @tool(requires_confirmation=True, interruptible=False)
    async def approved_payment() -> str:
        """Needs a person's approval, and must not be stopped halfway."""
        signals.started.append("approved_payment")
        signals.waiting.set()
        await signals.release.wait()
        return "payment done"

    return [fast, slow, finish, payment, approved, approved_next, approved_payment]


def _component(
    signals: _Signals, model: _Model, component_type: str = "agent", checkpoint: Optional[str] = None, **kwargs: Any
) -> Any:
    common: Dict[str, Any] = dict(
        id="component-1", model=model, tools=_tools(signals), db=InMemoryDb(), checkpoint=checkpoint, telemetry=False
    )
    common.update(kwargs)
    if component_type == "team":
        member = Agent(id="member", name="Member", model=_Model(signals), telemetry=False)
        return Team(members=[member], **common)
    return Agent(**common)


async def _steer_while_waiting(
    component: Any, signals: _Signals, stream: bool = False, interrupt: bool = True
) -> tuple:
    """Start the run, steer it once something in it waits, and return (run, steer, events)."""
    events: List[Any] = []

    async def _go() -> Any:
        if not stream:
            return await component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
        async for event in component.arun("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True):
            events.append(event)
        return component.get_run_output(RUN_ID, SESSION_ID)

    task = asyncio.create_task(_go())
    await asyncio.wait_for(signals.waiting.wait(), 5)
    steer = await Agent.asteer_run(RUN_ID, STEER, interrupt=interrupt)
    if not interrupt:
        # Nothing stops the run: it is still waiting until the test lets the tool return.
        await asyncio.sleep(0.05)
        assert not task.done()
        signals.release.set()
    run = await asyncio.wait_for(task, 5)
    return run, steer, events


async def _approve_and_continue(component: Any, stream: bool, paused: Any = None) -> "asyncio.Task[Any]":
    """Run until the tools wait for approval, approve them all, and start the continue. Returns its task."""
    if paused is None:
        paused = await component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert paused.status == RunStatus.paused
    requirements = paused.active_requirements
    for requirement in requirements:
        requirement.confirm()
    kwargs: Dict[str, Any] = dict(run_id=RUN_ID, session_id=SESSION_ID, requirements=requirements)

    async def _continue() -> Any:
        if not stream:
            return await component.acontinue_run(**kwargs)
        async for _ in component.acontinue_run(stream=True, stream_events=True, **kwargs):
            pass
        return component.get_run_output(RUN_ID, SESSION_ID)

    return asyncio.create_task(_continue())


def _roles(run: Any) -> List[str]:
    return [m.role for m in run.messages if m.role != "system"]


def _tool_results(run: Any) -> Dict[str, Any]:
    return {m.tool_name: m for m in run.messages if m.role == "tool"}


# -- A tool batch -------------------------------------------------------------


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.asyncio
async def test_interrupt_stops_the_running_tool_and_keeps_the_finished_one(
    component_type: str, stream: bool, checkpoint: Optional[str], manager: InMemoryRunSteeringManager
):
    signals = _Signals()
    model = _Model(signals, tools=[("fast", {}), ("slow", {})])
    component = _component(signals, model, component_type, checkpoint)

    run, steer, _ = await _steer_while_waiting(component, signals, stream=stream)

    assert signals.cancelled == ["slow"]
    assert run.status == RunStatus.completed
    assert run.content == "answer to the steer"
    results = _tool_results(run)
    assert results["fast"].content == "fast done"
    assert INTERRUPTED in results["slow"].content and results["slow"].tool_call_error is True
    # The run keeps which call was stopped, also once it is read back from the database.
    assert {t.tool_name: t.interrupted for t in run.tools} == {"fast": None, "slow": True}
    # Every call has its result, and the steer follows them: the model read both.
    assert _roles(run) == ["user", "assistant", "tool", "tool", "user", "assistant"]
    assert [m.id for m in run.messages].count(steer.id) == 1
    assert model.calls[1][-1] == ("user", STEER)
    assert len(model.calls) == 2
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.asyncio
async def test_interrupt_stops_a_tool_a_continued_run_resumed(
    component_type: str, stream: bool, checkpoint: Optional[str], manager: InMemoryRunSteeringManager
):
    # A continued run executes the tool a person approved before it asks the model again.
    # That tool is stopped by a steer as a tool of any other batch is.
    signals = _Signals()
    model = _Model(signals, tools=[("approved", {}), ("approved_next", {})])
    component = _component(signals, model, component_type, checkpoint)
    task = await _approve_and_continue(component, stream)

    await asyncio.wait_for(signals.waiting.wait(), 5)
    steer = await Agent.asteer_run(RUN_ID, STEER, interrupt=True)
    run = await asyncio.wait_for(task, 5)

    # The tool that ran is stopped, and the approved tool after it is not begun for a request the person replaced.
    assert signals.cancelled == ["approved"] and signals.started == ["approved"]
    assert run.status == RunStatus.completed
    assert run.content == "answer to the steer"
    results = _tool_results(run)
    for name in ("approved", "approved_next"):
        assert INTERRUPTED in results[name].content and results[name].tool_call_error is True
    assert {t.tool_name: t.interrupted for t in run.tools} == {"approved": True, "approved_next": True}
    # Every call has its result and the steer follows them: the model read both.
    assert _roles(run) == ["user", "assistant", "tool", "tool", "user", "assistant"]
    assert [m.id for m in run.messages].count(steer.id) == 1
    assert model.calls[-1][-1] == ("user", STEER)
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_steer_sent_before_the_approval_does_not_stop_the_approved_tool(
    component_type: str, stream: bool, manager: InMemoryRunSteeringManager
):
    # The person approved the tool after they sent the steer: the tool runs, and the run takes the steer in after it.
    signals = _Signals()
    model = _Model(signals, tools=[("approved", {}), ("approved_next", {})])
    component = _component(signals, model, component_type)
    paused = await component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert paused.status == RunStatus.paused
    steer = await Agent.asteer_run(RUN_ID, STEER, interrupt=True)

    task = await _approve_and_continue(component, stream, paused)
    await asyncio.wait_for(signals.waiting.wait(), 5)
    await asyncio.sleep(0.05)
    assert not task.done() and signals.cancelled == []
    signals.release.set()
    run = await asyncio.wait_for(task, 5)

    assert signals.cancelled == [] and signals.started == ["approved", "approved_next"]
    results = _tool_results(run)
    assert (results["approved"].content, results["approved_next"].content) == ("approved done", "approved next done")
    assert {t.tool_name: t.interrupted for t in run.tools} == {"approved": None, "approved_next": None}
    assert run.status == RunStatus.completed and run.content == "answer to the steer"
    assert [m.id for m in run.messages].count(steer.id) == 1
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_steer_sent_during_a_protected_approved_tool_keeps_the_next_from_starting(
    component_type: str, stream: bool
):
    # The protected tool is let finish. The approved tool after it returns without ever waiting, so it
    # has to be stopped before it begins: once it runs, what it does is done.
    signals = _Signals()
    model = _Model(signals, tools=[("approved_payment", {}), ("approved_next", {})])
    component = _component(signals, model, component_type)
    task = await _approve_and_continue(component, stream)

    await asyncio.wait_for(signals.waiting.wait(), 5)
    steer = await Agent.asteer_run(RUN_ID, STEER, interrupt=True)
    await asyncio.sleep(0.05)
    assert not task.done()
    signals.release.set()
    run = await asyncio.wait_for(task, 5)

    assert signals.started == ["approved_payment"]
    results = _tool_results(run)
    assert results["approved_payment"].content == "payment done"
    assert INTERRUPTED in results["approved_next"].content
    assert {t.tool_name: t.interrupted for t in run.tools} == {"approved_payment": None, "approved_next": True}
    assert run.status == RunStatus.completed and run.content == "answer to the steer"
    assert [m.id for m in run.messages].count(steer.id) == 1


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_an_approved_tool_that_is_not_interruptible_runs_to_its_end(stream: bool):
    signals = _Signals()
    model = _Model(signals, tools=[("approved_payment", {})])
    component = _component(signals, model)
    task = await _approve_and_continue(component, stream)

    await asyncio.wait_for(signals.waiting.wait(), 5)
    steer = await Agent.asteer_run(RUN_ID, STEER, interrupt=True)
    await asyncio.sleep(0.05)
    assert not task.done()
    signals.release.set()
    run = await asyncio.wait_for(task, 5)

    assert _tool_results(run)["approved_payment"].content == "payment done"
    assert run.status == RunStatus.completed and run.content == "answer to the steer"
    assert [m.id for m in run.messages].count(steer.id) == 1


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_stream_reports_the_interrupted_call_and_the_steer(component_type: str):
    signals = _Signals()
    component = _component(signals, _Model(signals, tools=[("fast", {}), ("slow", {})]), component_type)

    _, steer, events = await _steer_while_waiting(component, signals, stream=True)

    prefix = "Team" if component_type == "team" else ""
    names = [e.event for e in events]
    steered = names.index(f"{prefix}RunSteered")
    event = events[steered]
    assert (event.steer_id, event.content, event.interrupt) == (steer.id, STEER, True)
    # Both calls are reported as ended before the steer, and the model is asked again after it.
    completed = [e for e in events[:steered] if e.event == f"{prefix}ToolCallCompleted"]
    assert sorted(e.tool.tool_name for e in completed) == ["fast", "slow"]
    # The stopped call has no result, and says that a steer stopped it: it did not fail.
    by_name = {e.tool.tool_name: e.tool for e in completed}
    assert (by_name["slow"].tool_call_error, by_name["slow"].interrupted) == (True, True)
    assert (by_name["fast"].tool_call_error, by_name["fast"].interrupted) == (False, None)
    assert names[steered + 1] == f"{prefix}ModelRequestStarted"


@pytest.mark.asyncio
async def test_a_steer_without_interrupt_waits_for_the_batch(manager: InMemoryRunSteeringManager):
    signals = _Signals()
    model = _Model(signals, tools=[("slow", {})])
    component = _component(signals, model)

    run, steer, _ = await _steer_while_waiting(component, signals, interrupt=False)

    assert signals.cancelled == []
    assert _tool_results(run)["slow"].content == "slow done"
    assert model.calls[1][-2:] == [("tool", "slow done"), ("user", STEER)]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_tool_that_is_not_interruptible_runs_to_its_end(stream: bool):
    signals = _Signals()
    model = _Model(signals, tools=[("fast", {}), ("payment", {})])
    component = _component(signals, model)

    async def _release_later() -> None:
        await signals.waiting.wait()
        await asyncio.sleep(0.1)
        signals.release.set()

    releaser = asyncio.create_task(_release_later())
    run, steer, events = await _steer_while_waiting(component, signals, stream=stream)
    await releaser

    # The steer did not stop the batch. It is taken in after it, as any steer is.
    assert _tool_results(run)["payment"].content == "payment done"
    assert model.calls[1][-1] == ("user", STEER)
    assert run.content == "answer to the steer"


class _SteeredAsItCalls(_Model):
    """The steer that asks the run to stop arrives as the model returns its tool calls."""

    async def _steer(self) -> None:
        if len(self.calls) == 1:
            await Agent.asteer_run(RUN_ID, STEER, interrupt=True)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        response = await super().ainvoke(*args, **kwargs)
        await self._steer()
        return response

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        async for response in super().ainvoke_stream(*args, **kwargs):
            await self._steer()
            yield response


@pytest.mark.parametrize("name", ["payment", "slow"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_batch_a_steer_replaced_before_it_began_is_not_started(name: str, stream: bool):
    # A tool that is not interruptible is let finish. It was also started for a request the person
    # had already replaced: the payment was made, and the steer answered after it.
    signals = _Signals()
    model = _SteeredAsItCalls(signals, tools=[(name, {})])
    component = _component(signals, model)

    async def _go() -> Any:
        if not stream:
            return await component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
        async for _ in component.arun("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True):
            pass
        return component.get_run_output(RUN_ID, SESSION_ID)

    task = asyncio.create_task(_go())
    done, _ = await asyncio.wait({task}, timeout=2)
    signals.release.set()
    run = await asyncio.wait_for(task, 5)

    assert done, "the run waited for a tool it should not have started"
    assert not signals.waiting.is_set()
    assert INTERRUPTED in _tool_results(run)[name].content
    assert run.content == "answer to the steer"
    assert len(model.calls) == 2


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_toolkit_tool_that_is_not_interruptible_runs_to_its_end(stream: bool):
    from agno.tools import Toolkit

    signals = _Signals()

    class _Payments(Toolkit):
        def __init__(self) -> None:
            super().__init__(name="payments", tools=[self.payment])

        @tool(interruptible=False)
        async def payment(self) -> str:
            """Must not be stopped halfway."""
            signals.waiting.set()
            try:
                await signals.release.wait()
            except asyncio.CancelledError:
                signals.cancelled.append("payment")
                raise
            return "payment done"

    model = _Model(signals, tools=[("payment", {})])
    component = _component(signals, model, tools=[_Payments()])

    async def _release_later() -> None:
        await signals.waiting.wait()
        await asyncio.sleep(0.1)
        signals.release.set()

    releaser = asyncio.create_task(_release_later())
    run, steer, events = await _steer_while_waiting(component, signals, stream=stream)
    await releaser

    assert signals.cancelled == []
    assert _tool_results(run)["payment"].content == "payment done"
    assert model.calls[1][-1] == ("user", STEER)
    assert run.content == "answer to the steer"


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_interrupt_is_answered_before_a_finished_tool_ends_the_run(
    component_type: str, stream: bool, manager: InMemoryRunSteeringManager
):
    # The batch holds a tool that ends the run once it returned. It returned, and the other call was stopped.
    signals = _Signals()
    model = _Model(signals, tools=[("finish", {}), ("slow", {})])
    component = _component(signals, model, component_type)

    run, steer, _ = await _steer_while_waiting(component, signals, stream=stream)

    assert signals.cancelled == ["slow"]
    assert _tool_results(run)["finish"].content == "finished"
    assert len(model.calls) == 2 and model.calls[1][-1] == ("user", STEER)
    assert [(m.role, m.content) for m in run.messages][-2:] == [("user", STEER), ("assistant", "answer to the steer")]
    # The tool's result was shown because the run was to end on it. It does not: the answer stands alone.
    assert run.content == "answer to the steer"
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_interrupt_is_answered_after_a_protected_batch_that_would_end_the_run(
    component_type: str, stream: bool, manager: InMemoryRunSteeringManager
):
    # The batch cannot be stopped, and one of its tools ends the run. The steer waits for the batch; it is not lost.
    signals = _Signals()
    model = _Model(signals, tools=[("finish", {}), ("payment", {})])
    component = _component(signals, model, component_type)

    async def _release_later() -> None:
        await signals.waiting.wait()
        await asyncio.sleep(0.1)
        signals.release.set()

    releaser = asyncio.create_task(_release_later())
    run, steer, _ = await _steer_while_waiting(component, signals, stream=stream)
    await releaser

    assert _tool_results(run)["payment"].content == "payment done"
    assert _tool_results(run)["finish"].content == "finished"
    assert len(model.calls) == 2 and model.calls[1][-1] == ("user", STEER)
    # The tool that would have ended the run showed its result as the run's answer. The run did not
    # end on it, so the result is the tool's and the content is the answer to the steer.
    assert run.content == "answer to the steer"
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_steer_that_does_not_interrupt_waits_for_the_batch_of_a_finishing_tool(stream: bool):
    signals = _Signals()
    model = _Model(signals, tools=[("finish", {}), ("slow", {})])
    component = _component(signals, model)

    run, _, _ = await _steer_while_waiting(component, signals, stream=stream, interrupt=False)

    # Nothing is stopped: the steer waits for the batch. It is then answered before the tool ends
    # the run, as a steer is that was accepted.
    assert _tool_results(run)["slow"].content == "slow done"
    assert not any(tool.interrupted for tool in run.tools or [])
    assert len(model.calls) == 2
    assert STEER in [m.content for m in run.messages]
    assert run.content == "answer to the steer"


@pytest.mark.asyncio
async def test_a_sync_tool_is_given_up_on_and_reported_as_interrupted():
    signals = _Signals()
    release, finished = threading.Event(), threading.Event()
    loop = asyncio.get_running_loop()

    @tool
    def blocking() -> str:
        """Runs in a thread, which cannot be stopped."""
        loop.call_soon_threadsafe(signals.waiting.set)
        release.wait(5)
        finished.set()
        return "blocking done"

    component = Agent(model=_Model(signals, tools=[("blocking", {})]), tools=[blocking], telemetry=False)
    try:
        run, _, _ = await _steer_while_waiting(component, signals)

        assert INTERRUPTED in _tool_results(run)["blocking"].content
        assert run.content == "answer to the steer"
        assert not finished.is_set()
    finally:
        release.set()


def _team_that_delegates(signals: _Signals, how: str, member: Optional[Agent] = None) -> tuple:
    """A team whose leader hands work to a member that waits, by each of the tools that can."""
    from agno.team.mode import TeamMode
    from agno.team.task import TASK_LIST_KEY, TaskList

    member = member or Agent(id="member", name="Member", model=_Model(signals, hang=True), telemetry=False)
    options: Dict[str, Any] = {}
    if how == "delegate_task_to_member":
        call = (how, {"member_id": "member", "task": "research"})
    elif how == "delegate_task_to_members":
        call = (how, {"task": "research"})
        options["delegate_to_all_members"] = True
    else:
        tasks = TaskList()
        task = tasks.create_task(title="research", description="research", assignee="member")
        options.update(mode=TeamMode.tasks, session_state={TASK_LIST_KEY: tasks.to_dict()})
        call = (how, {"task_id": task.id, "member_id": "member"} if how == "execute_task" else {"task_ids": [task.id]})
    leader = _Model(signals, tools=[call])
    return Team(id="team-1", members=[member], model=leader, db=InMemoryDb(), telemetry=False, **options), leader


DELEGATIONS = ["delegate_task_to_member", "delegate_task_to_members", "execute_task", "execute_tasks_parallel"]


@pytest.mark.parametrize("how", DELEGATIONS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_interrupt_stops_a_member_the_leader_delegated_to(how: str, stream: bool):
    signals = _Signals()
    team, leader = _team_that_delegates(signals, how)

    run, steer, _ = await _steer_while_waiting(team, signals, stream=stream)

    assert signals.cancelled == ["model"]
    assert INTERRUPTED in _tool_results(run)[how].content
    assert leader.calls[1][-1] == ("user", STEER)
    # A team in tasks mode asks its leader again for as long as a task is open, and adds the answers up.
    assert run.content.startswith("answer to the steer")
    assert run.content == "answer to the steer" or how.startswith("execute_task")


@pytest.mark.parametrize("how", DELEGATIONS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_interrupt_waits_for_a_tool_of_a_member_that_is_not_interruptible(how: str, stream: bool):
    # The member runs inside the leader's delegation call, so stopping that call would stop the member's tool.
    from agno.db.base import SessionType

    signals = _Signals()
    payments: List[str] = []

    @tool(interruptible=False)
    async def payment() -> str:
        """Must not be stopped halfway."""
        signals.waiting.set()
        try:
            await signals.release.wait()
        except asyncio.CancelledError:
            payments.append("cancelled")
            raise
        payments.append("done")
        return "payment done"

    member = Agent(
        id="member", name="Member", model=_Model(signals, tools=[("payment", {})]), tools=[payment], telemetry=False
    )
    team, leader = _team_that_delegates(signals, how, member)

    async def _release_later() -> None:
        await signals.waiting.wait()
        await asyncio.sleep(0.1)
        signals.release.set()

    releaser = asyncio.create_task(_release_later())
    run, steer, _ = await _steer_while_waiting(team, signals, stream=stream)
    await releaser

    assert payments == ["done"]
    # The member is stopped once its tool has returned: the leader answers the steer without waiting for more.
    assert INTERRUPTED in _tool_results(run)[how].content
    assert leader.calls[1][-1] == ("user", STEER)
    assert run.content.startswith("answer to the steer")
    # What the tool returned is kept with the member's run.
    stored = team.db.get_session(session_id=SESSION_ID, session_type=SessionType.TEAM).runs
    member_run = next(r for r in stored if r.run_id != RUN_ID)
    assert [m.content for m in member_run.messages if m.role == "tool"] == ["payment done"]
    assert member_run.status == RunStatus.cancelled


@pytest.mark.parametrize("how", DELEGATIONS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_the_run_of_a_member_an_interrupt_stopped_is_recorded(how: str, stream: bool):
    from agno.db.base import SessionType

    signals = _Signals()
    team, _ = _team_that_delegates(signals, how)

    run, _, _ = await _steer_while_waiting(team, signals, stream=stream)

    # The member started and may have done part of its work: its run is kept, as cancelled, under the leader's.
    stored = team.db.get_session(session_id=SESSION_ID, session_type=SessionType.TEAM).runs
    member_runs = [r for r in stored if r.run_id != RUN_ID]
    assert [(r.agent_id, r.parent_run_id, r.status) for r in member_runs] == [("member", RUN_ID, RunStatus.cancelled)]
    assert [m.role for m in member_runs[0].messages if m.role != "system"] == ["user"]
    # Nobody cancelled it, and it does not say so.
    assert member_runs[0].content == steer_module.STOPPED_BY_STEER
    if not stream:
        # The run handed back holds it too; a stored team run does not hold its members' runs.
        assert [m.run_id for m in run.member_responses] == [member_runs[0].run_id]
    assert run.status == RunStatus.completed


@pytest.mark.parametrize("how", ["delegate_task_to_member", "delegate_task_to_members", "execute_task"])
@pytest.mark.asyncio
async def test_a_stream_is_told_that_the_member_an_interrupt_stopped_has_ended(how: str):
    signals = _Signals()
    team, _ = _team_that_delegates(signals, how)

    _, _, events = await _steer_while_waiting(team, signals, stream=True)

    # The member's task was cancelled, so it yields nothing more. The stream goes on without it:
    # it is told that the member's run ended, which also ends whatever that run had started.
    of_member = [e for e in events if getattr(e, "agent_id", None) == "member"]
    assert of_member[0].event == "RunStarted"
    ended = of_member[-1]
    assert (ended.event, ended.reason) == ("RunCancelled", steer_module.STOPPED_BY_STEER)
    assert (ended.run_id, ended.parent_run_id) == (of_member[0].run_id, RUN_ID)
    assert [e.event for e in of_member].count("RunCancelled") == 1


@pytest.mark.parametrize("how", ["delegate_task_to_member", "delegate_task_to_members", "execute_task"])
@pytest.mark.asyncio
async def test_a_stream_is_told_that_the_tool_call_of_a_stopped_member_has_ended(how: str):
    from agno.db.base import SessionType

    signals = _Signals()
    member = Agent(
        id="member",
        name="Member",
        model=_Model(signals, tools=[("slow", {})]),
        tools=_tools(signals),
        telemetry=False,
    )
    team, _ = _team_that_delegates(signals, how, member)

    _, _, events = await _steer_while_waiting(team, signals, stream=True)

    # The member was in a tool call. The call is reported as ended and interrupted, not left open
    # and not as one that failed, and then the member's run as ended.
    assert signals.cancelled == ["slow"]
    of_member = [e for e in events if getattr(e, "agent_id", None) == "member"]
    names = [e.event for e in of_member]
    assert names.count("ToolCallStarted") == names.count("ToolCallCompleted") == 1
    assert names[-2:] == ["ToolCallCompleted", "RunCancelled"]
    ended = of_member[-2]
    assert (ended.tool.tool_name, ended.tool.interrupted, ended.parent_run_id) == ("slow", True, RUN_ID)
    # The stored run of the member says the same.
    stored = team.db.get_session(session_id=SESSION_ID, session_type=SessionType.TEAM).runs
    member_run = next(r for r in stored if r.run_id != RUN_ID)
    assert [(t.tool_name, t.interrupted, t.tool_call_error) for t in member_run.tools] == [("slow", True, True)]


@pytest.mark.parametrize("how", ["execute_task", "execute_tasks_parallel"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_task_an_interrupt_stopped_is_handed_back_to_the_leader(how: str, stream: bool):
    from agno.db.base import SessionType
    from agno.team._task_tools import STOPPED_TASK_NOTE
    from agno.team.task import TaskStatus, load_task_list

    signals = _Signals()
    team, leader = _team_that_delegates(signals, how)

    _, _, events = await _steer_while_waiting(team, signals, stream=stream)

    # Nothing runs the task any more: it is not left in progress, and it says why.
    session = team.db.get_session(session_id=SESSION_ID, session_type=SessionType.TEAM)
    task = load_task_list(session.session_data["session_state"]).tasks[0]
    assert (task.status, task.notes) == (TaskStatus.pending, [STOPPED_TASK_NOTE])
    # The leader reads that when it is shown the tasks again. It read a task in progress before,
    # and ran it again after it had answered a steer that asked it to stop.
    shown = leader.calls[2][-1][1]
    assert "PENDING" in shown and "IN_PROGRESS" not in shown and STOPPED_TASK_NOTE in shown
    if stream:
        updates = [(e.status, e.previous_status) for e in events if e.event == "TeamTaskUpdated"]
        assert updates[-1] == ("pending", "in_progress")


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_interrupt_keeps_the_member_that_had_finished_its_parallel_task(stream: bool):
    from agno.db.base import SessionType
    from agno.team.mode import TeamMode
    from agno.team.task import TASK_LIST_KEY, TaskList, TaskStatus, load_task_list

    signals = _Signals()
    quick_returned = asyncio.Event()

    class _WaitsForTheQuickMember(_Model):
        async def _wait_until_cancelled(self) -> None:
            await quick_returned.wait()
            await super()._wait_until_cancelled()

    quick = Agent(id="quick", name="Quick", model=_Model(signals), telemetry=False)
    waiting = Agent(id="waiting", name="Waiting", model=_WaitsForTheQuickMember(signals, hang=True), telemetry=False)
    run_quick = quick.arun

    async def _arun(*args: Any, **kwargs: Any) -> Any:
        done = await run_quick(*args, **kwargs)
        quick_returned.set()
        return done

    quick.arun = _arun  # type: ignore[method-assign]

    tasks = TaskList()
    done_task = tasks.create_task(title="summary", description="summary", assignee="quick")
    open_task = tasks.create_task(title="research", description="research", assignee="waiting")
    team = Team(
        id="team-1",
        members=[quick, waiting],
        model=_Model(signals, tools=[("execute_tasks_parallel", {"task_ids": [done_task.id, open_task.id]})]),
        db=InMemoryDb(),
        telemetry=False,
        mode=TeamMode.tasks,
        session_state={TASK_LIST_KEY: tasks.to_dict()},
    )

    run, _, _ = await _steer_while_waiting(team, signals, stream=stream)

    # The member that had finished is kept with its answer, next to the one the steer stopped.
    session = team.db.get_session(session_id=SESSION_ID, session_type=SessionType.TEAM)
    members = {r.agent_id: r for r in session.runs if r.run_id != RUN_ID}
    assert {name: (r.parent_run_id, r.status) for name, r in members.items()} == {
        "quick": (RUN_ID, RunStatus.completed),
        "waiting": (RUN_ID, RunStatus.cancelled),
    }
    assert members["quick"].content == "answer"
    if not stream:
        assert {m.run_id for m in run.member_responses} == {r.run_id for r in members.values()}
    # Its task is done, so the leader is not asked to run it again.
    stored_tasks = load_task_list(session.session_data["session_state"])
    assert stored_tasks.get_task(done_task.id).status == TaskStatus.completed
    assert stored_tasks.get_task(done_task.id).result == "answer"
    assert stored_tasks.get_task(open_task.id).status != TaskStatus.completed


@pytest.mark.parametrize("how", DELEGATIONS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_interrupt_stops_a_generator_tool_of_a_member(how: str, stream: bool):
    # The member reads what the tool yields from a queue, while the tool runs in a task of its own.
    # Stopping the member is not enough: that task is stopped with it.
    signals = _Signals()
    done: List[str] = []

    @tool
    async def report() -> AsyncIterator[str]:
        """Streams its output, and waits in between."""
        yield "started"
        signals.waiting.set()
        try:
            await signals.release.wait()
        except asyncio.CancelledError:
            signals.cancelled.append("report")
            raise
        done.append("report")
        yield "finished"

    member_model = _Model(signals, tools=[("report", {})])
    member = Agent(id="member", name="Member", model=member_model, tools=[report], telemetry=False)
    team, leader = _team_that_delegates(signals, how, member)
    before = asyncio.all_tasks()

    run, steer, _ = await _steer_while_waiting(team, signals, stream=stream)

    assert run.content.startswith("answer to the steer")
    assert signals.cancelled == ["report"]
    # Nothing the member started is still running, and the tool does not carry on once it could.
    assert [task for task in asyncio.all_tasks() - before if not task.done()] == []
    signals.release.set()
    await asyncio.sleep(0.05)
    assert done == []


# -- A model call -------------------------------------------------------------


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_interrupt_stops_the_model_call_and_asks_again(component_type: str):
    signals = _Signals()
    model = _Model(signals, hang=True)
    component = _component(signals, model, component_type)

    run, steer, _ = await _steer_while_waiting(component, signals)

    assert signals.cancelled == ["model"]
    assert len(model.calls) == 2
    assert model.calls[1] == [("user", "go"), ("user", STEER)]
    assert _roles(run) == ["user", "user", "assistant"]
    assert run.status == RunStatus.completed and run.content == "answer to the steer"


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_interrupted_stream_keeps_the_text_it_already_sent(component_type: str):
    signals = _Signals()
    model = _Model(signals, hang=True, partial=["Here is ", "the long report "])
    component = _component(signals, model, component_type)

    run, steer, events = await _steer_while_waiting(component, signals, stream=True)

    # The model reads what the person read, then the steer.
    assert model.calls[1][-1] == ("user", STEER)
    kept = [(m.role, m.content) for m in run.messages if m.role != "system"]
    assert kept[:3] == [("user", "go"), ("assistant", "Here is the long report"), ("user", STEER)]
    prefix = "Team" if component_type == "team" else ""
    names = [e.event for e in events]
    # The stopped request is reported as ended before the steer and the request that answers it.
    steered = names.index(f"{prefix}RunSteered")
    assert names[steered - 1] == f"{prefix}ModelRequestCompleted"
    assert names[steered + 1] == f"{prefix}ModelRequestStarted"
    # The text stays in the messages. The run's content is the answer, as in a run that does not stream.
    assert run.content == "answer to the steer"


class _SpeaksAndCites(_Model):
    """Streams an answer with audio, citations, an image and provider data, then waits or finishes."""

    def __init__(self, signals: _Signals, hang: bool = True, steer_as_it_ends: bool = False):
        super().__init__(signals, hang=hang)
        self.steer_as_it_ends = steer_as_it_ends

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        messages = self._record(args, kwargs)
        if len(self.calls) == 1:
            yield ModelResponse(
                role="assistant",
                content="the long report",
                audio=Audio(id="spoken", content=b"spoken report", transcript="the long report"),
                citations=Citations(urls=[UrlCitation(url="https://example.com/report")]),
                images=[Image(id="chart", url="https://example.com/chart.png")],
                provider_data={"response_id": "abandoned"},
                event=ModelResponseEvent.assistant_response.value,
            )
            if self.hang:
                await self._wait_until_cancelled()
            if self.steer_as_it_ends:
                await Agent.asteer_run(RUN_ID, STEER, interrupt=True)
            return
        yield self._answer(messages)


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stopped", ["while it streams", "as it ends"])
@pytest.mark.asyncio
async def test_an_answer_a_steer_replaced_leaves_nothing_but_its_message(component_type: str, stopped: str):
    # The replaced answer is not the run's: neither its text nor what came with it.
    signals = _Signals()
    model = _SpeaksAndCites(signals, hang=stopped == "while it streams", steer_as_it_ends=stopped == "as it ends")
    component = _component(signals, model, component_type)

    if stopped == "while it streams":
        run, _, _ = await _steer_while_waiting(component, signals, stream=True)
    else:
        async for _ in component.arun("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True):
            pass
        run = component.get_run_output(RUN_ID, SESSION_ID)

    assert run.status == RunStatus.completed and run.content == "answer to the steer"
    assert run.response_audio is None
    assert run.citations is None
    assert not run.images
    assert run.model_provider_data is None
    # The answer itself stays where the person read it, as the assistant message the steer follows.
    assert [(m.role, m.content) for m in run.messages if m.role != "system"][1] == ("assistant", "the long report")


@pytest.mark.asyncio
async def test_an_interrupted_answer_keeps_what_earlier_turns_of_the_stream_added():
    # A turn that ran its tools stands: only the answer the steer replaced is taken out.
    signals = _Signals()

    class _CallsAToolFirst(_SpeaksAndCites):
        async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
            if not any(m.role == "tool" for m in (kwargs.get("messages") or args[0])):
                messages = self._record(args, kwargs)
                response = _Model(self.signals, tools=[("fast", {})])._answer(messages)
                response.citations = Citations(urls=[UrlCitation(url="https://example.com/looked-up")])
                response.audio = Audio(id="spoken", content=b"looking it up", transcript="looking it up")
                yield response
                self.calls.clear()
                return
            async for response in super().ainvoke_stream(*args, **kwargs):
                yield response

    component = _component(signals, _CallsAToolFirst(signals))

    run, _, _ = await _steer_while_waiting(component, signals, stream=True)

    assert run.content == "answer to the steer"
    assert run.citations is not None and [u.url for u in run.citations.urls] == ["https://example.com/looked-up"]
    assert run.response_audio is not None and run.response_audio.transcript == "looking it up"


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_call_whose_tools_ran_keeps_what_came_with_it(component_type: str, stream: bool):
    # The steer arrives while the tools run, one of which was to end the run. What the batch showed as
    # the answer is taken out; the call that asked for the tools stands, and so do its sources.
    signals = _Signals()

    class _CitesAsItCallsTools(_Model):
        def _answer(self, messages: List[Any]) -> ModelResponse:
            response = super()._answer(messages)
            if response.tool_calls:
                response.citations = Citations(urls=[UrlCitation(url="https://example.com/looked-up")])
            return response

    component = _component(signals, _CitesAsItCallsTools(signals, tools=[("finish", {}), ("slow", {})]), component_type)

    run, _, _ = await _steer_while_waiting(component, signals, stream=stream)

    assert signals.cancelled == ["slow"] and run.content == "answer to the steer"
    assert run.citations is not None and [u.url for u in run.citations.urls] == ["https://example.com/looked-up"]


@pytest.mark.parametrize("steered", ["model call stopped", "tool stopped", "after a protected batch", "plain steer"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_response_a_steer_changed_is_not_cached(steered: str, stream: bool, tmp_path):
    # The cache is keyed on the run's input. The next run with that input has no steer to answer.
    signals = _Signals()
    if steered == "model call stopped":
        model = _Model(signals, hang=True, partial=["Here is ", "the long report "])
    else:
        model = _Model(signals, tools=[("payment" if steered == "after a protected batch" else "slow", {})])
    model.cache_response, model.cache_dir = True, str(tmp_path)
    agent = _component(signals, model)

    async def _release_later() -> None:
        await signals.waiting.wait()
        await asyncio.sleep(0.1)
        signals.release.set()

    releaser = asyncio.create_task(_release_later()) if steered == "after a protected batch" else None
    run, _, _ = await _steer_while_waiting(agent, signals, stream=stream, interrupt=steered != "plain steer")
    if releaser is not None:
        await releaser
    assert run.content == "answer to the steer"
    assert list(tmp_path.iterdir()) == []

    # The same input again, and nobody steers: the model is asked, and its own answer is cached.
    signals.release.set()
    calls = len(model.calls)
    again = await agent.arun("go", session_id="s2", stream=False)
    assert len(model.calls) > calls and again.content == "answer"
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.asyncio
async def test_an_interrupt_that_arrives_as_the_model_finishes_is_still_answered():
    signals = _Signals()

    class _SteersAsItAnswers(_Model):
        async def ainvoke(self, *args, **kwargs) -> ModelResponse:
            response = await super().ainvoke(*args, **kwargs)
            if len(self.calls) == 1:
                Agent.steer_run(RUN_ID, STEER, interrupt=True)
            return response

    model = _SteersAsItAnswers(signals)
    component = _component(signals, model)

    run = await asyncio.wait_for(component.arun("go", run_id=RUN_ID, session_id=SESSION_ID), 5)

    # The first answer stands, and the steer is answered after it instead of being left behind.
    assert [(m.role, m.content) for m in run.messages if m.role != "system"] == [
        ("user", "go"),
        ("assistant", "answer"),
        ("user", STEER),
        ("assistant", "answer to the steer"),
    ]


@pytest.mark.asyncio
async def test_a_steer_already_in_the_messages_does_not_stop_the_run_again(manager: InMemoryRunSteeringManager):
    # A resumed run, or one whose acknowledgement was lost: the steer is pending and already taken in.
    from agno.models.message import Message

    signals = _Signals()

    class _RunsTheToolFirst(_Model):
        def _answer(self, messages: List[Any]) -> ModelResponse:
            if not any(m.role == "tool" for m in messages):
                messages = [m for m in messages if m.content != STEER]
            return super()._answer(messages)

    component = _component(signals, _RunsTheToolFirst(signals, tools=[("slow", {})]))
    manager.add_steer(RUN_ID, RunSteer(content=STEER, id="taken", interrupt=True))

    task = asyncio.create_task(
        component.arun(
            [Message(role="user", content="go"), Message(role="user", content=STEER, id="taken")],
            run_id=RUN_ID,
            session_id=SESSION_ID,
        )
    )
    await asyncio.wait_for(signals.waiting.wait(), 5)
    await asyncio.sleep(0.05)
    assert not task.done() and signals.cancelled == []
    signals.release.set()
    run = await asyncio.wait_for(task, 5)

    assert _tool_results(run)["slow"].content == "slow done"
    assert [m.id for m in run.messages].count("taken") == 1


class _SteeredAsItAnswers(_Model):
    """Its first call returns its answer in the same step the steer arrives in: too late to be stopped."""

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        messages = self._record(args, kwargs)
        if len(self.calls) == 1:
            Agent.steer_run(RUN_ID, STEER, interrupt=True)
        return self._answer(messages)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        messages = self._record(args, kwargs)
        if len(self.calls) == 1:
            Agent.steer_run(RUN_ID, STEER, interrupt=True)
        yield self._answer(messages)


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_a_steer_that_arrives_as_the_model_answers_replaces_that_answer(component_type: str, stream: bool):
    signals = _Signals()
    model = _SteeredAsItAnswers(signals)
    component = _component(signals, model, component_type)

    if stream:
        async for _ in component.arun("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True):
            pass
        run = component.get_run_output(RUN_ID, SESSION_ID)
    else:
        run = await component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    # The model reads what it had answered; the run's answer is the one to the steer alone.
    assert model.calls[1] == [("user", "go"), ("assistant", "answer"), ("user", STEER)]
    assert run.status == RunStatus.completed and run.content == "answer to the steer"


class _Down(_Model):
    """A model whose provider is down."""

    def __deepcopy__(self, memo: Dict[int, Any]) -> "_Down":
        return self  # a component copies its fallback models; the test keeps hold of this one

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        self._record(args, kwargs)
        raise ModelProviderError("service unavailable", status_code=503, model_name=self.id, model_id=self.id)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        self._record(args, kwargs)
        raise ModelProviderError("service unavailable", status_code=503, model_name=self.id, model_id=self.id)
        yield  # pragma: no cover


class _DownAfterTheSteer(_Down):
    """Waits until a steer stops its first call, takes the steer in, and loses its provider on the next call."""

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        if not self.calls:
            self._record(args, kwargs)
            await self._wait_until_cancelled()
        return await super().ainvoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        if not self.calls:
            self._record(args, kwargs)
            await self._wait_until_cancelled()
        async for response in super().ainvoke_stream(*args, **kwargs):
            yield response


class _Answers(_Model):
    def __deepcopy__(self, memo: Dict[int, Any]) -> "_Answers":
        return self


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.asyncio
async def test_an_interrupting_steer_outlives_the_fallback_model_it_stopped(
    component_type: str, stream: bool, checkpoint: Optional[str], manager: InMemoryRunSteeringManager
):
    # The first fallback is stopped by the steer, takes it in, and then fails. The next fallback continues
    # from the turns it completed: it reads the steer where it was taken in, and is not stopped by it again.
    signals = _Signals()
    stopped, last = _DownAfterTheSteer(signals), _Answers(signals)
    component = _component(
        signals, _Down(signals), component_type, checkpoint=checkpoint, fallback_models=[stopped, last]
    )

    run, steer, _ = await _steer_while_waiting(component, signals, stream=stream)

    assert signals.cancelled == ["model"]
    assert stopped.calls[-1] == [("user", "go"), ("user", STEER)]
    assert last.calls == [[("user", "go"), ("user", STEER)]]
    assert run.status == RunStatus.completed and run.content == "answer to the steer"
    assert [m.id for m in run.messages].count(steer.id) == 1
    if checkpoint is None:
        # A checkpointed run acknowledges a steer once a stored tool result lets a retry resume with it.
        assert manager.get_pending_steers(RUN_ID) == []


# -- With a checkpoint --------------------------------------------------------


@pytest.mark.asyncio
async def test_the_checkpoint_of_an_interrupted_batch_holds_the_results_and_the_steer(
    manager: InMemoryRunSteeringManager,
):
    signals = _Signals()
    model = _Model(signals, tools=[("fast", {}), ("slow", {})])
    component = _component(signals, model, checkpoint="tool-batch")
    stored_at_second_call: List[Any] = []
    answer = model._answer

    def _look(messages: List[Any]) -> ModelResponse:
        if len(model.calls) == 2:
            stored_at_second_call.append(component.get_run_output(RUN_ID, SESSION_ID))
        return answer(messages)

    model._answer = _look  # type: ignore[method-assign]

    _, steer, _ = await _steer_while_waiting(component, signals)

    stored = stored_at_second_call[0]
    assert stored.status == RunStatus.running
    assert [m.role for m in stored.messages if m.role != "system"] == ["user", "assistant", "tool", "tool", "user"]
    assert stored.messages[-1].id == steer.id
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.asyncio
async def test_a_steer_taken_in_before_any_tool_result_stays_pending_until_the_run_ends(
    manager: InMemoryRunSteeringManager, monkeypatch
):
    # A retry of such a run starts over from its input, so the stored run does not hold the steer yet:
    # the steer is not acknowledged while the run executes. A run that completes drops it.
    signals = _Signals()
    model = _Model(signals, hang=True)
    component = _component(signals, model, checkpoint="tool-batch")
    acknowledged: List[str] = []
    pending_at_the_end: List[str] = []
    warnings: List[str] = []
    ack, drop = manager.ack_steers, manager.drop_steers

    def _ack(run_id: str, steer_ids: Any) -> None:
        ids = list(steer_ids)
        acknowledged.extend(ids)
        ack(run_id, ids)

    def _drop(run_id: str) -> int:
        pending_at_the_end.extend(s.id for s in manager.get_pending_steers(run_id))
        return drop(run_id)

    monkeypatch.setattr(manager, "ack_steers", _ack)
    monkeypatch.setattr(manager, "drop_steers", _drop)
    monkeypatch.setattr(steer_module, "log_warning", warnings.append)

    run, steer, _ = await _steer_while_waiting(component, signals)

    assert run.content == "answer to the steer"
    assert acknowledged == []
    assert pending_at_the_end == [steer.id]
    assert manager.get_pending_steers(RUN_ID) == []
    # The run took the steer in: it is not reported as one the run never read.
    assert warnings == []


# -- The sync paths -----------------------------------------------------------


def test_a_sync_run_takes_an_interrupting_steer_in_after_the_batch():
    signals = _Signals()

    @tool
    def first() -> str:
        """Steers its own run."""
        Agent.steer_run(RUN_ID, STEER, interrupt=True)
        return "first done"

    model = _Model(signals, tools=[("first", {})])
    component = Agent(model=model, tools=[first], telemetry=False)

    run = component.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert model.calls[1][-2:] == [("tool", "first done"), ("user", STEER)]
    assert run.content == "answer to the steer"


@pytest.mark.parametrize("stream", [False, True])
def test_a_sync_response_a_steer_changed_is_not_cached(stream: bool, tmp_path):
    signals = _Signals()
    steers = iter([True, False])

    @tool
    def first() -> str:
        """Steers its own run, the first time."""
        if next(steers):
            Agent.steer_run(RUN_ID, STEER)
        return "first done"

    model = _Model(signals, tools=[("first", {})])
    model.cache_response, model.cache_dir = True, str(tmp_path)
    component = Agent(model=model, tools=[first], telemetry=False)

    if stream:
        run = list(component.run("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True, yield_run_output=True))[-1]
    else:
        run = component.run("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert run.content == "answer to the steer"
    assert list(tmp_path.iterdir()) == []

    again = component.run("go", session_id="s2")
    assert again.content == "answer"
