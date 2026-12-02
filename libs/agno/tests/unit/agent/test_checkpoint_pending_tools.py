"""checkpoint="tool-batch" must not lose tool executions.

Covers three things a mid-run checkpoint used to break:
- a streaming run whose tool needs confirmation has to pause, with the pending tool listed
- a run keeps every tool execution, including the ones from before a pause
- a continue that runs an approved tool saves that fact before it goes on
"""

import json
import uuid
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional

import pytest

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.base import Model
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.run import RunStatus
from agno.run.agent import RunOutput
from agno.run.requirement import RunRequirement
from agno.tools import tool


class _TranscriptModel(Model):
    """Calls the first batch of the plan that has a tool with no result in the transcript, then answers."""

    def __init__(self, plan: List[List[tuple]]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._plan = plan

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        from agno.metrics import MessageMetrics

        messages = kwargs.get("messages") or (args[0] if args else [])
        done = [m.tool_name for m in messages if m.role == "tool"]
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


@tool
def create_record(label: str) -> str:
    """Create a record."""
    return f"record {label} created"


@tool(requires_confirmation=True)
def send_email(to: str) -> str:
    """Send an email."""
    return f"email sent to {to}"


@tool
def finish() -> str:
    """Finish."""
    return "finished"


CONFIRM_PLAN = [[("send_email", {"to": "a@example.com"})]]
TWO_BATCH_PLAN = [[("create_record", {"label": "A"})], [("finish", {})]]
PAUSE_IN_THE_MIDDLE_PLAN = [
    [("create_record", {"label": "A"})],
    [("send_email", {"to": "a@example.com"})],
    [("finish", {})],
]
APPROVE_THEN_FINISH_PLAN = [[("send_email", {"to": "a@example.com"})], [("finish", {})]]


def _agent(plan: List[List[tuple]], tools: List[Any], checkpoint: Optional[str] = "tool-batch") -> Agent:
    return Agent(
        id="checkpoint-agent",
        model=_TranscriptModel(plan),
        tools=tools,
        db=InMemoryDb(),
        checkpoint=checkpoint,  # type: ignore[arg-type]
        telemetry=False,
    )


def _run(agent: Agent, stream: bool) -> RunOutput:
    if not stream:
        return agent.run("go", session_id="s1")
    output = None
    for event in agent.run("go", session_id="s1", stream=True, yield_run_output=True):
        if isinstance(event, RunOutput):
            output = event
    assert output is not None
    return output


async def _arun(agent: Agent, stream: bool) -> RunOutput:
    if not stream:
        return await agent.arun("go", session_id="s1")
    output = None
    async for event in agent.arun("go", session_id="s1", stream=True, yield_run_output=True):
        if isinstance(event, RunOutput):
            output = event
    assert output is not None
    return output


def _approve(run: RunOutput) -> List[Any]:
    requirements = run.active_requirements
    for requirement in requirements:
        requirement.confirm()
    return requirements


def _tool_names(run: Any) -> List[Optional[str]]:
    return [t.tool_name for t in run.tools or []]


@pytest.mark.parametrize("stream", [False, True])
def test_confirmation_pauses_with_checkpointing(stream: bool):
    run = _run(_agent(CONFIRM_PLAN, [send_email]), stream)

    assert run.status == RunStatus.paused
    assert _tool_names(run) == ["send_email"]
    assert (run.tools or [])[0].requires_confirmation is True


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_confirmation_pauses_with_checkpointing_async(stream: bool):
    run = await _arun(_agent(CONFIRM_PLAN, [send_email]), stream)

    assert run.status == RunStatus.paused
    assert _tool_names(run) == ["send_email"]
    assert (run.tools or [])[0].requires_confirmation is True


@pytest.mark.parametrize("stream", [False, True])
def test_run_keeps_every_tool_execution(stream: bool):
    agent = _agent(TWO_BATCH_PLAN, [create_record, finish])

    run = _run(agent, stream)

    assert run.status == RunStatus.completed
    assert _tool_names(run) == ["create_record", "finish"]
    assert _tool_names(agent.get_run_output(run.run_id, session_id="s1")) == ["create_record", "finish"]  # type: ignore[arg-type]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_run_keeps_every_tool_execution_async(stream: bool):
    agent = _agent(TWO_BATCH_PLAN, [create_record, finish])

    run = await _arun(agent, stream)

    assert run.status == RunStatus.completed
    assert _tool_names(run) == ["create_record", "finish"]
    assert _tool_names(agent.get_run_output(run.run_id, session_id="s1")) == ["create_record", "finish"]  # type: ignore[arg-type]


def test_continue_keeps_tools_from_before_the_pause():
    agent = _agent(PAUSE_IN_THE_MIDDLE_PLAN, [create_record, send_email, finish])
    paused = agent.run("go", session_id="s1")
    assert paused.status == RunStatus.paused

    done = agent.continue_run(run_id=paused.run_id, session_id="s1", requirements=_approve(paused))

    assert done.status == RunStatus.completed
    assert _tool_names(done) == ["create_record", "send_email", "finish"]


@pytest.mark.asyncio
async def test_continue_keeps_tools_from_before_the_pause_async():
    agent = _agent(PAUSE_IN_THE_MIDDLE_PLAN, [create_record, send_email, finish])
    paused = await agent.arun("go", session_id="s1")
    assert paused.status == RunStatus.paused

    done = await agent.acontinue_run(run_id=paused.run_id, session_id="s1", requirements=_approve(paused))

    assert done.status == RunStatus.completed
    assert _tool_names(done) == ["create_record", "send_email", "finish"]


def _agent_recording_the_stored_run(seen: Dict[str, Any], checkpoint: Optional[str] = "tool-batch") -> Agent:
    """An agent whose last tool records the stored run at the moment it starts.

    That tool runs in the batch after the approved one, so what it reads is what a process
    killed at that point would leave behind.
    """
    agent = _agent(APPROVE_THEN_FINISH_PLAN, [send_email], checkpoint=checkpoint)

    @tool(name="finish")
    def finish_and_record(run_context: Any) -> str:
        """Finish."""
        stored = agent.get_run_output(run_context.run_id, session_id="s1")
        assert stored is not None
        seen["status"] = stored.status
        seen["results"] = [m.content for m in stored.messages or [] if m.role == "tool"]
        seen["awaiting_confirmation"] = [t.tool_name for t in stored.tools or [] if t.requires_confirmation]
        return "finished"

    agent.tools.append(finish_and_record)  # type: ignore[union-attr]
    return agent


@pytest.mark.parametrize("stream", [False, True])
def test_continue_saves_the_approved_tool_before_going_on(stream: bool):
    seen: Dict[str, Any] = {}
    agent = _agent_recording_the_stored_run(seen)
    paused = agent.run("go", session_id="s1")
    assert paused.status == RunStatus.paused

    if stream:
        for _ in agent.continue_run(run_id=paused.run_id, session_id="s1", requirements=_approve(paused), stream=True):
            pass
    else:
        agent.continue_run(run_id=paused.run_id, session_id="s1", requirements=_approve(paused))

    assert seen["status"] == RunStatus.running
    assert seen["results"] == ["email sent to a@example.com"]
    assert seen["awaiting_confirmation"] == []


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_continue_saves_the_approved_tool_before_going_on_async(stream: bool):
    seen: Dict[str, Any] = {}
    agent = _agent_recording_the_stored_run(seen)
    paused = await agent.arun("go", session_id="s1")
    assert paused.status == RunStatus.paused

    if stream:
        async for _ in agent.acontinue_run(
            run_id=paused.run_id, session_id="s1", requirements=_approve(paused), stream=True
        ):
            pass
    else:
        await agent.acontinue_run(run_id=paused.run_id, session_id="s1", requirements=_approve(paused))

    assert seen["status"] == RunStatus.running
    assert seen["results"] == ["email sent to a@example.com"]
    assert seen["awaiting_confirmation"] == []


def test_continue_without_checkpointing_saves_nothing_mid_run():
    seen: Dict[str, Any] = {}
    agent = _agent_recording_the_stored_run(seen, checkpoint=None)
    paused = agent.run("go", session_id="s1")

    agent.continue_run(run_id=paused.run_id, session_id="s1", requirements=_approve(paused))

    assert seen["status"] == RunStatus.paused


class _FailingModel(_TranscriptModel):
    """A provider that is down."""

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        raise RuntimeError("provider is down")


def _reject(run: RunOutput) -> List[Any]:
    """The decision as a client sends it: a copy of the requirements the run paused with."""
    requirements = [RunRequirement.from_dict(r.to_dict()) for r in run.active_requirements]
    for requirement in requirements:
        requirement.reject("no")
    return requirements


@pytest.mark.parametrize("stream", [False, True])
def test_rejection_sent_again_is_answered_once(stream: bool):
    agent = _agent(APPROVE_THEN_FINISH_PLAN, [send_email, finish])
    paused = agent.run("go", session_id="s1")
    agent.model = _FailingModel([])
    if stream:
        for _ in agent.continue_run(run_id=paused.run_id, session_id="s1", requirements=_reject(paused), stream=True):
            pass
    else:
        agent.continue_run(run_id=paused.run_id, session_id="s1", requirements=_reject(paused))
    agent.model = _TranscriptModel(APPROVE_THEN_FINISH_PLAN)

    agent.continue_run(run_id=paused.run_id, session_id="s1", requirements=_reject(paused))

    stored = agent.get_run_output(paused.run_id, session_id="s1")  # type: ignore[arg-type]
    assert stored is not None
    assert stored.status == RunStatus.completed
    assert [m.tool_name for m in stored.messages or [] if m.role == "tool"] == ["send_email", "finish"]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.asyncio
async def test_rejection_sent_again_is_answered_once_async(stream: bool):
    agent = _agent(APPROVE_THEN_FINISH_PLAN, [send_email, finish])
    paused = await agent.arun("go", session_id="s1")
    agent.model = _FailingModel([])
    if stream:
        async for _ in agent.acontinue_run(
            run_id=paused.run_id, session_id="s1", requirements=_reject(paused), stream=True
        ):
            pass
    else:
        await agent.acontinue_run(run_id=paused.run_id, session_id="s1", requirements=_reject(paused))
    agent.model = _TranscriptModel(APPROVE_THEN_FINISH_PLAN)

    await agent.acontinue_run(run_id=paused.run_id, session_id="s1", requirements=_reject(paused))

    stored = await agent.aget_run_output(paused.run_id, session_id="s1")  # type: ignore[arg-type]
    assert stored is not None
    assert stored.status == RunStatus.completed
    assert [m.tool_name for m in stored.messages or [] if m.role == "tool"] == ["send_email", "finish"]
