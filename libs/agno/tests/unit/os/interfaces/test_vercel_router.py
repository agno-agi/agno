import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent, RemoteAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.config import AuthorizationConfig
from agno.os.interfaces.vercel import VercelAISDK
from agno.os.interfaces.vercel.input import ChatRequest, extract_user_input
from agno.os.interfaces.vercel.router import run_entity
from agno.run.agent import RunContentEvent, RunStartedEvent
from agno.session.agent import AgentSession
from agno.team import RemoteTeam, Team

JWT_SECRET = "vercel-router-test-secret-at-least-32-bytes"
OS_ID = "vercel-test"


def payload(**kwargs):
    return {
        "id": "chat-1",
        "trigger": "submit-message",
        "messages": [
            {"id": "old", "role": "user", "parts": [{"type": "text", "text": "Old input"}]},
            {"id": "reply", "role": "assistant", "parts": [{"type": "text", "text": "Old answer"}]},
            {
                "id": "latest",
                "role": "user",
                "parts": [{"type": "text", "text": "Hello"}, {"type": "text", "text": "there"}],
            },
        ],
        **kwargs,
    }


def parts(response):
    assert response.status_code == 200, response.text
    assert response.headers["x-vercel-ai-ui-message-stream"] == "v1"
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text.endswith("data: [DONE]\n\n")
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: {")]


def harness(monkeypatch, *, team=False, db=None, error_at=None, authorization=False, prefix=""):
    captured = []

    async def arun(self, **kwargs):
        captured.append(kwargs)
        if error_at == "start":
            raise RuntimeError("Test failure")
        yield RunStartedEvent(run_id=kwargs["run_id"])
        yield RunContentEvent(content="Hello back")
        if error_at == "content":
            raise RuntimeError("Test failure")

    entity = Team(id="test-team", members=[], db=db) if team else Agent(id="test-agent", db=db)
    monkeypatch.setattr(Team if team else Agent, "arun", arun)
    interface = VercelAISDK(team=entity, prefix=prefix) if team else VercelAISDK(agent=entity, prefix=prefix)
    agent_os = AgentOS(
        id=OS_ID,
        agents=None if team else [entity],
        teams=[entity] if team else None,
        interfaces=[interface],
        authorization=authorization,
        authorization_config=AuthorizationConfig(verification_keys=[JWT_SECRET], algorithm="HS256"),
        telemetry=False,
    )
    return TestClient(agent_os.get_app()), captured, interface


@pytest.mark.parametrize("team", [False, True])
def test_chat_stream_and_last_user_input(monkeypatch, team):
    client, captured, _ = harness(monkeypatch, team=team)
    events = parts(client.post("/chat", json=payload()))
    assert [part["type"] for part in events] == [
        "start",
        "start-step",
        "text-start",
        "text-delta",
        "text-end",
        "finish-step",
        "finish",
    ]
    assert events[3]["delta"] == "Hello back"
    kwargs = captured[0]
    assert kwargs["input"] == "Hello\nthere"
    assert kwargs["session_id"] == "chat-1"
    assert kwargs["stream"] is True and kwargs["stream_events"] is True
    assert kwargs["run_context"].session_id == "chat-1"
    assert events[0]["messageId"] == kwargs["run_id"]
    assert client.get("/status").json() == {"status": "available"}


def test_run_context(monkeypatch):
    client, captured, _ = harness(monkeypatch)
    parts(client.post("/chat", json=payload(user_id="alice", session_state={"count": 1}, dependencies={"name": "A"})))
    kwargs = captured[0]
    assert kwargs["user_id"] == "alice"
    assert kwargs["run_context"].user_id == "alice"
    assert kwargs["run_context"].session_state == {"count": 1}
    assert kwargs["run_context"].dependencies == {"name": "A"}
    assert kwargs["add_dependencies_to_context"] is True


@pytest.mark.parametrize("error_at", ["start", "content"])
def test_iterator_failure_closes_stream(monkeypatch, error_at):
    client, _, _ = harness(monkeypatch, error_at=error_at)
    events = parts(client.post("/chat", json=payload()))
    assert events[-3:] == [{"type": "error", "errorText": "Test failure"}, {"type": "finish-step"}, {"type": "finish"}]
    if error_at == "content":
        assert events[-4]["type"] == "text-end"


def headers(user_id, scopes=None):
    token = jwt.encode(
        {
            "sub": user_id,
            "aud": OS_ID,
            "scopes": scopes or ["agents:run"],
            "exp": datetime.now(UTC) + timedelta(hours=1),
        },
        JWT_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def test_session_owner_checked_before_streaming(monkeypatch, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "sessions.db"))
    db.upsert_session(AgentSession(session_id="chat-1", agent_id="test-agent", user_id="owner"))
    client, captured, _ = harness(monkeypatch, db=db, authorization=True)
    response = client.post("/chat", json=payload(user_id="owner"), headers=headers("intruder"))
    # The shared ownership guard masks an existing session with 404.
    assert response.status_code == 404
    assert "x-vercel-ai-ui-message-stream" not in response.headers
    assert captured == []
    parts(client.post("/chat", json=payload(user_id="intruder"), headers=headers("owner")))
    assert captured[0]["user_id"] == "owner"


def test_reserved_identity_rejected_before_streaming(monkeypatch):
    client, captured, _ = harness(monkeypatch)
    response = client.post("/chat", json=payload(user_id="sa:forged"))
    assert response.status_code == 403
    assert captured == []


@pytest.mark.parametrize("team", [False, True])
def test_mounted_prefix_and_rbac(monkeypatch, team):
    client, captured, interface = harness(monkeypatch, team=team, authorization=True, prefix="/vercel/v1")
    family = "teams" if team else "agents"
    assert interface.get_scope_mappings() == {"POST /vercel/v1/chat": [f"{family}:run"]}
    denied = client.post("/vercel/v1/chat", json=payload(), headers=headers("user", [f"{family}:read"]))
    assert denied.status_code == 403
    assert captured == []
    parts(client.post("/vercel/v1/chat", json=payload(), headers=headers("user", [f"{family}:run"])))


@pytest.mark.parametrize("team", [False, True])
def test_built_in_scope_mapping(monkeypatch, team):
    monkeypatch.setattr(
        "agno.os.interfaces.vercel.vercel.is_built_in", lambda family, entity_id: entity_id == "builtin"
    )
    entity = Team(id="builtin", members=[]) if team else Agent(id="builtin")
    interface = VercelAISDK(team=entity, prefix="/v") if team else VercelAISDK(agent=entity, prefix="/v")
    family = "teams" if team else "agents"
    assert interface.get_scope_mappings() == {"POST /v/chat": [f"{family}:builtin:run"]}


def test_agent_precedence_and_constructor():
    with pytest.raises(ValueError, match="requires an agent or a team"):
        VercelAISDK()
    interface = VercelAISDK(agent=Agent(id="a"), team=Team(id="t", members=[]), tags=["Chat"])
    assert interface.get_scope_mappings() == {"POST /chat": ["agents:run"]}
    assert next(route for route in interface.get_router().routes if route.path == "/chat").tags == ["Chat"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "remote_class, id_field, method",
    [(RemoteAgent, "agent_id", "run_agent_stream"), (RemoteTeam, "team_id", "run_team_stream")],
)
async def test_remote_wire_fields(remote_class, id_field, method):
    captured = {}

    async def stream(**kwargs):
        captured.update(kwargs)
        yield RunContentEvent(content="remote reply")

    entity = remote_class(base_url="http://fake-host", **{id_field: "remote"})
    entity.agentos_client = MagicMock(**{method: stream})
    request = ChatRequest(**payload(session_state={"x": 1}, dependencies={"name": "A"}))
    events = [part async for part in run_entity(entity, request, user_id="alice")]
    assert "run_context" not in captured
    assert captured["session_state"] == {"x": 1}
    assert captured["dependencies"] == {"name": "A"}
    assert captured["add_dependencies_to_context"] is True
    assert captured["session_id"] == "chat-1"
    assert captured["user_id"] == "alice"
    assert events[-1] == {"type": "finish"}


def test_media_extraction_and_forwarding(monkeypatch):
    body = payload()
    body["messages"][-1]["parts"] += [
        {"type": "file", "mediaType": "image/png", "url": "data:image/png;base64,aGVsbG8="},
        {"type": "file", "mediaType": "image/jpeg", "url": "https://example.com/image.jpg"},
        {"type": "file", "mediaType": "application/pdf", "url": "https://example.com/doc.pdf", "filename": "doc.pdf"},
        {"type": "file", "mediaType": "application/unknown", "url": "data:application/unknown,hello%20world"},
    ]
    client, captured, _ = harness(monkeypatch)
    parts(client.post("/chat", json=body))
    images, files = captured[0]["images"], captured[0]["files"]
    assert images[0].content == b"hello"
    assert images[1].url == "https://example.com/image.jpg"
    assert files[0].url == "https://example.com/doc.pdf"
    assert files[0].filename == "doc.pdf"
    assert files[1].content == b"hello world"
    assert files[1].mime_type is None


def test_latest_user_without_text_does_not_replay_history():
    body = payload()
    body["messages"][-1]["parts"] = [{"type": "data-custom", "data": {"value": 1}}]
    text, images, files = extract_user_input(ChatRequest(**body).messages)
    assert (text, images, files) == ("", [], [])


@pytest.mark.parametrize(
    "part",
    [
        {"type": "text"},
        {"type": "file", "mediaType": "image/png", "url": "file:///etc/passwd"},
        {"type": "file", "mediaType": "image/png", "url": "data:image/png;base64,%%%"},
        {"type": "file", "mediaType": "image/png", "url": "data:broken"},
        {"type": "file", "url": "https://example.com/image.png"},
    ],
)
def test_invalid_parts_rejected_before_streaming(monkeypatch, part):
    client, captured, _ = harness(monkeypatch)
    body = payload(messages=[{"id": "u", "role": "user", "parts": [part]}])
    assert client.post("/chat", json=body).status_code == 422
    assert captured == []
