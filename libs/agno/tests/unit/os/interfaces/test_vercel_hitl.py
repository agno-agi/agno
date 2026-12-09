"""Offline HTTP tests for UI tool results and the shared continuation gates."""

import json
from typing import AsyncIterator, Iterator
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.os import AgentOS
from agno.os.config import AuthorizationConfig
from agno.os.interfaces.vercel import VercelAISDK
from agno.os.interfaces.vercel.input import ChatRequest, extract_tool_results
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.team import Team
from agno.tools import tool
from tests.unit.os.interfaces.test_vercel_router import JWT_SECRET, OS_ID, headers, parts


class ScriptedModel(Model):
    """Request one tool, then respond after continuation without a provider API."""

    def __init__(self, delegate=False):
        super().__init__(id="scripted", name="scripted", provider="test")
        self.turns = 0
        self.delegate = delegate

    def _next(self) -> ModelResponse:
        self.turns += 1
        if self.turns == 1:
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "delegate-1" if self.delegate else "call-1",
                        "type": "function",
                        "function": {
                            "name": "delegate_task_to_member" if self.delegate else "change_color",
                            "arguments": '{"member_id":"member","task":"change color"}'
                            if self.delegate
                            else '{"color":"blue"}',
                        },
                    }
                ],
            )
        return ModelResponse(role="assistant", content="all done", event=ModelResponseEvent.assistant_response.value)

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next()

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next()

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next()

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next()

    def _parse_provider_response(self, response, **kwargs) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response) -> ModelResponse:
        return response


@pytest.fixture(params=["confirmation", "external_execution"])
def paused_chat(request, tmp_path):
    executed = []

    @tool(
        requires_confirmation=request.param == "confirmation", external_execution=request.param == "external_execution"
    )
    def change_color(color: str) -> str:
        """Change the page color."""
        executed.append(color)
        return color

    db = SqliteDb(db_file=str(tmp_path / "vercel.db"))
    agent = Agent(id="paused-agent", model=ScriptedModel(), tools=[change_color], db=db, telemetry=False)
    os = AgentOS(
        id=OS_ID,
        agents=[agent],
        interfaces=[VercelAISDK(agent=agent)],
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[JWT_SECRET], algorithm="HS256"),
        telemetry=False,
    )
    client = TestClient(os.get_app())
    user = {"id": "u", "role": "user", "parts": [{"type": "text", "text": "go"}]}
    initial = parts(client.post("/chat", json={"id": "chat-1", "messages": [user]}, headers=headers("owner")))
    call = next(p for p in initial if p["type"] == "tool-input-available")
    assert call["input"] == {"color": "blue"}
    assert not any(p["type"].startswith("tool-output-") for p in initial)
    assert initial[-1] == {"type": "finish"}
    session = db.get_session(session_id="chat-1", session_type="agent")
    assert session.runs[-1].status == RunStatus.paused
    output = {"accepted": True} if request.param == "confirmation" else {"color": "blue"}
    body = {
        "id": "chat-1",
        "messages": [
            user,
            {
                "id": "a",
                "role": "assistant",
                "parts": [
                    {
                        "type": "tool-change_color",
                        "toolCallId": call["toolCallId"],
                        "state": "output-available",
                        "output": output,
                    }
                ],
            },
        ],
    }
    return client, db, body, executed, request.param, session.runs[-1].run_id


def test_paused_run_resumes_through_second_post(paused_chat):
    client, db, body, executed, pause_type, run_id = paused_chat
    events = parts(client.post("/chat", json=body, headers=headers("owner")))
    assert not any(p["type"] == "error" for p in events), events
    assert events[0] == {"type": "start", "messageId": "a"}
    assert any(p.get("delta") == "all done" for p in events)
    session = db.get_session(session_id="chat-1", session_type="agent")
    assert len(session.runs) == 1
    assert session.runs[0].run_id == run_id
    assert session.runs[0].status == RunStatus.completed
    assert executed == (["blue"] if pause_type == "confirmation" else [])
    if pause_type == "external_execution":
        assert json.loads(session.runs[0].tools[0].result) == {"color": "blue"}


def test_admin_approval_blocks_before_streaming(paused_chat):
    client, db, body, executed, _, run_id = paused_chat
    db.get_approvals = AsyncMock(return_value=([{"id": "approval", "status": "pending"}], 1))
    response = client.post("/chat", json=body, headers=headers("owner"))
    assert response.status_code == 403
    assert "admin approval" in response.json()["detail"]
    assert "x-vercel-ai-ui-message-stream" not in response.headers
    assert db.get_approvals.await_args.kwargs["run_id"] == run_id
    assert executed == []
    assert db.get_session(session_id="chat-1", session_type="agent").runs[0].status == RunStatus.paused


@pytest.mark.parametrize("pending,scopes", [(False, ["agents:run"]), (True, ["agents:run", "approvals:write"])])
def test_continuation_allowed_after_gate(paused_chat, pending, scopes):
    client, db, body, _, _, _ = paused_chat
    db.get_approvals = AsyncMock(return_value=([{"id": "approval"}], 1) if pending else ([], 0))
    events = parts(client.post("/chat", json=body, headers=headers("owner", scopes)))
    assert not any(p["type"] == "error" for p in events)
    if pending:
        db.get_approvals.assert_not_awaited()


@pytest.mark.parametrize("paused_chat", ["confirmation"], indirect=True)
def test_confirmation_rejection_does_not_execute(paused_chat):
    client, db, body, executed, _, _ = paused_chat
    body["messages"][-1]["parts"][0]["output"] = {"accepted": False, "note": "Declined"}
    events = parts(client.post("/chat", json=body, headers=headers("owner")))
    assert not any(p["type"] == "error" for p in events)
    assert executed == []
    assert db.get_session(session_id="chat-1", session_type="agent").runs[0].tools[0].confirmed is False


def test_only_trailing_assistant_tools_are_answers():
    tool_part = {"type": "dynamic-tool", "toolCallId": "t", "state": "output-available", "output": "done"}
    messages = [{"id": "a", "role": "assistant", "parts": [tool_part]}]
    assert extract_tool_results(ChatRequest(id="chat", messages=messages).messages)[0].content == "done"
    messages.append({"id": "u", "role": "user", "parts": [{"type": "text", "text": "next"}]})
    assert extract_tool_results(ChatRequest(id="chat", messages=messages).messages) == []


def test_team_member_pause_resumes_top_level_team(tmp_path):
    executed = []

    @tool(requires_confirmation=True)
    def change_color(color: str) -> str:
        """Change the page color."""
        executed.append(color)
        return color

    db = SqliteDb(db_file=str(tmp_path / "team.db"))
    member = Agent(id="member", name="Color", model=ScriptedModel(), tools=[change_color], db=db, telemetry=False)
    team = Team(id="leader", members=[member], model=ScriptedModel(delegate=True), db=db, telemetry=False)
    client = TestClient(AgentOS(teams=[team], interfaces=[VercelAISDK(team=team)], telemetry=False).get_app())
    user = {"id": "u", "role": "user", "parts": [{"type": "text", "text": "go"}]}
    initial = parts(client.post("/chat", json={"id": "chat-1", "messages": [user]}))
    activity = [p for p in initial if p["type"] == "data-agno-member"]
    assert activity and all(p["transient"] for p in activity)
    assert any(p["data"]["status"] == "paused" for p in activity)
    call = next(p for p in initial if p["type"] == "tool-input-available" and p["toolName"] == "change_color")
    assistant = {
        "id": "a",
        "role": "assistant",
        "parts": [
            {
                "type": "tool-change_color",
                "toolCallId": call["toolCallId"],
                "state": "output-available",
                "output": {"accepted": True},
            }
        ],
    }
    resumed = parts(client.post("/chat", json={"id": "chat-1", "messages": [user, assistant]}))
    assert not any(p["type"] == "error" for p in resumed), resumed
    assert any(p.get("delta") == "all done" for p in resumed)
    assert executed == ["blue"]
    session = db.get_session(session_id="chat-1", session_type="team")
    team_run = next(r for r in session.runs if isinstance(r, TeamRunOutput))
    assert team_run.status == RunStatus.completed


def test_partial_answers_do_not_continue_or_mutate_stored_requirements(paused_chat, monkeypatch):
    from copy import deepcopy
    from unittest.mock import MagicMock

    from agno.run.requirement import RunRequirement

    client, db, body, executed, _, _ = paused_chat
    session = db.get_session(session_id="chat-1", session_type="agent")
    second_tool = deepcopy(session.runs[0].requirements[0].tool_execution)
    second_tool.tool_call_id = "unanswered"
    session.runs[0].requirements.append(RunRequirement(tool_execution=second_tool))
    db.upsert_session(session)
    continuation = MagicMock()
    monkeypatch.setattr(Agent, "acontinue_run", continuation)
    events = parts(client.post("/chat", json=body, headers=headers("owner")))
    assert any(p["type"] == "error" and "Partial resume" in p["errorText"] for p in events)
    continuation.assert_not_called()
    assert executed == []
    stored = db.get_session(session_id="chat-1", session_type="agent")
    assert all(not r.is_resolved() for r in stored.runs[0].requirements)


def test_unmatched_tool_results_do_not_start_another_run(paused_chat):
    client, db, body, _, _, _ = paused_chat
    body["messages"][-1]["parts"][0]["toolCallId"] = "unknown"
    events = parts(client.post("/chat", json=body, headers=headers("owner")))
    assert any(p["type"] == "error" and "No paused run" in p["errorText"] for p in events)
    assert len(db.get_session(session_id="chat-1", session_type="agent").runs) == 1


@pytest.mark.parametrize("paused_chat", ["external_execution"], indirect=True)
def test_failed_external_result_is_recorded(paused_chat):
    client, db, body, executed, _, _ = paused_chat
    answer = body["messages"][-1]["parts"][0]
    answer.pop("output")
    answer.update(state="output-error", errorText="Browser refused")
    events = parts(client.post("/chat", json=body, headers=headers("owner")))
    assert not any(p["type"] == "error" for p in events)
    stored = db.get_session(session_id="chat-1", session_type="agent").runs[0]
    assert stored.tools[0].tool_call_error is True
    assert stored.tools[0].result == "Browser refused"
    assert executed == []


@pytest.mark.parametrize("changes", [{"toolCallId": ""}, {"state": "output-error"}])
def test_malformed_tool_result_returns_422(paused_chat, changes):
    client, db, body, executed, _, _ = paused_chat
    body["messages"][-1]["parts"][0].update(changes)
    response = client.post("/chat", json=body, headers=headers("owner"))
    assert response.status_code == 422
    assert executed == []
    assert db.get_session(session_id="chat-1", session_type="agent").runs[0].status == RunStatus.paused
