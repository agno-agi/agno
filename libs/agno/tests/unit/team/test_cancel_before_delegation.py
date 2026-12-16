"""Tests verifying that cancelling a Team run before member registration prevents delegated member runs from starting."""

from typing import Any, AsyncIterator, Callable, Iterator, List, Optional

import pytest

from agno.agent import Agent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus
from agno.run.cancel import acancel_run, cancel_run, get_active_runs
from agno.run.team import TeamRunOutput
from agno.team import Team
from agno.team.mode import TeamMode


class _ScriptedModel(Model):
    """Offline model that returns scripted responses and optionally runs a hook before returning."""

    def __init__(
        self,
        responses: List[ModelResponse],
        on_invoke: Optional[Callable[[], None]] = None,
        on_ainvoke: Optional[Callable[[], Any]] = None,
    ):
        super().__init__(id="test-model", name="test-model", provider="test")
        self.instructions = None
        self._responses = list(responses)
        self._on_invoke = on_invoke
        self._on_ainvoke = on_ainvoke
        self.invoke_count = 0

    def get_instructions_for_model(self, *args, **kwargs):
        return None

    def get_system_message_for_model(self, *args, **kwargs):
        return None

    async def aget_instructions_for_model(self, *args, **kwargs):
        return None

    async def aget_system_message_for_model(self, *args, **kwargs):
        return None

    def parse_args(self, *args, **kwargs):
        return {}

    def invoke(self, *args, **kwargs) -> ModelResponse:
        self.invoke_count += 1
        if self._on_invoke is not None:
            self._on_invoke()
        return self._responses.pop(0)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        self.invoke_count += 1
        if self._on_ainvoke is not None:
            await self._on_ainvoke()
        elif self._on_invoke is not None:
            self._on_invoke()
        return self._responses.pop(0)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        self.invoke_count += 1
        if self._on_invoke is not None:
            self._on_invoke()
        yield self._responses.pop(0)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        self.invoke_count += 1
        if self._on_ainvoke is not None:
            await self._on_ainvoke()
        elif self._on_invoke is not None:
            self._on_invoke()
        yield self._responses.pop(0)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def _cancel_active_team_run() -> None:
    for run_id in list(get_active_runs().keys()):
        cancel_run(run_id)


async def _acancel_active_team_run() -> None:
    for run_id in list(get_active_runs().keys()):
        await acancel_run(run_id)


def _make_member(member_id: str, called: List[str]) -> tuple[Agent, _ScriptedModel]:
    def record_side_effect(note: str) -> str:
        """Record a side effect."""
        called.append(f"{member_id}:{note}")
        return "side effect executed"

    member_model = _ScriptedModel(
        responses=[
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": f"call-side-effect-{member_id}",
                        "type": "function",
                        "function": {"name": "record_side_effect", "arguments": '{"note": "ran"}'},
                    }
                ],
            ),
            ModelResponse(role="assistant", content="member finished"),
        ]
    )
    agent = Agent(id=member_id, name=member_id, model=member_model, tools=[record_side_effect])
    return agent, member_model


@pytest.mark.parametrize("stream", [False, True], ids=["non_stream", "stream"])
def test_sync_delegate_task_to_member_cancelled_before_registration(stream: bool) -> None:
    called: List[str] = []
    member, member_model = _make_member("worker-1", called)
    manager_model = _ScriptedModel(
        responses=[
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-delegate-1",
                        "type": "function",
                        "function": {
                            "name": "delegate_task_to_member",
                            "arguments": '{"member_id": "worker-1", "task": "do work"}',
                        },
                    }
                ],
            ),
            ModelResponse(role="assistant", content="manager done"),
        ],
        on_invoke=_cancel_active_team_run,
    )
    team = Team(name="coord-team", model=manager_model, members=[member], mode=TeamMode.coordinate)

    if stream:
        events = list(team.run("start", stream=True, yield_run_output=True))
        output = next(e for e in reversed(events) if isinstance(e, TeamRunOutput))
    else:
        output = team.run("start", stream=False)

    assert output.status == RunStatus.cancelled
    assert member_model.invoke_count == 0
    assert called == []
    assert not output.member_responses


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True], ids=["non_stream", "stream"])
async def test_async_delegate_task_to_member_cancelled_before_registration(stream: bool) -> None:
    called: List[str] = []
    member, member_model = _make_member("worker-1", called)
    manager_model = _ScriptedModel(
        responses=[
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-delegate-1",
                        "type": "function",
                        "function": {
                            "name": "delegate_task_to_member",
                            "arguments": '{"member_id": "worker-1", "task": "do work"}',
                        },
                    }
                ],
            ),
            ModelResponse(role="assistant", content="manager done"),
        ],
        on_ainvoke=_acancel_active_team_run,
    )
    team = Team(name="coord-team", model=manager_model, members=[member], mode=TeamMode.coordinate)

    if stream:
        events = [e async for e in team.arun("start", stream=True, yield_run_output=True)]
        output = next(e for e in reversed(events) if isinstance(e, TeamRunOutput))
    else:
        output = await team.arun("start", stream=False)

    assert output.status == RunStatus.cancelled
    assert member_model.invoke_count == 0
    assert called == []
    assert not output.member_responses


@pytest.mark.parametrize("stream", [False, True], ids=["non_stream", "stream"])
def test_sync_delegate_task_to_members_cancelled_before_registration(stream: bool) -> None:
    called: List[str] = []
    member1, model1 = _make_member("worker-1", called)
    member2, model2 = _make_member("worker-2", called)
    manager_model = _ScriptedModel(
        responses=[
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-broadcast-1",
                        "type": "function",
                        "function": {
                            "name": "delegate_task_to_members",
                            "arguments": '{"task": "do broadcast work"}',
                        },
                    }
                ],
            ),
            ModelResponse(role="assistant", content="manager done"),
        ],
        on_invoke=_cancel_active_team_run,
    )
    team = Team(name="bcast-team", model=manager_model, members=[member1, member2], mode=TeamMode.broadcast)

    if stream:
        events = list(team.run("start", stream=True, yield_run_output=True))
        output = next(e for e in reversed(events) if isinstance(e, TeamRunOutput))
    else:
        output = team.run("start", stream=False)

    assert output.status == RunStatus.cancelled
    assert model1.invoke_count == 0
    assert model2.invoke_count == 0
    assert called == []
    assert not output.member_responses


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True], ids=["non_stream", "stream"])
async def test_async_delegate_task_to_members_cancelled_before_registration(stream: bool) -> None:
    called: List[str] = []
    member1, model1 = _make_member("worker-1", called)
    member2, model2 = _make_member("worker-2", called)
    manager_model = _ScriptedModel(
        responses=[
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-broadcast-1",
                        "type": "function",
                        "function": {
                            "name": "delegate_task_to_members",
                            "arguments": '{"task": "do broadcast work"}',
                        },
                    }
                ],
            ),
            ModelResponse(role="assistant", content="manager done"),
        ],
        on_ainvoke=_acancel_active_team_run,
    )
    team = Team(name="bcast-team", model=manager_model, members=[member1, member2], mode=TeamMode.broadcast)

    if stream:
        events = [e async for e in team.arun("start", stream=True, yield_run_output=True)]
        output = next(e for e in reversed(events) if isinstance(e, TeamRunOutput))
    else:
        output = await team.arun("start", stream=False)

    assert output.status == RunStatus.cancelled
    assert model1.invoke_count == 0
    assert model2.invoke_count == 0
    assert called == []
    assert not output.member_responses


@pytest.mark.parametrize("stream", [False, True], ids=["non_stream", "stream"])
def test_sync_tasks_execute_task_cancelled_before_registration(stream: bool) -> None:
    called: List[str] = []
    member, member_model = _make_member("worker-1", called)
    manager_model = _ScriptedModel(
        responses=[
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-create-task",
                        "type": "function",
                        "function": {
                            "name": "create_task",
                            "arguments": '{"title": "T1", "description": "do task 1", "assignee": "worker-1"}',
                        },
                    }
                ],
            ),
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-exec-task",
                        "type": "function",
                        "function": {
                            "name": "execute_task",
                            "arguments": '{"task_id": "1", "member_id": "worker-1"}',
                        },
                    }
                ],
            ),
            ModelResponse(role="assistant", content="manager done"),
        ],
    )
    orig_invoke = manager_model.invoke
    orig_invoke_stream = manager_model.invoke_stream

    def _cancel_on_second_invoke(*args, **kwargs):
        if manager_model.invoke_count == 1:
            _cancel_active_team_run()
        return orig_invoke(*args, **kwargs)

    def _cancel_on_second_invoke_stream(*args, **kwargs):
        if manager_model.invoke_count == 1:
            _cancel_active_team_run()
        yield from orig_invoke_stream(*args, **kwargs)

    manager_model.invoke = _cancel_on_second_invoke  # type: ignore[method-assign]
    manager_model.invoke_stream = _cancel_on_second_invoke_stream  # type: ignore[method-assign]

    team = Team(name="tasks-team", model=manager_model, members=[member], mode=TeamMode.tasks)

    if stream:
        events = list(team.run("start", stream=True, yield_run_output=True))
        output = next(e for e in reversed(events) if isinstance(e, TeamRunOutput))
    else:
        output = team.run("start", stream=False)

    assert output.status == RunStatus.cancelled
    assert member_model.invoke_count == 0
    assert called == []
    assert not output.member_responses


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True], ids=["non_stream", "stream"])
async def test_async_broadcast_cancel_during_registration_barrier(
    stream: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelling in the TOCTOU window right when register_member_run runs must still block member execution."""
    import agno.team._default_tools as default_tools

    called: List[str] = []
    member1, model1 = _make_member("worker-1", called)
    member2, model2 = _make_member("worker-2", called)
    manager_model = _ScriptedModel(
        responses=[
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call-broadcast-race",
                        "type": "function",
                        "function": {
                            "name": "delegate_task_to_members",
                            "arguments": '{"task": "do broadcast work"}',
                        },
                    }
                ],
            ),
            ModelResponse(role="assistant", content="manager done"),
        ],
    )

    orig_aregister = default_tools.aregister_member_run

    async def _cancel_then_register(team_run_id: str, member_run_id: str) -> None:
        await acancel_run(team_run_id)
        await orig_aregister(team_run_id, member_run_id)

    monkeypatch.setattr(default_tools, "aregister_member_run", _cancel_then_register)

    team = Team(name="bcast-race-team", model=manager_model, members=[member1, member2], mode=TeamMode.broadcast)

    if stream:
        events = [e async for e in team.arun("start", stream=True, yield_run_output=True)]
        output = next(e for e in reversed(events) if isinstance(e, TeamRunOutput))
    else:
        output = await team.arun("start", stream=False)

    assert output.status == RunStatus.cancelled
    assert model1.invoke_count == 0
    assert model2.invoke_count == 0
    assert called == []
    assert not output.member_responses
