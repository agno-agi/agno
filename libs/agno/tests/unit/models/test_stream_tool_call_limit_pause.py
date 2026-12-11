"""Regression tests for streamed runs where ``tool_call_limit`` skips a HITL tool.

``response_stream`` / ``aresponse_stream`` used to infer "this batch pauses for human
input" from the declarations of the calls in the batch, while ``run_function_calls``
skips a call over ``tool_call_limit`` with a "Tool call limit reached" result instead of
pausing it. A declared-but-skipped HITL call therefore ended the stream right after the
batch: ``status=completed``, empty content, no requirement to resume. The non-streamed
loops infer the pause from the executions that really paused, so the same setup answered.

Covers: limit skips the HITL tool (run continues), the HITL tool is within the limit (run
still pauses), a real pause next to a skipped sibling, and a refused
``prepare_confirmation``.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Tuple

import pytest

from agno.agent.agent import Agent
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.tools.decorator import tool

ANSWER = "FINAL ANSWER"
LIMIT_SKIPPED = "Tool call limit reached. Tool call hitl_action not executed. Don't try to execute it again."

HITL_KINDS = ["confirmation", "external_execution", "user_input"]

# Records every real execution so the tests can prove the skipped call never ran.
_HITL_EXECUTIONS: List[str] = []


@pytest.fixture(autouse=True)
def _clear_hitl_executions() -> Iterator[None]:
    _HITL_EXECUTIONS.clear()
    yield
    _HITL_EXECUTIONS.clear()


@tool
def lookup(q: str) -> str:
    """Look something up.

    Args:
        q (str): What to look up.
    """
    return "lookup-result"


def _hitl_tool(kind: str) -> Tuple[Any, Dict[str, Any]]:
    """Build a fresh HITL tool of ``kind`` (and its arguments) so tests cannot alias flags."""
    if kind == "confirmation":

        @tool(requires_confirmation=True)
        def hitl_action(row: int) -> str:
            """Delete a row.

            Args:
                row (int): The row to delete.
            """
            _HITL_EXECUTIONS.append("confirmation")
            return "deleted"

        return hitl_action, {"row": 1}

    if kind == "external_execution":

        @tool(external_execution=True)
        def hitl_action(row: int) -> str:
            """Delete a row.

            Args:
                row (int): The row to delete.
            """
            _HITL_EXECUTIONS.append("external_execution")
            return "deleted"

        return hitl_action, {"row": 1}

    assert kind == "user_input"

    @tool(requires_user_input=True, user_input_fields=["quantity"])
    def hitl_action(item: str, quantity: int | None = None) -> str:
        """Place an order.

        Args:
            item (str): What to order.
            quantity (int | None): How many to order, supplied by the human.
        """
        _HITL_EXECUTIONS.append("user_input")
        return f"ordered {quantity} {item}"

    return hitl_action, {"item": "pen"}


class _TwoTurnModel(Model):
    """Calls ``lookup`` plus one HITL tool in the first turn, then answers.

    The second turn records its tool messages so a test can assert the model really got
    the limit error / refusal result before answering.
    """

    def __init__(self, hitl_name: str, hitl_args: Dict[str, Any], hitl_first: bool = False):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._hitl_name = hitl_name
        self._hitl_args = hitl_args
        self._hitl_first = hitl_first
        self._turn = 0
        self.seen_tool_results: List[Tuple[Optional[str], Optional[str]]] = []

    def _next(self, args: tuple, kwargs: Dict[str, Any]) -> ModelResponse:
        messages = kwargs.get("messages") or (args[0] if args else [])
        self._turn += 1
        response = ModelResponse(role="assistant")
        if self._turn == 1:
            lookup_call = {
                "id": "call-lookup",
                "type": "function",
                "function": {"name": "lookup", "arguments": json.dumps({"q": "x"})},
            }
            hitl_call = {
                "id": "call-hitl",
                "type": "function",
                "function": {"name": self._hitl_name, "arguments": json.dumps(self._hitl_args)},
            }
            response.tool_calls = [hitl_call, lookup_call] if self._hitl_first else [lookup_call, hitl_call]
        else:
            self.seen_tool_results = [(m.tool_name, m.content) for m in messages if m.role == "tool"]
            response.content = ANSWER
        response.response_usage = MessageMetrics(input_tokens=1, output_tokens=1, total_tokens=2)
        return response

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(args, kwargs)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        return self._next(args, kwargs)

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        yield self._next(args, kwargs)

    async def ainvoke_stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ModelResponse]:
        yield self._next(args, kwargs)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()


def _agent(kind: str, limit: Optional[int], hitl_first: bool = False) -> Tuple[Agent, Any]:
    hitl_tool, hitl_args = _hitl_tool(kind)
    agent = Agent(
        model=_TwoTurnModel(hitl_name="hitl_action", hitl_args=hitl_args, hitl_first=hitl_first),
        tools=[lookup, hitl_tool],
        tool_call_limit=limit,
        telemetry=False,
    )
    return agent, hitl_tool


def _results_by_tool(agent: Agent) -> Dict[str, Optional[str]]:
    """Tool results the second turn was sent, keyed by tool name (async calls finish out of order)."""
    return {name: content for name, content in agent.model.seen_tool_results}  # type: ignore[attr-defined]


def _run(agent: Agent) -> RunOutput:
    return agent.run("go")


def _stream(agent: Agent) -> RunOutput:
    output = None
    for event in agent.run("go", stream=True, yield_run_output=True):
        if isinstance(event, RunOutput):
            output = event
    assert output is not None
    return output


async def _astream(agent: Agent) -> RunOutput:
    output = None
    async for event in agent.arun("go", stream=True, yield_run_output=True):
        if isinstance(event, RunOutput):
            output = event
    assert output is not None
    return output


def _assert_completed_without_pause(run: RunOutput) -> None:
    assert run.status == RunStatus.completed
    assert run.content == ANSWER
    assert run.is_paused is False
    assert run.active_requirements == []


def _assert_paused_on_hitl(run: RunOutput, kind: str) -> None:
    assert run.status == RunStatus.paused
    assert run.is_paused is True
    assert len(run.active_requirements) == 1
    execution = run.active_requirements[0].tool_execution
    assert execution is not None
    assert execution.tool_name == "hitl_action"
    if kind == "confirmation":
        assert execution.requires_confirmation is True
    elif kind == "external_execution":
        assert execution.external_execution_required is True
    else:
        assert execution.requires_user_input is True
    # The paused call was not executed.
    assert _HITL_EXECUTIONS == []


@pytest.mark.parametrize("kind", HITL_KINDS)
def test_streamed_run_answers_when_limit_skips_hitl_tool(kind: str):
    """The skipped call is not a pause: the model gets the error result and answers."""
    agent, _ = _agent(kind, limit=1)

    run = _stream(agent)

    _assert_completed_without_pause(run)
    # The lookup ran, the HITL call was skipped, and both results reached the model.
    assert _results_by_tool(agent) == {"lookup": "lookup-result", "hitl_action": LIMIT_SKIPPED}
    # The skipped call never executed, so nothing was deleted / ordered.
    assert _HITL_EXECUTIONS == []


@pytest.mark.parametrize("kind", HITL_KINDS)
@pytest.mark.asyncio
async def test_async_streamed_run_answers_when_limit_skips_hitl_tool(kind: str):
    agent, _ = _agent(kind, limit=1)

    run = await _astream(agent)

    _assert_completed_without_pause(run)
    assert _results_by_tool(agent) == {"lookup": "lookup-result", "hitl_action": LIMIT_SKIPPED}
    assert _HITL_EXECUTIONS == []


@pytest.mark.parametrize("kind", HITL_KINDS)
def test_non_streamed_run_answers_when_limit_skips_hitl_tool(kind: str):
    """Control: the non-streamed path already behaved this way."""
    agent, _ = _agent(kind, limit=1)

    run = _run(agent)

    _assert_completed_without_pause(run)
    assert _results_by_tool(agent) == {"lookup": "lookup-result", "hitl_action": LIMIT_SKIPPED}
    assert _HITL_EXECUTIONS == []


@pytest.mark.parametrize("kind", HITL_KINDS)
def test_streamed_run_still_pauses_when_hitl_tool_is_within_limit(kind: str):
    """Control: fixing the skip case must not swallow a real pause."""
    agent, _ = _agent(kind, limit=2)

    run = _stream(agent)

    _assert_paused_on_hitl(run, kind)


@pytest.mark.parametrize("kind", HITL_KINDS)
@pytest.mark.asyncio
async def test_async_streamed_run_still_pauses_when_hitl_tool_is_within_limit(kind: str):
    agent, _ = _agent(kind, limit=2)

    run = await _astream(agent)

    _assert_paused_on_hitl(run, kind)


@pytest.mark.parametrize("kind", HITL_KINDS)
def test_streamed_run_pauses_when_real_pause_and_skipped_sibling_share_a_batch(kind: str):
    """A genuine pause still ends the turn even if another call was skipped."""
    agent, _ = _agent(kind, limit=1, hitl_first=True)

    run = _stream(agent)

    _assert_paused_on_hitl(run, kind)


def test_streamed_run_continues_when_prepare_confirmation_refuses():
    """A prepared confirmation that refuses returns its message and is not a pause."""
    agent, hitl_tool = _agent("confirmation", limit=2)
    refusal = "Could not verify the row. Nothing was deleted."

    async def refuse(arguments: Dict[str, Any], run_context: Any) -> str:
        return refusal

    hitl_tool.prepare_confirmation = refuse

    run = _stream(agent)

    _assert_completed_without_pause(run)
    assert _results_by_tool(agent) == {"lookup": "lookup-result", "hitl_action": refusal}
    assert _HITL_EXECUTIONS == []


@pytest.mark.asyncio
async def test_async_streamed_run_continues_when_prepare_confirmation_refuses():
    agent, hitl_tool = _agent("confirmation", limit=2)
    refusal = "Could not verify the row. Nothing was deleted."

    async def refuse(arguments: Dict[str, Any], run_context: Any) -> str:
        return refusal

    hitl_tool.prepare_confirmation = refuse

    run = await _astream(agent)

    _assert_completed_without_pause(run)
    assert _results_by_tool(agent) == {"lookup": "lookup-result", "hitl_action": refusal}
    assert _HITL_EXECUTIONS == []


def _model_and_tools(kind: str) -> Tuple[Model, List[Any]]:
    hitl_tool, hitl_args = _hitl_tool(kind)
    return _TwoTurnModel(hitl_name="hitl_action", hitl_args=hitl_args), [lookup, hitl_tool]


@pytest.mark.parametrize("kind", HITL_KINDS)
def test_response_stream_continues_without_a_run_response(kind: str):
    """The model loop must decide from its own batch, not from agent-side requirements.

    ``run_response`` is optional for ``response_stream``; with it missing there is no
    requirement store to fall back on, so the pause has to be inferred from the events.
    """
    model, tools = _model_and_tools(kind)

    responses = list(
        model.response_stream(
            messages=[Message(role="user", content="go")],
            tools=tools,
            tool_call_limit=1,
        )
    )

    assert any(isinstance(response, ModelResponse) and response.content == ANSWER for response in responses)
    assert _HITL_EXECUTIONS == []
