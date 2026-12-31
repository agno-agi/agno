"""A message sent to a run while it executes is taken in after the current tool batch, or after the answer.

Each test runs a real Agent or Team on a scripted model. The first tool steers its own run,
so the steer arrives while a tool batch is running, in every execution mode. A model that
steers its own run while it answers stands for a steer that arrives during the last model call.
"""

import json
import uuid
import asyncio
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional

import pytest

from agno.agent import _run as agent_run
from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.exceptions import ModelProviderError
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.run import RunStatus
from agno.run import steer as steer_module
from agno.run.steering_management import InMemoryRunSteeringManager, RunSteer
from agno.team.team import Team
from agno.tools import tool

RUN_ID = "r1"
SESSION_ID = "s1"
STEER = "skip the report, just send the summary"

PLAN = [[("first", {})], [("second", {})]]


class _ScriptedModel(Model):
    """Calls the first batch of the plan with a tool that has no result yet, then answers.

    Records the messages each call was given.
    """

    def __init__(self, plan: List[List[tuple]]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._plan = plan
        self.calls: List[List[tuple]] = []

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        from agno.metrics import MessageMetrics

        messages = kwargs.get("messages") or (args[0] if args else [])
        self.calls.append([(m.role, m.content) for m in messages if m.role != "assistant"])
        done = [m.tool_name for m in messages if m.role == "tool" and not m.from_history]
        response = ModelResponse(role="assistant")
        for batch in self._plan:
            if any(name not in done for name, _ in batch):
                response.tool_calls = [
                    {
                        "id": f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(call_args)},
                    }
                    for name, call_args in batch
                ]
                break
        else:
            response.content = "done"
            response.event = ModelResponseEvent.assistant_response.value
        response.response_usage = MessageMetrics(input_tokens=1, output_tokens=1, total_tokens=2)
        return response

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(args, kwargs)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next(args, kwargs)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next(args, kwargs)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next(args, kwargs)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()


@pytest.fixture(autouse=True)
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    return fresh


class _UnavailableModel(_ScriptedModel):
    """A model whose provider is down."""

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        raise ModelProviderError("service unavailable", status_code=503, model_name="primary", model_id="primary")


class _FallbackModel(_ScriptedModel):
    """A scripted model that stays one object when a component copies its fallback models."""

    def __deepcopy__(self, memo: Dict[int, Any]) -> "_FallbackModel":
        return self


class _FailsAfterItsBatch(_ScriptedModel):
    """A fallback model that runs its tool batch and then loses its provider."""

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        messages = kwargs.get("messages") or (args[0] if args else [])
        if any(m.role == "tool" and not m.from_history for m in messages):
            raise ModelProviderError("service unavailable", status_code=503, model_name="first", model_id="first")
        return super()._next(args, kwargs)


REPORT = "the report"
SUMMARY = "the summary"


class _SteeredWhileAnswering(_FallbackModel):
    """A model whose run is steered while it writes its answer. It answers again once it has read the steer."""

    def __init__(self, plan: Optional[List[List[tuple]]] = None, answers: tuple = (REPORT, SUMMARY)):
        super().__init__(plan or [])
        self.steers: List[RunSteer] = []
        self.answers = answers

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        response = super()._next(args, kwargs)
        if response.tool_calls:
            return response
        messages = kwargs.get("messages") or (args[0] if args else [])
        if any(m.role == "user" and m.content == STEER for m in messages):
            response.content = self.answers[1]
        else:
            self.steers.append(Agent.steer_run(RUN_ID, STEER))
            response.content = self.answers[0]
        return response


class _Scene:
    """One component whose first tool steers the run and whose second tool looks at what is stored."""

    def __init__(
        self,
        component_type: str = "agent",
        checkpoint: Optional[str] = None,
        plan: Any = None,
        on_fallback: bool = False,
        failing_fallback: bool = False,
        model: Optional[_SteeredWhileAnswering] = None,
        **settings: Any,
    ):
        self.steers: List[RunSteer] = [] if model is None else model.steers
        self.stored_at_second: Any = None
        self.pending_at_second: List[RunSteer] = []
        self.model = model or (_FallbackModel if on_fallback else _ScriptedModel)(PLAN if plan is None else plan)

        @tool
        def first() -> str:
            """The batch that is running when the steer arrives."""
            # A model that takes over from one that failed may run the batch again. The steer is sent once.
            if not (failing_fallback and self.steers):
                self.steers.append(Agent.steer_run(RUN_ID, STEER))
            return "first done"

        @tool
        def second() -> str:
            """The batch after the steer."""
            self.stored_at_second = self.component.get_run_output(RUN_ID, SESSION_ID)
            self.pending_at_second = steer_module.get_steering_manager().get_pending_steers(RUN_ID)
            return "second done"

        @tool(requires_confirmation=True)
        def send_email() -> str:
            """Needs a person's approval."""
            return "email sent"

        common: Dict[str, Any] = dict(
            id="component-1",
            model=self.model,
            tools=[first, second, send_email],
            db=InMemoryDb(),
            checkpoint=checkpoint,
            telemetry=False,
            **settings,
        )
        if on_fallback:
            # The primary model is down, so the scripted model runs the whole loop as its fallback.
            fallbacks: List[Any] = [_FailsAfterItsBatch(PLAN)] if failing_fallback else []
            common.update(model=_UnavailableModel([]), fallback_models=[*fallbacks, self.model])
        if component_type == "team":
            member = Agent(id="member", name="Member", model=_ScriptedModel([]), telemetry=False)
            self.component: Any = Team(members=[member], **common)
        else:
            self.component = Agent(**common)

    @property
    def steer(self) -> RunSteer:
        assert len(self.steers) == 1
        return self.steers[0]

    def stored(self) -> Any:
        return self.component.get_run_output(RUN_ID, SESSION_ID)

    def assert_steered(self) -> None:
        # The call after the first batch sees the steer as a user message, right after the tool result.
        after_batch = next(call for call in self.model.calls if ("tool", "first done") in call)
        assert after_batch[-2:] == [("tool", "first done"), ("user", STEER)]
        stored = self.stored()
        assert stored.status == RunStatus.completed
        assert [m.id for m in stored.messages].count(self.steer.id) == 1
        steer_message = next(m for m in stored.messages if m.id == self.steer.id)
        assert (steer_message.role, steer_message.content) == ("user", STEER)
        # It is stored where the model saw it: after the result of the batch it arrived in.
        kept = [(m.role, m.content) for m in stored.messages if m.role in ("tool", "user")]
        assert kept[kept.index(("tool", "first done")) + 1] == ("user", STEER)
        assert steer_module.get_steering_manager().get_pending_steers(RUN_ID) == []


# -- Every execution mode -----------------------------------------------------


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
def test_run_takes_a_steer_in_after_the_tool_batch(component_type: str, checkpoint: Optional[str]):
    scene = _Scene(component_type, checkpoint)

    scene.component.run("go", run_id=RUN_ID, session_id=SESSION_ID)

    scene.assert_steered()


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.asyncio
async def test_async_run_takes_a_steer_in_after_the_tool_batch(component_type: str, checkpoint: Optional[str]):
    scene = _Scene(component_type, checkpoint)

    await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    scene.assert_steered()


async def _run_in(scene: "_Scene", mode: str, run_id: str = RUN_ID, session_id: str = SESSION_ID) -> None:
    if mode == "run":
        scene.component.run("go", run_id=run_id, session_id=session_id)
    elif mode == "arun":
        await scene.component.arun("go", run_id=run_id, session_id=session_id)
    elif mode == "stream":
        list(scene.component.run("go", run_id=run_id, session_id=session_id, stream=True))
    else:
        async for _ in scene.component.arun("go", run_id=run_id, session_id=session_id, stream=True):
            pass


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_fallback_model_takes_the_steer_in(component_type: str, checkpoint: Optional[str], mode: str):
    # A fallback model runs its loop on its own copy of the messages. The steer has to land in that copy.
    scene = _Scene(component_type, checkpoint, on_fallback=True)

    await _run_in(scene, mode)

    scene.assert_steered()


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_steer_outlives_the_fallback_model_that_took_it_in(
    component_type: str, checkpoint: Optional[str], mode: str
):
    # The first fallback takes the steer in after its batch and then fails. The next fallback continues
    # from the turns it completed: it reads the steer where it was taken in, and does not run the batch again.
    scene = _Scene(component_type, checkpoint, on_fallback=True, failing_fallback=True)

    await _run_in(scene, mode)

    scene.assert_steered()
    assert [m.content for m in scene.stored().messages if m.role == "tool"] == ["first done", "second done"]


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_steer_a_fallback_model_took_in_is_acknowledged_when_the_run_pauses(
    component_type: str, mode: str, manager
):
    # A paused run keeps the steers it has not taken in. The one its fallback model took in is not among them.
    scene = _Scene(component_type, plan=[[("first", {})], [("send_email", {})]], on_fallback=True)

    await _run_in(scene, mode)

    stored = scene.stored()
    assert stored.status == RunStatus.paused
    assert [m.id for m in stored.messages].count(scene.steer.id) == 1
    assert manager.get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("is_async", [False, True])
@pytest.mark.asyncio
async def test_a_steer_a_failed_fallback_model_took_in_is_reported_once(component_type: str, is_async: bool):
    # The first fallback takes the steer in and fails; the second finds it in the messages, still unacknowledged.
    scene = _Scene(component_type, on_fallback=True, failing_fallback=True)
    kwargs: Dict[str, Any] = dict(run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True)

    if is_async:
        events = [event async for event in scene.component.arun("go", **kwargs)]
    else:
        events = list(scene.component.run("go", **kwargs))

    prefix = "Team" if component_type == "team" else ""
    assert [e.steer_id for e in events if e.event == f"{prefix}RunSteered"] == [scene.steer.id]
    scene.assert_steered()


def _assert_steered_event(scene: _Scene, events: List[Any], component_type: str) -> None:
    prefix = "Team" if component_type == "team" else ""
    names = [e.event for e in events]
    steered = [e for e in events if e.event == f"{prefix}RunSteered"]
    assert len(steered) == 1
    assert (steered[0].steer_id, steered[0].content, steered[0].run_id) == (scene.steer.id, STEER, RUN_ID)
    # Reported after the batch it waited for and before the model call it steers.
    position = names.index(f"{prefix}RunSteered")
    assert names[position - 1] == f"{prefix}ToolCallCompleted"
    assert names[position + 1] == f"{prefix}ModelRequestStarted"


@pytest.mark.parametrize("component_type", ["agent", "team"])
def test_stream_reports_the_steer(component_type: str):
    scene = _Scene(component_type)

    events = list(scene.component.run("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True))

    scene.assert_steered()
    _assert_steered_event(scene, events, component_type)


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_async_stream_reports_the_steer(component_type: str):
    scene = _Scene(component_type)

    events = [
        event
        async for event in scene.component.arun(
            "go", run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True
        )
    ]

    scene.assert_steered()
    _assert_steered_event(scene, events, component_type)


@pytest.mark.asyncio
async def test_stream_without_events_still_takes_the_steer_in():
    scene = _Scene()

    events = [e async for e in scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True)]

    scene.assert_steered()
    assert "RunSteered" not in [e.event for e in events]


def test_steered_event_is_stored_and_read_back():
    scene = _Scene()
    scene.component.store_events = True

    list(scene.component.run("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True))

    stored = [e for e in scene.stored().events or [] if e.event == "RunSteered"]
    assert [(e.steer_id, e.content) for e in stored] == [(scene.steer.id, STEER)]


# -- With a checkpoint --------------------------------------------------------


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.asyncio
async def test_the_checkpoint_after_the_batch_holds_the_steer(component_type: str):
    scene = _Scene(component_type, checkpoint="tool-batch")

    await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    # What a process killed during the second batch would leave behind.
    stored = scene.stored_at_second
    assert stored.status == RunStatus.running
    assert [(m.role, m.content) for m in stored.messages if m.role in ("user", "tool")] == [
        ("user", "go"),
        ("tool", "first done"),
        ("user", STEER),
    ]
    assert stored.last_checkpoint_at_message_index == len(stored.messages)
    assert scene.pending_at_second == []


@pytest.mark.asyncio
async def test_a_steer_stays_pending_until_its_checkpoint_is_written(monkeypatch):
    scene = _Scene(checkpoint="tool-batch")
    real_checkpoint = agent_run.acheckpoint_run
    failures = [1]

    async def checkpoint_that_fails_once(*args, **kwargs):
        if failures:
            failures.pop()
            raise ConnectionError("database unavailable")
        await real_checkpoint(*args, **kwargs)

    monkeypatch.setattr(agent_run, "acheckpoint_run", checkpoint_that_fails_once)

    await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    # Not stored, so not acknowledged: a resumed run would find it again.
    assert [s.id for s in scene.pending_at_second] == [scene.steer.id]
    # The run still took it in, once, and acknowledged it at the next checkpoint.
    scene.assert_steered()


def _break_the_first_checkpoint(scene: _Scene, monkeypatch, how: str) -> None:
    """Make the checkpoint after the first batch store nothing, without anything raising into the run.

    "error": the database refuses the writes; the storage layer logs that and carries on.
    "fenced": the save is dropped as a stale attempt's, which reports as handled.
    """
    db = scene.component.db
    real_session, real_run = db.upsert_session, db.upsert_run
    broken = [True]

    def upsert_session(*args, **kwargs):
        if broken[0]:
            if how == "error":
                raise ConnectionError("database unavailable")
            return None
        return real_session(*args, **kwargs)

    def upsert_run(*args, **kwargs):
        if broken[0]:
            raise ConnectionError("database unavailable")
        return real_run(*args, **kwargs)

    monkeypatch.setattr(db, "upsert_session", upsert_session)
    monkeypatch.setattr(db, "upsert_run", upsert_run)
    if how == "fenced":
        from agno.run import status_persist

        async def adropped(*args, **kwargs):
            return broken[0]

        monkeypatch.setattr(status_persist, "persist_worker_owned_run", lambda *args, **kwargs: broken[0])
        monkeypatch.setattr(status_persist, "apersist_worker_owned_run", adropped)

    # The write works again from the second batch on.
    real_get_pending = steer_module.get_steering_manager().get_pending_steers

    def repair_after_reading(run_id):
        pending = real_get_pending(run_id)
        if scene.model.calls and len(scene.model.calls) >= 2:
            broken[0] = False
        return pending

    monkeypatch.setattr(steer_module.get_steering_manager(), "get_pending_steers", repair_after_reading)
    monkeypatch.setattr(steer_module.get_steering_manager(), "aget_pending_steers", _async(repair_after_reading))


def _async(fn):
    async def wrapper(*args, **kwargs):
        return fn(*args, **kwargs)

    return wrapper


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("how", ["error", "fenced"])
@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_a_steer_stays_pending_when_its_checkpoint_was_not_stored(
    component_type: str, how: str, mode: str, monkeypatch
):
    scene = _Scene(component_type, checkpoint="tool-batch")
    _break_the_first_checkpoint(scene, monkeypatch, how)

    if mode == "sync":
        scene.component.run("go", run_id=RUN_ID, session_id=SESSION_ID)
    else:
        await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    # Nothing raised, but the store never got the steer: a run resumed here must find it again.
    assert scene.stored_at_second is None
    assert [s.id for s in scene.pending_at_second] == [scene.steer.id]
    # The run still took it in, once, and acknowledged it after the next checkpoint, which was stored.
    scene.assert_steered()


@pytest.mark.asyncio
async def test_without_checkpointing_a_steer_is_acknowledged_when_taken_in():
    scene = _Scene(checkpoint=None)

    await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert scene.pending_at_second == []
    assert scene.stored_at_second is None or scene.stored_at_second.status != RunStatus.completed


# -- When a steer waits -------------------------------------------------------


@pytest.mark.asyncio
async def test_a_steer_waits_while_the_run_is_paused_for_approval(manager):
    scene = _Scene(checkpoint="tool-batch", plan=[[("send_email", {})], [("second", {})]])
    steer = await Agent.asteer_run(RUN_ID, STEER)

    paused = await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    # A user message cannot follow the tool call that waits for approval.
    assert paused.status == RunStatus.paused
    assert steer.id not in [m.id for m in scene.stored().messages]
    assert [s.id for s in manager.get_pending_steers(RUN_ID)] == [steer.id]

    requirements = paused.active_requirements
    for requirement in requirements:
        requirement.confirm()
    done = await scene.component.acontinue_run(run_id=RUN_ID, session_id=SESSION_ID, requirements=requirements)

    # The continue takes it in once the approved tool has run.
    assert done.status == RunStatus.completed
    assert [m.id for m in done.messages].count(steer.id) == 1
    assert manager.get_pending_steers(RUN_ID) == []


async def _continue_in(scene: _Scene, mode: str, requirements: Any) -> List[Any]:
    """Continue the paused run in one execution mode. Returns the events of a streaming one."""
    kwargs: Dict[str, Any] = dict(run_id=RUN_ID, session_id=SESSION_ID, requirements=requirements)
    if mode == "run":
        scene.component.continue_run(**kwargs)
    elif mode == "arun":
        await scene.component.acontinue_run(**kwargs)
    elif mode == "stream":
        return list(scene.component.continue_run(stream=True, stream_events=True, **kwargs))
    else:
        return [e async for e in scene.component.acontinue_run(stream=True, stream_events=True, **kwargs)]
    return []


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_continue_takes_in_the_steer_sent_while_the_run_was_paused(
    component_type: str, checkpoint: Optional[str], mode: str, manager
):
    # The continued run makes no further tool call: the tool it resolves is the only batch left.
    scene = _Scene(component_type, checkpoint=checkpoint, plan=[[("send_email", {})]])
    paused = await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert paused.status == RunStatus.paused
    steer = await Agent.asteer_run(RUN_ID, STEER)
    requirements = paused.active_requirements
    for requirement in requirements:
        requirement.confirm()

    events = await _continue_in(scene, mode, requirements)

    # The model call of the continue sees the steer, right after the result of the resolved tool.
    assert scene.model.calls[-1][-2:] == [("tool", "email sent"), ("user", STEER)]
    stored = scene.stored()
    assert stored.status == RunStatus.completed
    assert [m.id for m in stored.messages].count(steer.id) == 1
    assert manager.get_pending_steers(RUN_ID) == []
    if events:
        names = [e.event for e in events]
        steered = "TeamRunSteered" if component_type == "team" else "RunSteered"
        requested = "TeamModelRequestStarted" if component_type == "team" else "ModelRequestStarted"
        assert names.count(steered) == 1
        assert events[names.index(steered)].steer_id == steer.id
        assert names.index(steered) < names.index(requested)


async def _ended(run_id: str = RUN_ID) -> bool:
    """Whether the run has given its run id back. A background run does so some time after it is started."""
    from agno.run import cancel

    for _ in range(200):
        if not cancel.is_run_executing(run_id):
            break
        await asyncio.sleep(0.01)
    return not cancel.is_run_executing(run_id) and cancel.get_run_owner(run_id) is None


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream", "background", "background stream"])
@pytest.mark.asyncio
async def test_a_run_holds_its_run_id_only_while_it_executes(component_type: str, mode: str, monkeypatch):
    # However often one execution registers, its one cleanup gives the run id back.
    from agno.run import cancel

    monkeypatch.setattr(cancel, "_local_runs", cancel._LocalRuns())
    scene = _Scene(component_type, plan=[[("first", {})]])
    held: List[Any] = []
    scene.component.tools[0].entrypoint = lambda: held.append(cancel.get_run_owner(RUN_ID)) or "first done"

    if mode == "background":
        await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID, background=True)
    elif mode == "background stream":
        async for _ in scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID, background=True, stream=True):
            pass
    else:
        await _run_in(scene, mode)

    assert await _ended()
    assert [owner.component_id for owner in held] == [scene.component.id]
    assert cancel.is_run_registered_here(RUN_ID) is False


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_the_steps_of_a_workflow_neither_own_its_run_nor_keep_it_registered(
    component_type: str, mode: str, monkeypatch
):
    # A step runs in the workflow's run context and ends under its own run id. It registered under
    # the workflow's id and never took that down: the id stayed in use after the workflow ended,
    # and the first step was taken for the owner of the workflow's run, so a steer to it was accepted.
    from agno.run import cancel
    from agno.workflow import Step, Workflow

    monkeypatch.setattr(cancel, "_local_runs", cancel._LocalRuns())
    owners: List[Any] = []
    steps = []
    for name in ("one", "two"):
        scene = _Scene(component_type, plan=[[("first", {})]])
        scene.component.tools[0].entrypoint = lambda: owners.append(cancel.get_run_owner(RUN_ID)) or "first done"
        steps.append(Step(name=name, **{component_type: scene.component}))
    workflow = Workflow(id="workflow-1", steps=steps, db=InMemoryDb(), telemetry=False)

    if mode == "run":
        workflow.run("go", run_id=RUN_ID, session_id=SESSION_ID)
    elif mode == "arun":
        await workflow.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
    elif mode == "stream":
        list(workflow.run("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True))
    else:
        async for _ in workflow.arun("go", run_id=RUN_ID, session_id=SESSION_ID, stream=True):
            pass

    # The run is said to be a workflow's, so neither step's agent or team is taken for its owner.
    # A team run without async registers under its own run id only: nothing says whose the workflow's is.
    said = [owner and (owner.component_type, owner.component_id) for owner in owners]
    assert said == [None if component_type == "team" and mode in ("run", "stream") else ("workflow", None)] * 2
    assert cancel.is_run_registered_here(RUN_ID) is False
    assert cancel.get_cancellation_manager().is_executing(RUN_ID) is False


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_continued_run_holds_its_run_id_only_while_it_executes(component_type: str, mode: str, monkeypatch):
    from agno.run import cancel

    monkeypatch.setattr(cancel, "_local_runs", cancel._LocalRuns())
    scene = _Scene(component_type, plan=[[("send_email", {})]])
    paused = await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
    assert paused.status == RunStatus.paused and await _ended()
    requirements = paused.active_requirements
    for requirement in requirements:
        requirement.confirm()

    await _continue_in(scene, mode, requirements)

    assert scene.stored().status == RunStatus.completed
    assert await _ended()
    assert cancel.is_run_registered_here(RUN_ID) is False


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("mode", ["sync", "async"])
@pytest.mark.asyncio
async def test_a_continue_leaves_the_steer_pending_while_a_tool_still_waits(component_type: str, mode: str, manager):
    from agno.agent import _run as agent_run
    from agno.models.message import Message
    from agno.models.response import ToolExecution
    from agno.run.messages import RunMessages
    from agno.team import _run as team_run

    # A tool resumed by the continue asked again: its call has no result yet.
    scene = _Scene(component_type, plan=[[("send_email", {})]])
    paused = await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)
    paused.tools = [ToolExecution(tool_call_id="call_1", tool_name="send_email", requires_user_input=True)]
    steer = await Agent.asteer_run(RUN_ID, STEER)
    asked = {"id": "call_1", "type": "function", "function": {"name": "send_email", "arguments": "{}"}}
    waiting = [Message(role="user", content="go"), Message(role="assistant", tool_calls=[asked])]
    run_messages = RunMessages(messages=list(waiting))
    session = scene.component.get_session(session_id=SESSION_ID)
    module = team_run if component_type == "team" else agent_run
    name = "checkpoint_resolved_team_tools" if component_type == "team" else "checkpoint_resolved_tools"
    steered: List[RunSteer] = []

    if mode == "sync":
        getattr(module, name)(scene.component, paused, session, run_messages, 1, None, steered)
    else:
        await getattr(module, f"a{name}")(scene.component, paused, session, run_messages, 1, None, steered)

    assert [m.role for m in run_messages.messages] == ["user", "assistant"]
    assert steered == []
    assert [s.id for s in manager.get_pending_steers(RUN_ID)] == [steer.id]


# -- A steer sent while a tool that ends the run executes -----------------------


def _ends_the_run(scene: _Scene, name: str) -> None:
    ending = next(t for t in scene.component.tools if t.name == name)
    ending.stop_after_tool_call = True
    ending.show_result = True


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_steer_sent_while_a_tool_that_ends_the_run_executes_is_taken_in(
    component_type: str, checkpoint: Optional[str], mode: str
):
    # The tool would end the run with its result. The steer was accepted while it ran: it was
    # never read, and dropped when the run completed.
    scene = _Scene(component_type, checkpoint, plan=[[("first", {})]])
    _ends_the_run(scene, "first")

    await _run_in(scene, mode)

    scene.assert_steered()
    assert len(scene.model.calls) == 2
    # The tool's result was shown as the answer the run would end on. The run's content is the answer to the steer.
    assert scene.stored().content == "done"


@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_tool_that_ends_the_run_still_ends_it_when_no_steer_waits(mode: str):
    scene = _Scene(plan=[[("second", {})]])
    _ends_the_run(scene, "second")

    await _run_in(scene, mode)

    assert len(scene.model.calls) == 1
    assert scene.stored().content == "second done"


# -- A steer sent while the model answers --------------------------------------


def _assert_steered_after_the_answer(scene: _Scene) -> None:
    # The model answered, the run took the steer in where it was about to stop, and the model answered again.
    assert len(scene.model.calls) == 2
    assert scene.model.calls[1][-1] == ("user", STEER)
    stored = scene.stored()
    assert stored.status == RunStatus.completed
    # The answer the steer came after stays in the messages. The run's content is the next one.
    assert stored.content == SUMMARY
    spoken = [(m.role, m.content) for m in stored.messages if m.role in ("user", "assistant")]
    assert spoken[-3:] == [("assistant", REPORT), ("user", STEER), ("assistant", SUMMARY)]
    assert [m.id for m in stored.messages].count(scene.steer.id) == 1
    assert steer_module.get_steering_manager().get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_steer_sent_while_the_model_answers_is_taken_in(
    component_type: str, checkpoint: Optional[str], mode: str
):
    scene = _Scene(component_type, checkpoint, model=_SteeredWhileAnswering())

    await _run_in(scene, mode)

    _assert_steered_after_the_answer(scene)


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_steer_sent_while_the_model_answers_after_its_tools_is_taken_in(component_type: str, mode: str):
    scene = _Scene(component_type, model=_SteeredWhileAnswering([[("second", {})]]))

    await _run_in(scene, mode)

    assert len(scene.model.calls) == 3
    assert scene.model.calls[2][-2:] == [("tool", "second done"), ("user", STEER)]
    assert scene.stored().content == SUMMARY


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("checkpoint", [None, "tool-batch"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_fallback_model_takes_in_a_steer_sent_while_it_answered(
    component_type: str, checkpoint: Optional[str], mode: str
):
    scene = _Scene(component_type, checkpoint, on_fallback=True, model=_SteeredWhileAnswering())

    await _run_in(scene, mode)

    _assert_steered_after_the_answer(scene)


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("is_async", [False, True])
@pytest.mark.asyncio
async def test_stream_reports_a_steer_sent_while_the_model_answered(component_type: str, is_async: bool):
    scene = _Scene(component_type, model=_SteeredWhileAnswering())
    kwargs: Dict[str, Any] = dict(run_id=RUN_ID, session_id=SESSION_ID, stream=True, stream_events=True)

    if is_async:
        events = [event async for event in scene.component.arun("go", **kwargs)]
    else:
        events = list(scene.component.run("go", **kwargs))

    _assert_steered_after_the_answer(scene)
    prefix = "Team" if component_type == "team" else ""
    names = [e.event for e in events]
    steered = [e for e in events if e.event == f"{prefix}RunSteered"]
    assert [(e.steer_id, e.content, e.run_id) for e in steered] == [(scene.steer.id, STEER, RUN_ID)]
    # Both answers are streamed, the steer is reported between them, and the run completes with the second.
    position = names.index(f"{prefix}RunSteered")
    said = [(names.index(e.event, i), e.content) for i, e in enumerate(events) if e.event == f"{prefix}RunContent"]
    assert [content for _, content in said] == [REPORT, SUMMARY]
    assert said[0][0] < position < said[1][0]
    assert names[position + 1] == f"{prefix}ModelRequestStarted"
    completed = next(e for e in events if e.event == f"{prefix}RunCompleted")
    assert completed.content == SUMMARY


@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_structured_answer_is_the_one_given_after_the_steer(mode: str):
    from pydantic import BaseModel

    class Reply(BaseModel):
        title: str

    answers = (json.dumps({"title": REPORT}), json.dumps({"title": SUMMARY}))
    scene = _Scene(model=_SteeredWhileAnswering(answers=answers), output_schema=Reply)

    await _run_in(scene, mode)

    # Two answers run together would not parse: the first is superseded. A stored run holds the parsed answer as a dict.
    assert scene.stored().content == {"title": SUMMARY}


@pytest.mark.asyncio
async def test_a_steer_sent_before_a_run_with_no_tools_is_answered_after_its_first_answer(manager):
    scene = _Scene(plan=[])
    steer = await Agent.asteer_run(RUN_ID, STEER)

    done = await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert done.status == RunStatus.completed
    assert len(scene.model.calls) == 2 and scene.model.calls[1][-1] == ("user", STEER)
    assert [m.id for m in done.messages].count(steer.id) == 1
    assert manager.get_pending_steers(RUN_ID) == []


# -- A steer nobody took in -----------------------------------------------------


@pytest.mark.parametrize("component_type", ["agent", "team"])
@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_steer_that_arrives_after_the_last_check_is_dropped_when_the_run_completes(
    component_type: str, mode: str, manager
):
    late: List[RunSteer] = []

    def steer_too_late(run_output: Any) -> None:
        # The model has stopped: nothing reads a steer from here on.
        late.append(Agent.steer_run(RUN_ID, "too late"))

    scene = _Scene(component_type, plan=[], post_hooks=[steer_too_late])

    await _run_in(scene, mode)

    assert len(late) == 1 and scene.stored().status == RunStatus.completed
    assert late[0].id not in [m.id for m in scene.stored().messages]
    assert manager.get_pending_steers(RUN_ID) == []

    # A later run that reuses the run id, of another agent, session and user, is not steered by it.
    other = _Scene(plan=[[("second", {})]])
    other.component.id = "component-2"
    await other.component.arun("go", run_id=RUN_ID, session_id="s2", user_id="another-user")

    assert all(content != "too late" for call in other.model.calls for _, content in call)


@pytest.mark.asyncio
async def test_steers_are_taken_in_the_order_they_were_sent():
    scene = _Scene()
    await Agent.asteer_run(RUN_ID, "sent before the run started")

    await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    assert scene.model.calls[1][-3:] == [
        ("tool", "first done"),
        ("user", "sent before the run started"),
        ("user", STEER),
    ]


@pytest.mark.asyncio
async def test_a_steer_for_another_run_is_left_alone(manager):
    scene = _Scene()
    other = await Agent.asteer_run("another-run", "not for this run")

    await scene.component.arun("go", run_id=RUN_ID, session_id=SESSION_ID)

    scene.assert_steered()
    assert other.id not in [m.id for m in scene.stored().messages]
    assert [s.id for s in manager.get_pending_steers("another-run")] == [other.id]


# -- The response cache -------------------------------------------------------


@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.parametrize("steered", ["after the batch", "after the answer"])
@pytest.mark.asyncio
async def test_a_response_a_steer_changed_is_not_cached(mode: str, steered: str, tmp_path):
    # The cache is keyed on the run's input: a later run with that input has no steer to answer.
    scene = _Scene() if steered == "after the batch" else _Scene(model=_SteeredWhileAnswering())
    scene.model.cache_response, scene.model.cache_dir = True, str(tmp_path)

    await _run_in(scene, mode)

    assert len(scene.steers) == 1
    assert any(("user", STEER) in call for call in scene.model.calls)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_response_no_steer_changed_is_still_cached(mode: str, tmp_path):
    scene = _Scene(plan=[])
    scene.model.cache_response, scene.model.cache_dir = True, str(tmp_path)

    await _run_in(scene, mode)

    assert scene.steers == []
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("mode", ["response", "aresponse"])
@pytest.mark.asyncio
async def test_a_message_a_hook_of_another_kind_adds_is_not_taken_for_a_steer(mode: str, tmp_path):
    # Only a run's own callback takes steers in. A message any other hook adds after a tool batch
    # was counted as one, and the response it belongs to was then never cached.
    from agno.tools.function import Function

    def first() -> str:
        """The first batch."""
        return "first done"

    model = _ScriptedModel([[("first", {})]])
    model.cache_response, model.cache_dir = True, str(tmp_path)
    messages = [Message(role="user", content="go")]
    tools: List[Any] = [Function.from_callable(first)]

    if mode == "response":
        model.response(
            messages, tools=tools, after_tool_results=lambda _: messages.append(Message(role="user", content="a note"))
        )
    else:

        async def _note(_: Any) -> None:
            messages.append(Message(role="user", content="a note"))

        await model.aresponse(messages, tools=tools, after_tool_results=_note)

    assert len(list(tmp_path.iterdir())) == 1


def _scene_with_a_cached_answer(tmp_path: Any, **settings: Any) -> _Scene:
    scene = _Scene(plan=[], **settings)
    scene.model.cache_response, scene.model.cache_dir = True, str(tmp_path)
    return scene


@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_cached_answer_is_not_used_while_a_steer_waits(mode: str, tmp_path):
    # A steer sent before the model is asked (here from a pre-hook) waits when the run reaches the cache.
    # The cached answer is the answer to the run's input alone, and returning it would end the run unsteered.
    steers: List[RunSteer] = []
    warmed: List[bool] = []

    def _steer_the_run(run_input: Any) -> None:
        if warmed:
            steers.append(Agent.steer_run(RUN_ID, STEER))

    scene = _scene_with_a_cached_answer(tmp_path, pre_hooks=[_steer_the_run])
    await _run_in(scene, mode, run_id="warm", session_id="s0")
    assert len(scene.model.calls) == 1 and len(list(tmp_path.iterdir())) == 1
    warmed.append(True)

    await _run_in(scene, mode)

    assert scene.model.calls[-1][-1] == ("user", STEER)
    stored = scene.stored()
    assert stored.status == RunStatus.completed
    assert [m.id for m in stored.messages].count(steers[0].id) == 1
    assert steer_module.get_steering_manager().get_pending_steers(RUN_ID) == []


@pytest.mark.parametrize("mode", ["run", "arun", "stream", "astream"])
@pytest.mark.asyncio
async def test_a_cached_answer_is_used_when_no_steer_waits(mode: str, tmp_path):
    scene = _scene_with_a_cached_answer(tmp_path)
    await _run_in(scene, mode, run_id="warm", session_id="s0")

    await _run_in(scene, mode)

    assert len(scene.model.calls) == 1
    assert scene.stored().status == RunStatus.completed
