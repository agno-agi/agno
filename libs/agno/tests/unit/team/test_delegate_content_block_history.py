"""Regression tests for Team delegating list/Message inputs when member history is enabled (#12534)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List

import pytest

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.team import Team


@dataclass
class _DelegatingModel(Model):
    calls: int = 0
    seen_messages: List[List[Message]] = field(default_factory=list)

    def invoke(self, messages: List[Message], **_kwargs: Any) -> ModelResponse:
        if self.id == "leader":
            self.calls += 1
            # Delegate once per user turn, then finish the turn with a final response.
            if self.calls % 2 == 1:
                call = {
                    "id": f"delegate-{self.calls}",
                    "type": "function",
                    "function": {
                        "name": "delegate_task_to_member",
                        "arguments": '{"member_id":"worker","task":"answer"}',
                    },
                }
                return ModelResponse(role="assistant", tool_calls=[call], response_usage=MessageMetrics())
            return ModelResponse(role="assistant", content="Done.", response_usage=MessageMetrics())
        self.seen_messages.append(list(messages))
        return ModelResponse(role="assistant", content="Paris.", response_usage=MessageMetrics())

    def _parse_provider_response(self, response: Any, **_kwargs: Any) -> Any:
        return response

    def _parse_provider_response_delta(self, response: Any) -> Any:
        return response

    async def ainvoke(self, messages: List[Message], **_kwargs: Any) -> ModelResponse:
        return self.invoke(messages, **_kwargs)

    def invoke_stream(self, messages: List[Message], **_kwargs: Any) -> Any:
        yield self.invoke(messages, **_kwargs)

    async def ainvoke_stream(self, messages: List[Message], **_kwargs: Any) -> Any:
        yield self.invoke(messages, **_kwargs)


def _build_team(worker_model: _DelegatingModel) -> Team:
    db = InMemoryDb()
    worker = Agent(
        id="worker",
        name="Worker",
        model=worker_model,
        add_history_to_context=True,
        telemetry=False,
    )
    return Team(
        id="team",
        model=_DelegatingModel(id="leader"),
        members=[worker],
        db=db,
        determine_input_for_members=False,
        telemetry=False,
    )


def test_team_preserves_content_block_input_with_member_history():
    worker_model = _DelegatingModel(id="worker-model")
    team = _build_team(worker_model)

    team.run("What is the capital of France?", session_id="s-blocks")
    follow_up = [{"type": "text", "text": "Which river flows through it?"}]
    team.run(follow_up, session_id="s-blocks")

    assert len(worker_model.seen_messages) >= 2
    second_turn = [(m.role, m.content) for m in worker_model.seen_messages[1] if m.role != "system"]
    assert ("user", follow_up) in second_turn


@pytest.mark.asyncio
async def test_team_preserves_content_block_input_with_member_history_async():
    worker_model = _DelegatingModel(id="worker-model")
    team = _build_team(worker_model)

    await team.arun("What is the capital of France?", session_id="s-blocks-async")
    follow_up = [{"type": "text", "text": "Which river flows through it?"}]
    await team.arun(follow_up, session_id="s-blocks-async")

    assert len(worker_model.seen_messages) >= 2
    second_turn = [(m.role, m.content) for m in worker_model.seen_messages[1] if m.role != "system"]
    assert ("user", follow_up) in second_turn
