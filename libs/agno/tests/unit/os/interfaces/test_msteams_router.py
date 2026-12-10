from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from agno.db.base import BaseDb, SessionType
from agno.db.sqlite import SqliteDb
from agno.os.interfaces.msteams.router import (
    _format_reasoning,
    _resolve_session_config,
    attach_routes,
)
from agno.session.agent import AgentSession


@pytest.mark.parametrize("text", ["hello", "/new"])
@pytest.mark.parametrize("kind", ["personal", "groupChat"])
def test_sync_session_db_calls_run_off_event_loop(text, kind):
    import threading
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    loop_threads = []
    db_threads = []
    db = MagicMock(spec=BaseDb)

    def get_sessions(**kwargs):
        db_threads.append(threading.get_ident())
        return [], 0

    def get_session(**kwargs):
        db_threads.append(threading.get_ident())
        return None

    def upsert_session(session):
        db_threads.append(threading.get_ident())
        return session

    async def typing(*args, **kwargs):
        loop_threads.append(threading.get_ident())

    db.get_sessions.side_effect = get_sessions
    db.get_session.side_effect = get_session
    db.upsert_session.side_effect = upsert_session
    agent = SimpleNamespace(
        id="agent", name="Agent", db=db, arun=AsyncMock(return_value=RunOutput(run_id="run", content="ok"))
    )
    client, env = _build_test_client(agent=agent)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", side_effect=typing),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock),
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": text,
                    "serviceUrl": "https://svc",
                    "from": {"id": "u"},
                    "conversation": {"id": "c", "conversationType": kind},
                },
            )
        assert response.status_code == 200
        assert len(loop_threads) == 1
        assert db_threads and all(thread != loop_threads[0] for thread in db_threads)
        if text == "/new":
            agent.arun.assert_not_called()
            saved = [call.args[0] for call in db.upsert_session.call_args_list]
            if kind == "groupChat":
                reset, base = saved
                assert base.session_id == "msteams:agent:c"
                assert base.session_data == {"msteams_active_session": reset.session_id}
                db.get_session.assert_called_once_with(session_id=base.session_id, session_type=SessionType.AGENT)
            else:
                assert len(saved) == 1
                db.get_session.assert_not_called()
            db.get_sessions.assert_not_called()
        else:
            agent.arun.assert_awaited_once()
            db.upsert_session.assert_not_called()
            if kind == "groupChat":
                db.get_sessions.assert_not_called()
                db.get_session.assert_called_once_with(session_id="msteams:agent:c", session_type=SessionType.AGENT)
            else:
                db.get_sessions.assert_called_once()
    finally:
        env.stop()


@pytest.mark.parametrize("tagged", [False, True])
@pytest.mark.parametrize("streaming", [True, False])
@pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
def test_agents_and_teams_stream_their_reply_and_workflows_send_one(kind, streaming, tagged):
    from unittest.mock import AsyncMock

    from agno.agent import Agent
    from agno.models.base import Model
    from agno.models.message import MessageMetrics
    from agno.models.response import ModelResponse
    from agno.team import Team
    from agno.workflow import Step, Workflow

    class ReplyModel(Model):
        def __init__(self):
            super().__init__(id="offline", name="Offline", provider="test")

        def invoke(self, *args, **kwargs):
            return ModelResponse(role="assistant", content="final reply", response_usage=MessageMetrics())

        async def ainvoke(self, *args, **kwargs):
            return self.invoke()

        def invoke_stream(self, *args, **kwargs):
            yield self.invoke()

        async def ainvoke_stream(self, *args, **kwargs):
            yield self.invoke()

        def _parse_provider_response(self, response, **kwargs):
            return response

        def _parse_provider_response_delta(self, response):
            return response

    member = Agent(id="member", name="Member", model=ReplyModel(), telemetry=False)
    if kind == "agent":
        entity = Agent(id="agent", model=ReplyModel(), stream=True, telemetry=False)
    elif kind == "team":
        entity = Team(id="team", model=ReplyModel(), members=[member], stream=True, telemetry=False)
    else:
        entity = Workflow(id="workflow", steps=[Step(name="Reply", agent=member)], stream=True, telemetry=False)
    client, env = _build_test_client(**{kind: entity}, streaming=streaming)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
            patch(
                "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
            ) as streamed,
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "id": "request",
                    "text": "hello <at>Ravi</at>" if tagged else "hello",
                    "serviceUrl": "https://svc",
                    # Teams names the sender on every message, so the sender alone never stops streaming
                    "from": {"id": "u", "name": "Priti"},
                    "conversation": {"id": "c"},
                    "entities": (
                        [{"type": "mention", "text": "<at>Ravi</at>", "mentioned": {"id": "29:ravi", "name": "Ravi"}}]
                        if tagged
                        else []
                    ),
                },
            )
        assert response.status_code == 200
        if kind == "workflow" or not streaming or tagged:
            # A workflow, streaming off, or a message tagging people sends the reply as one message
            send.assert_awaited_once()
            assert send.call_args.args[2] == "final reply"
        else:
            # An agent or team streams one message and finishes it with the reply
            send.assert_not_awaited()
            final = streamed.call_args.args[2]
            assert final["text"] == "final reply" and final["entities"][0]["streamType"] == "final"
        assert entity.stream is True
    finally:
        env.stop()


def test_jwt_failure_does_not_log_untrusted_key_id(caplog):
    import json
    import time

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from agno.os.interfaces.msteams import security
    from agno.os.interfaces.msteams.helpers import MSTeamsConfig

    secret_url = "https://example.com/doc?sig=SECRET123"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="known-key", use="sig")
    token = jwt.encode(
        {
            "aud": "app",
            "iss": "https://api.botframework.com",
            "exp": int(time.time()) + 600,
            "serviceurl": "https://svc",
        },
        key,
        algorithm="RS256",
        headers={"kid": secret_url},
    )
    router = APIRouter()
    attach_routes(
        router,
        agent=SimpleNamespace(id="agent", name="Agent", db=None),
        config=MSTeamsConfig(app_id="app", app_password="secret", tenant_id="tenant"),
    )
    app = FastAPI()
    app.include_router(router)
    with (
        patch.object(security, "_jwk_client", security._BotFrameworkJWKClient(security._OPENID_METADATA_URL)),
        patch.object(security, "_fetch_openid_metadata", return_value={"jwks_uri": "https://example.com/keys"}),
        patch("jwt.PyJWKClient.fetch_data", return_value={"keys": [jwk]}),
        TestClient(app) as client,
    ):
        response = client.post(
            "/messages",
            json={"type": "conversationUpdate", "serviceUrl": "https://svc"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 403
    assert secret_url not in caplog.text
    assert "SECRET123" not in caplog.text
    assert token not in caplog.text


@pytest.mark.parametrize("mode", ["ok", "error", "raise", "lookup", "save", "reset", "send", "unsupported"])
def test_activity_logs_never_include_content_or_exception_text(mode, caplog):
    import logging
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus
    from agno.utils import log

    secret_url = "https://example.com/doc?sig=SECRET123"
    db = MagicMock(spec=BaseDb)
    db.get_sessions.return_value = ([], 0)
    if mode == "lookup":
        db.get_sessions.side_effect = RuntimeError(secret_url)
    if mode == "reset":
        db.upsert_session.side_effect = RuntimeError(secret_url)
    output = RunOutput(
        run_id="failed-run",
        content=secret_url if mode == "error" else "ok",
        status=RunStatus.error if mode == "error" else RunStatus.completed,
    )
    agent = SimpleNamespace(
        id="agent",
        name="Agent",
        db=db,
        arun=AsyncMock(return_value=output),
        aget_session=AsyncMock(return_value=SimpleNamespace(session_data={})),
        asave_session=AsyncMock(side_effect=RuntimeError(secret_url) if mode == "save" else None),
    )
    if mode == "raise":
        agent.arun.side_effect = RuntimeError(secret_url)
    client, env = _build_test_client(agent=agent)
    activity = {
        "type": secret_url if mode == "unsupported" else "message",
        "id": "logging",
        "text": secret_url,
        "serviceUrl": "https://svc",
        "from": {"id": "user"},
        "conversation": {"id": "personal", "conversationType": "personal"},
        "attachments": [{"name": "doc.pdf", "contentUrl": secret_url}],
    }
    if mode == "reset":
        activity["text"] = "/new"
    try:
        with (
            patch.object(log, "debug_on", True),
            caplog.at_level(logging.DEBUG, logger=log.logger.name),
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch(
                "agno.os.interfaces.msteams.router.download_attachments_async",
                new_callable=AsyncMock,
                return_value=({}, []),
            ),
            patch(
                "agno.os.interfaces.msteams.router.send_teams_message_async",
                new_callable=AsyncMock,
                side_effect=RuntimeError(secret_url) if mode == "send" else None,
            ),
        ):
            assert client.post("/messages", json=activity).status_code == 200
        assert secret_url not in caplog.text
        assert "SECRET123" not in caplog.text
        if mode == "error":
            assert "MSTeams run did not complete" in caplog.text
            assert "failed-run" not in caplog.text
    finally:
        env.stop()


@pytest.mark.parametrize(
    "second_id,conversation,expected,count",
    [
        ("same", {"id": "c"}, "duplicate", 1),
        ("different", {"id": "c"}, "processing", 2),
        ("same", {"id": "other"}, "processing", 2),
        ("same", None, "processing", 1),
    ],
)
def test_redelivered_activity_runs_only_once(second_id, conversation, expected, count):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(
        id="a", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="r", content="ok"))
    )
    client, env = _build_test_client(agent=entity)
    activity = {
        "type": "message",
        "id": "same",
        "text": "hello",
        "serviceUrl": "https://svc",
        "from": {"id": "u"},
        "conversation": {"id": "c"},
    }
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock),
        ):
            assert client.post("/messages", json=activity).json() == {"status": "processing"}
            activity.update(id=second_id, conversation=conversation)
            assert client.post("/messages", json=activity).json() == {"status": expected}
        assert entity.arun.await_count == count
    finally:
        env.stop()


def test_rejected_token_does_not_mark_activity_id():
    from unittest.mock import AsyncMock

    client, env = _build_test_client(agent=_stub_agent_with_db())
    activity = {"type": "conversationUpdate", "id": "retry-after-rejection", "conversation": {"id": "c"}}
    try:
        with patch(
            "agno.os.interfaces.msteams.router.validate_bot_framework_jwt",
            new_callable=AsyncMock,
            side_effect=[None, {}, {}],
        ):
            assert client.post("/messages", json=activity).status_code == 403
            assert client.post("/messages", json=activity).json() == {"status": "processing"}
            assert client.post("/messages", json=activity).json() == {"status": "duplicate"}
    finally:
        env.stop()


def test_duplicate_tracker_is_per_mounted_interface():
    first, env1 = _build_test_client(agent=_stub_agent_with_db())
    second, env2 = _build_test_client(agent=_stub_agent_with_db())
    activity = {"type": "conversationUpdate", "id": "same-for-two-bots", "conversation": {"id": "c"}}
    try:
        assert first.post("/messages", json=activity).json() == {"status": "processing"}
        assert first.post("/messages", json=activity).json() == {"status": "duplicate"}
        assert second.post("/messages", json=activity).json() == {"status": "processing"}
    finally:
        env2.stop()
        env1.stop()


@pytest.mark.parametrize("field", ["conversation", "from", "recipient", "attachments", "entities"])
@pytest.mark.parametrize("value", ["bad", 12, [None, "bad"]])
def test_webhook_treats_wrong_nested_types_as_missing(field, value):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(
        id="agent", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="r", content="final reply"))
    )
    client, env = _build_test_client(agent=entity)
    activity = {
        "type": "message",
        "id": "malformed",
        "text": "hello",
        "serviceUrl": "https://svc",
        "conversation": {"id": "c"},
        "from": {"id": "u"},
        "recipient": {"id": "bot", "name": "Bot"},
        field: value,
    }
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            assert client.post("/messages", json=activity).status_code == 200
        if field in ("conversation", "from"):
            entity.arun.assert_not_called()
            send.assert_not_called()
        else:
            entity.arun.assert_awaited_once()
            send.assert_awaited_once()
            assert send.call_args.args[2] == "final reply"
    finally:
        env.stop()


def test_failed_reference_save_still_replies_and_next_personal_message_repairs_it(tmp_path):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    db = SqliteDb(db_file=str(tmp_path / "repair.db"))
    scope = "msteams:agent:personal"
    saves = []

    async def arun(text, **kwargs):
        current = db.get_session(session_id=kwargs["session_id"], session_type=SessionType.AGENT)
        if current is None:
            db.upsert_session(
                AgentSession(
                    session_id=kwargs["session_id"], user_id="user", agent_id="agent", session_data={"keep": "value"}
                )
            )
        return RunOutput(run_id="run", session_id=kwargs["session_id"], content="reply")

    async def get_session(session_id):
        assert session_id == scope
        return db.get_session(session_id=session_id, session_type=SessionType.AGENT)

    async def save_session(session):
        saves.append(session.session_id)
        if len(saves) == 1:
            raise RuntimeError("storage unavailable")
        db.upsert_session(session)

    entity = SimpleNamespace(
        id="agent", name="Agent", db=db, arun=arun, aget_session=get_session, asave_session=save_session
    )
    client, env = _build_test_client(agent=entity)
    activity = {
        "type": "message",
        "id": "first",
        "text": "hello",
        "serviceUrl": "https://svc",
        "from": {"id": "user"},
        "recipient": {"id": "bot"},
        "conversation": {"id": "personal", "conversationType": "personal"},
    }
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            assert client.post("/messages", json=activity).status_code == 200
            stored = db.get_session(session_id=scope, session_type=SessionType.AGENT)
            assert stored.session_data == {"keep": "value"}
            assert send.call_args.args[2] == "reply"
            activity["id"] = "second"
            assert client.post("/messages", json=activity).status_code == 200
            stored = db.get_session(session_id=scope, session_type=SessionType.AGENT)
            assert stored.session_data["keep"] == "value"
            assert stored.session_data["msteams_conversation_ref"]["conversation_id"] == "personal"
            assert send.await_count == 2
            assert all(call.args[2] == "reply" for call in send.call_args_list)
        assert saves == [scope, scope]
    finally:
        env.stop()


def test_remote_entity_replies_without_local_session_features():
    import asyncio
    from unittest.mock import AsyncMock, PropertyMock

    from agno.agent import RemoteAgent
    from agno.os.interfaces.msteams import MSTeams
    from agno.remote.base import RemoteDb
    from agno.run.agent import RunOutput

    remote_db = RemoteDb(id="remote-db", client=MagicMock())
    entity = RemoteAgent(base_url="https://remote.example", agent_id="remote-agent")
    with (
        patch.object(RemoteAgent, "name", new_callable=PropertyMock, return_value="Remote"),
        patch.object(RemoteAgent, "db", new_callable=PropertyMock, return_value=remote_db),
        patch.object(
            entity, "arun", new_callable=AsyncMock, return_value=RunOutput(run_id="r", content="remote reply")
        ) as run,
    ):
        client, env = _build_test_client(agent=entity)
        activity = {
            "type": "message",
            "id": "normal",
            "text": "hello",
            "serviceUrl": "https://svc",
            "from": {"id": "u"},
            "conversation": {"id": "c", "conversationType": "personal"},
        }
        try:
            with (
                patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
                patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
            ):
                assert client.post("/messages", json=activity).status_code == 200
                assert send.call_args.args[2] == "remote reply"
                activity.update(id="reset", text="/new")
                assert client.post("/messages", json=activity).status_code == 200
                assert send.call_args.args[2] == "Session reset requires storage to be configured."
                assert asyncio.run(MSTeams(agent=entity).asend_alert("u", "alert")) is False
            run.assert_awaited_once()
            assert run.call_args.kwargs["stream"] is False
            assert remote_db.client.mock_calls == []
        finally:
            env.stop()


def _stub_agent_with_db():
    fake_db = MagicMock(spec=BaseDb)
    return SimpleNamespace(id="agent-1", name="Stub Agent", db=fake_db)


def _build_test_client(agent=None, team=None, workflow=None, *, show_reasoning=False, streaming=True):
    """No credentials plus the bypass flag: the only shape in which the bypass
    applies. Caller must ``env_patch.stop()`` after the request runs, since the
    flag is read lazily inside the webhook."""
    router = APIRouter()
    env_patch = patch.dict(
        "os.environ",
        {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"},
        clear=True,
    )
    env_patch.start()
    attach_routes(router, agent=agent, team=team, workflow=workflow, show_reasoning=show_reasoning, streaming=streaming)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app), env_patch


# === attach_routes: required entity guard ===


def test_attach_routes_requires_entity():
    router = APIRouter()
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app", "MICROSOFT_APP_PASSWORD": "pw", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        with pytest.raises(ValueError, match="agent, team, or workflow"):
            attach_routes(router)


# === _resolve_session_config ===


def test_resolve_session_config_flags_sync_db():
    stub = _stub_agent_with_db()
    cfg = _resolve_session_config(stub, "agent")
    assert cfg.has_db is True
    assert cfg.is_async_db is False
    assert cfg.session_type == SessionType.AGENT
    assert cfg.id_field == "agent_id"


def test_resolve_session_config_flags_async_db():
    from agno.db.base import AsyncBaseDb

    fake_async = MagicMock(spec=AsyncBaseDb)
    stub = SimpleNamespace(id="agent-1", name="Stub", db=fake_async)
    cfg = _resolve_session_config(stub, "agent")
    assert cfg.has_db is True
    assert cfg.is_async_db is True


def test_resolve_session_config_missing_db():
    stub = SimpleNamespace(id="agent-1", name="Stub", db=None)
    cfg = _resolve_session_config(stub, "agent")
    assert cfg.has_db is False
    assert cfg.is_async_db is False


def test_resolve_session_config_team_dispatch():
    fake_db = MagicMock(spec=BaseDb)
    stub_team = SimpleNamespace(id="team-1", name="Squad", db=fake_db)
    cfg = _resolve_session_config(stub_team, "team")
    assert cfg.session_type == SessionType.TEAM
    assert cfg.id_field == "team_id"


def test_resolve_session_config_workflow_dispatch():
    fake_db = MagicMock(spec=BaseDb)
    stub_wf = SimpleNamespace(id="wf-1", name="Nightly", db=fake_db)
    cfg = _resolve_session_config(stub_wf, "workflow")
    assert cfg.session_type == SessionType.WORKFLOW
    assert cfg.id_field == "workflow_id"


# === _format_reasoning ===


def test_format_reasoning_strips_action_lines():
    raw = "Thinking about it.\nAction: search\nNext Action: reply\nConfidence: 0.9\nFinal thought."
    formatted = _format_reasoning(raw)
    assert "Action:" not in formatted
    assert "Next Action:" not in formatted
    assert "Confidence:" not in formatted
    assert "Thinking about it." in formatted
    assert "Final thought." in formatted


def test_format_reasoning_drops_dividers_but_preserves_paragraphs():
    raw = "line one\n\n---\n—\nline two"
    assert _format_reasoning(raw) == "line one\n\nline two"


def test_format_reasoning_empty_input():
    assert _format_reasoning("") == ""


def test_format_reasoning_preserves_action_lines_in_code():
    code = "- ```text\r\n  Action: preserve this\r\n  Confidence: also this\r\n  ```\r\n"
    assert _format_reasoning("Action: drop this\r\n" + code + "Confidence: drop this") == code


def test_reasoning_cookbook_sends_native_summary_before_answer(tmp_path):
    import runpy
    from pathlib import Path
    from unittest.mock import AsyncMock

    from agno.models.openai import OpenAIResponses

    cookbook = Path(__file__).resolve().parents[6] / "cookbook/05_agent_os/33_msteams/reasoning_agent.py"
    provider_reply = SimpleNamespace(
        id="response",
        status="completed",
        error=None,
        usage=None,
        output_text="Use caching.",
        output=[
            SimpleNamespace(type="reasoning", summary=[{"text": "Compare both options."}]),
            SimpleNamespace(type="message", content=[]),
        ],
    )
    create = AsyncMock(return_value=provider_reply)
    with (
        patch("agno.db.sqlite.SqliteDb", return_value=SqliteDb(db_file=str(tmp_path / "reasoning.db"))),
        patch("agno.os.AgentOS"),
    ):
        example = runpy.run_path(str(cookbook))
    client, env = _build_test_client(agent=example["reasoning_agent"], show_reasoning=True)
    try:
        with (
            patch.object(
                OpenAIResponses,
                "get_async_client",
                return_value=SimpleNamespace(responses=SimpleNamespace(create=create)),
            ),
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post,
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "Compare two options",
                    "serviceUrl": "https://svc",
                    "conversation": {"id": "c"},
                    "from": {"id": "u"},
                },
            )
        assert response.status_code == 200
        create.assert_awaited_once()
        assert create.call_args.kwargs["reasoning"] == {"effort": "low", "summary": "auto"}
        assert not create.call_args.kwargs.get("tools")
        assert [call.args[2]["text"] for call in post.await_args_list] == ["_Compare both options._", "Use caching."]
    finally:
        env.stop()


# === GET /status ===


def test_status_endpoint_reports_available():
    client, env_patch = _build_test_client(agent=_stub_agent_with_db())
    try:
        resp = client.get("/status")
        assert resp.status_code == 200
        assert resp.json() == {"status": "available"}
    finally:
        env_patch.stop()


# === POST /messages — JWT rejection and body validation ===


def test_webhook_rejects_when_jwt_fails():
    """A parsed activity cannot start background work without a valid token."""
    router = APIRouter()
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        attach_routes(router, agent=_stub_agent_with_db())
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        # No Authorization header, no skip flag — expect 403
        resp = client.post("/messages", json={"type": "message", "text": "hi"})
    assert resp.status_code == 403


def test_webhook_accepts_with_skip_flag_and_returns_processing():
    client, env_patch = _build_test_client(agent=_stub_agent_with_db())
    try:
        resp = client.post(
            "/messages",
            json={"type": "conversationUpdate", "id": "act-1"},  # ignored by process_activity, harmless
        )
        assert resp.status_code == 200
        assert resp.json() == {"status": "processing"}
    finally:
        env_patch.stop()


def test_webhook_rejects_malformed_json():
    client, env_patch = _build_test_client(agent=_stub_agent_with_db())
    try:
        resp = client.post(
            "/messages",
            content=b"{not valid json",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 400
    finally:
        env_patch.stop()


# === Session selection ===


def test_throttled_typing_does_not_delay_run_but_reply_retries():
    import json
    from unittest.mock import AsyncMock

    import httpx

    from agno.os.interfaces.msteams import helpers
    from agno.run.agent import RunOutput

    events = []

    async def arun(*args, **kwargs):
        events.append("run")
        return RunOutput(run_id="run", content="answer")

    async def sleep(seconds):
        events.append(seconds)

    def handle(request):
        activity_type = json.loads(request.content)["type"]
        first = activity_type not in events
        events.append(activity_type)
        return httpx.Response(429 if first else 200, headers={"Retry-After": "20"})

    entity = SimpleNamespace(id="agent", name="Agent", db=None, arun=AsyncMock(side_effect=arun))
    client, env = _build_test_client(agent=entity)
    httpx_client = httpx.AsyncClient
    try:
        with (
            patch(
                "httpx.AsyncClient",
                side_effect=lambda **kwargs: httpx_client(transport=httpx.MockTransport(handle), **kwargs),
            ),
            patch.object(helpers, "asyncio", SimpleNamespace(sleep=sleep)),
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "hello",
                    "serviceUrl": "https://svc",
                    "from": {"id": "u"},
                    "conversation": {"id": "c"},
                },
            )
        assert response.status_code == 200
        assert events == ["typing", "run", "message", 20, "message"]
    finally:
        env.stop()


@pytest.mark.parametrize("mode", ["failed-reply", "multipart", "model-error"])
def test_final_reply_retries_only_its_failed_part_and_sends_at_most_one_notice(mode):
    import json
    from unittest.mock import AsyncMock

    import httpx

    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus

    first = "a" * 39997 + "\n" if mode == "multipart" else "first"
    content = first + "second" if mode == "multipart" else first
    output = RunOutput(content=content, status=RunStatus.error if mode == "model-error" else RunStatus.completed)
    entity = SimpleNamespace(id="a", name="Agent", db=None, arun=AsyncMock(return_value=output))
    webhook, env = _build_test_client(agent=entity)
    posts = []
    httpx_client = httpx.AsyncClient

    def handle(request):
        body = json.loads(request.content)
        posts.append(body["text"])
        if mode == "failed-reply":
            return httpx.Response(502 if len(posts) == 1 else 429, headers={"Retry-After": "0"})
        return httpx.Response(429 if mode == "multipart" and len(posts) == 2 else 200, headers={"Retry-After": "0"})

    try:
        with (
            patch(
                "httpx.AsyncClient",
                side_effect=lambda **kwargs: httpx_client(transport=httpx.MockTransport(handle), **kwargs),
            ),
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
        ):
            response = webhook.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "hello",
                    "serviceUrl": "https://svc",
                    "from": {"id": "u"},
                    "conversation": {"id": "c"},
                },
            )
        assert response.status_code == 200
        entity.arun.assert_awaited_once()
        if mode == "multipart":
            assert posts == [first.removesuffix("\n") + "  \n", "second", "second"]
        elif mode == "failed-reply":
            assert posts == [first, "Sorry, I couldn't deliver my reply. Please ask again."]
        else:
            assert posts == ["Sorry, there was an error processing your message. Please try again later."]
    finally:
        env.stop()


def test_session_lookup_finds_an_older_reset_past_other_chats(tmp_path):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    db = SqliteDb(db_file=str(tmp_path / "paging.db"))
    scope = "msteams:agent-1:chat"
    reset_id = f"{scope}:00000000000020000"
    for sid, created_at in [
        (f"{scope}:00000000000010000", 1),
        (reset_id, 1),
        (f"{scope}suffix", 100),
        *((f"msteams:agent-1:other-{index}", 2 + index) for index in range(61)),
    ]:
        db.upsert_session(AgentSession(session_id=sid, agent_id="agent-1", user_id="user", created_at=created_at))
    entity = SimpleNamespace(
        id="agent-1", name="Agent", db=db, arun=AsyncMock(return_value=RunOutput(run_id="run", content="ok"))
    )
    client, env = _build_test_client(agent=entity)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock),
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "hello",
                    "serviceUrl": "https://svc",
                    "from": {"id": "user"},
                    "conversation": {"id": "chat", "conversationType": "personal"},
                },
            )
        assert response.status_code == 200
        entity.arun.assert_awaited_once()
        assert entity.arun.call_args.kwargs["session_id"] == reset_id
    finally:
        env.stop()


def test_two_same_second_resets_use_the_later_reset(tmp_path):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    db = SqliteDb(db_file=str(tmp_path / "reset_order.db"))
    agent = SimpleNamespace(
        id="agent-1", name="Agent", db=db, arun=AsyncMock(return_value=RunOutput(run_id="run", content="ok"))
    )
    client, env = _build_test_client(agent=agent)
    activity = {
        "type": "message",
        "serviceUrl": "https://svc",
        "from": {"id": "user-1"},
        "conversation": {"id": "personal", "conversationType": "personal"},
        "text": "/new",
    }
    scope = "msteams:agent-1:personal"
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.time", return_value=1_700_000_060),
            patch(
                "agno.os.interfaces.msteams.router.time_ns",
                create=True,
                side_effect=[1_700_000_060_000_000_000, 1_700_000_060_001_000_000],
            ),
            patch(
                "agno.os.interfaces.msteams.router.uuid4",
                side_effect=[SimpleNamespace(hex="f" * 32), SimpleNamespace(hex="0" * 32)],
            ),
        ):
            for activity_id in ["reset-first", "reset-second"]:
                activity["id"] = activity_id
                assert client.post("/messages", json=activity).status_code == 200
            agent.arun.assert_not_called()
            activity.update(id="after-resets", text="after both resets")
            assert client.post("/messages", json=activity).status_code == 200
        agent.arun.assert_awaited_once()
        assert agent.arun.call_args.kwargs["session_id"] == f"{scope}:17000000600010000"
        rows, total = db.get_sessions(session_type=SessionType.AGENT, deserialize=False)
        assert total == 2
        assert {row["session_id"] for row in rows} == {f"{scope}:1700000060000ffff", f"{scope}:17000000600010000"}
    finally:
        env.stop()


def test_new_session_survives_a_same_second_save_on_the_old_one(tmp_path):
    """`/new` races the run that was in flight when it was typed: that run's save
    stamps the old session with the same whole second the new one was created in."""
    db = SqliteDb(db_file=str(tmp_path / "teams_sessions.db"))
    old_id = "msteams:agent-1:conv-1"
    new_id = f"{old_id}:1700000060000abcd"
    first_message, reset = 1_700_000_000, 1_700_000_060

    old = AgentSession(
        session_id=old_id,
        user_id="user-1",
        agent_id="agent-1",
        created_at=first_message,
        updated_at=first_message,
    )
    db.upsert_sessions([old], preserve_updated_at=True)
    db.upsert_sessions(
        [AgentSession(session_id=new_id, user_id="user-1", agent_id="agent-1", created_at=reset, updated_at=reset)],
        preserve_updated_at=True,
    )
    # The in-flight run lands its save on the old session in that same second.
    old.updated_at = reset
    db.upsert_sessions([old], preserve_updated_at=True)

    ran_on = {}

    async def fake_arun(text, **kwargs):
        ran_on["session_id"] = kwargs.get("session_id")
        return SimpleNamespace(
            status="COMPLETED", content="ok", session_id=kwargs.get("session_id"), reasoning_content=None
        )

    async def fake_aget_session(session_id=None):
        return None

    agent = SimpleNamespace(id="agent-1", name="Stub Agent", db=db, arun=fake_arun, aget_session=fake_aget_session)

    client, env_patch = _build_test_client(agent=agent)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async"),
        ):
            resp = client.post(
                "/messages",
                json={
                    "type": "message",
                    "id": "act-1",
                    "serviceUrl": "https://svc/",
                    "from": {"id": "29:u", "aadObjectId": "user-1"},
                    "conversation": {"id": "conv-1", "conversationType": "personal"},
                    "recipient": {"id": "28:bot"},
                    "text": "next message",
                },
            )
        assert resp.status_code == 200
    finally:
        env_patch.stop()

    assert ran_on["session_id"] == new_id


# === Post-run conversation-reference write ===


@pytest.mark.parametrize("has_session_methods", [True, False])
@pytest.mark.parametrize("unchanged", [True, False])
def test_conversation_ref_is_written_to_the_run_session_not_the_newest(has_session_methods, unchanged):
    """A concurrent message from the same user can make a newer session exist by
    the time this run finishes, so the two are not the same row."""
    from agno.session.agent import AgentSession

    session_data = {"existing": "kept"}
    if unchanged:
        session_data["msteams_conversation_ref"] = {
            "service_url": "https://svc/",
            "conversation_id": "conv-1",
            "bot_identity": {"id": "28:bot"},
        }
    run_session = AgentSession(session_id="teams:agent-1:user-1:OLD", user_id="user-1", session_data=session_data)
    newer_session = SimpleNamespace(session_id="teams:agent-1:user-1:NEW", session_data={})
    seen = {}

    async def fake_arun(text, **kwargs):
        return SimpleNamespace(
            status="COMPLETED", content="ok", session_id="teams:agent-1:user-1:OLD", reasoning_content=None
        )

    async def fake_aget_session(session_id=None):
        seen["requested"] = session_id
        return run_session if session_id == run_session.session_id else newer_session

    async def fake_asave_session(session):
        seen["saved"] = session

    fake_db = MagicMock(spec=BaseDb)
    # Only OLD exists when the run starts; NEW is created while it is in flight.
    fake_db.get_sessions.return_value = ([{"session_id": run_session.session_id, "created_at": 1}], 1)
    fake_db.get_session.side_effect = lambda session_id, **_: (
        run_session if session_id == run_session.session_id else newer_session
    )
    agent = SimpleNamespace(id="agent-1", name="Stub Agent", db=fake_db, arun=fake_arun)
    if has_session_methods:
        agent.aget_session = fake_aget_session
        agent.asave_session = fake_asave_session

    client, env_patch = _build_test_client(agent=agent)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async"),
        ):
            resp = client.post(
                "/messages",
                json={
                    "type": "message",
                    "id": "act-1",
                    "serviceUrl": "https://svc/",
                    "from": {"id": "29:u", "aadObjectId": "user-1"},
                    "conversation": {"id": "conv-1", "conversationType": "personal"},
                    "recipient": {"id": "28:bot"},
                    "text": "hello",
                    "channelId": "msteams",
                },
            )
        assert resp.status_code == 200
    finally:
        env_patch.stop()

    # Outcome first: the ref belongs on the run's session and nowhere else.
    # A latest-by-user re-read puts it on newer_session instead.
    assert run_session.session_data["msteams_conversation_ref"]["conversation_id"] == "conv-1"
    assert newer_session.session_data == {}
    # the merge must not drop keys that were already on the session
    assert run_session.session_data["existing"] == "kept"
    # and it got there by asking for that id, not by taking whatever was newest
    if has_session_methods:
        assert seen["requested"] == run_session.session_id
        assert seen.get("saved") is (None if unchanged else run_session)
        fake_db.upsert_session.assert_not_called()
    else:
        fake_db.get_session.assert_called_once_with(
            session_id=run_session.session_id, session_type=SessionType.AGENT, user_id="user-1"
        )
        if unchanged:
            fake_db.upsert_session.assert_not_called()
        else:
            fake_db.upsert_session.assert_called_once_with(run_session)


# === Operation ids ===


def test_operation_ids_include_entity_name_suffix():
    stub = SimpleNamespace(id="agent-1", name="Weather Bot", db=MagicMock(spec=BaseDb))
    router = APIRouter()
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app", "MICROSOFT_APP_PASSWORD": "pw", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        attach_routes(router, agent=stub)

    operation_ids = {route.operation_id for route in router.routes if hasattr(route, "operation_id")}
    assert "msteams_status_weather_bot" in operation_ids
    assert "msteams_webhook_weather_bot" in operation_ids


def test_operation_ids_fall_back_to_entity_type_when_name_missing():
    stub = SimpleNamespace(id="agent-1", name=None, db=MagicMock(spec=BaseDb))
    router = APIRouter()
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app", "MICROSOFT_APP_PASSWORD": "pw", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        attach_routes(router, agent=stub)

    operation_ids = {route.operation_id for route in router.routes if hasattr(route, "operation_id")}
    assert "msteams_status_agent" in operation_ids
    assert "msteams_webhook_agent" in operation_ids


@pytest.mark.parametrize(
    "mime,content",
    [("application/zip", b"zip"), ("application/pdf", b"%PDF-1.4")],
)
def test_attachment_notice_keeps_text_and_interface_cap(mime, content):
    from unittest.mock import AsyncMock

    import httpx

    from agno.os.interfaces.msteams import MSTeams
    from agno.run.agent import RunOutput

    entity = SimpleNamespace(
        id="agent", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="run", content="done"))
    )
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=content, headers={"Content-Type": mime})
        )
    )
    with (
        patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True),
        patch("httpx.AsyncClient", return_value=client),
        patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
        patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post,
    ):
        app = FastAPI()
        app.include_router(MSTeams(agent=entity, max_file_size=4).get_router())
        with TestClient(app) as webhook:
            response = webhook.post(
                "/msteams/messages",
                json={
                    "type": "message",
                    "text": "keep my text",
                    "serviceUrl": "https://svc",
                    "conversation": {"id": "c"},
                    "from": {"id": "u"},
                    "attachments": [{"name": "archive.zip", "contentUrl": "https://other/file"}],
                },
            )
    assert response.status_code == 200
    entity.arun.assert_awaited_once()
    assert entity.arun.call_args.args[0] == "keep my text"
    assert "files" not in entity.arun.call_args.kwargs
    assert [call.args[2]["text"] for call in post.await_args_list] == [
        "I couldn't read that file. Please attach a fresh copy from your device in this chat.",
        "done",
    ]


@pytest.mark.parametrize(
    "scope,text,attachment,mime,body,notice",
    [
        (
            "channel",
            "",
            {"contentType": "TeXt/HTML; charset=UTF-8", "content": '<ATTACHMENT ID="x" />'},
            None,
            None,
            True,
        ),
        (
            "groupChat",
            "Read this",
            {"contentType": "text/html", "content": '<attachment id="x"></attachment>'},
            None,
            None,
            True,
        ),
        ("channel", "Read this", {"contentType": "text/html", "content": "<p>Read this</p>"}, None, None, False),
        ("personal", "", {"contentType": "application/vnd.microsoft.teams.file.download.info"}, None, None, True),
        (
            "personal",
            "",
            {"name": "private.pdf", "contentUrl": "https://files.example/file"},
            "application/pdf",
            b"not a PDF",
            True,
        ),
        (
            "personal",
            "Read this",
            {"name": "private.txt", "contentUrl": "https://files.example/file"},
            "text/html",
            b"<html>Sign in</html>",
            True,
        ),
    ],
)
def test_media_notices_are_separate_from_prompt_and_answer(scope, text, attachment, mime, body, notice):
    from unittest.mock import AsyncMock

    import httpx

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(id="agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="run", content="done")))
    client, env = _build_test_client(agent=entity)
    try:
        with (
            patch(
                "httpx.AsyncClient",
                return_value=httpx.AsyncClient(
                    transport=httpx.MockTransport(
                        lambda request: httpx.Response(200, content=body, headers={"Content-Type": mime})
                    )
                ),
            ) as download_client,
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post,
        ):
            assert (
                client.post(
                    "/messages",
                    json={
                        "type": "message",
                        "text": text,
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "conversation": {"id": "c", "conversationType": scope},
                        "attachments": [attachment],
                    },
                ).status_code
                == 200
            )
        assert download_client.call_count == int(mime is not None)
        replies = []
        if notice:
            replies.append(
                "I couldn't read that file. Please attach a fresh copy from your device in this chat."
                if scope == "personal"
                else "I can't read files attached in channels or group chats. "
                "Please attach the file from your device in a private chat with me, or paste the text here."
            )
        if text:
            entity.arun.assert_awaited_once()
            assert entity.arun.call_args.args[0] == text
            assert "files" not in entity.arun.call_args.kwargs
            replies.append("done")
        else:
            entity.arun.assert_not_awaited()
        assert [call.args[2]["text"] for call in post.await_args_list] == replies
    finally:
        env.stop()


@pytest.mark.parametrize("name,file_type", [("report.pdf", None), (None, "PDF"), ("report", None)])
def test_personal_pdf_reaches_responses_input(name, file_type):
    import base64
    from unittest.mock import AsyncMock

    import httpx

    from agno.models.openai import OpenAIResponses
    from agno.run.agent import RunOutput

    pdf = b"%PDF-1.4\n"
    offsets = []
    for index, obj in enumerate(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>",
        ],
        1,
    ):
        offsets.append(len(pdf))
        pdf += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 4\n0000000000 65535 f \n"
    pdf += b"".join(f"{offset:010} 00000 n \n".encode() for offset in offsets)
    pdf += f"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()

    entity = SimpleNamespace(id="agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="run")))
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=pdf, headers={"Content-Type": "binary/octet-stream"})
    )
    client, env = _build_test_client(agent=entity)
    try:
        with (
            patch("httpx.AsyncClient", return_value=httpx.AsyncClient(transport=transport)),
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "Read this",
                    "serviceUrl": "https://svc",
                    "from": {"id": "u"},
                    "conversation": {"id": "c", "conversationType": "personal"},
                    "attachments": [
                        {
                            "name": name,
                            "contentType": "application/vnd.microsoft.teams.file.download.info",
                            "content": {"downloadUrl": "https://files.example/report", "fileType": file_type},
                        }
                    ],
                },
            )
    finally:
        env.stop()
    assert response.status_code == 200
    entity.arun.assert_awaited_once()
    (file,) = entity.arun.call_args.kwargs["files"]
    assert (file.content, file.mime_type, file.filename) == (
        pdf,
        "application/pdf",
        "report.pdf" if name == "report.pdf" else "document.pdf",
    )
    block = OpenAIResponses._format_file_for_input(file)
    assert block["type"] == "input_file"
    assert block["filename"] == file.filename
    mime, data = block["file_data"].split(",", 1)
    assert mime == "data:application/pdf;base64"
    assert base64.b64decode(data) == pdf


@pytest.mark.parametrize(
    "text,expected",
    [
        ("<at>Other</at> /new", "@Other /new"),
        ("Display /new", "Display /new"),
        ("<at>Bot</at> /new please", "/new please"),
    ],
)
def test_non_commands_keep_mentions_and_reach_agent(text, expected):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(
        id="agent", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="run", content="hello"))
    )
    client, env = _build_test_client(agent=entity)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock),
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": text,
                    "serviceUrl": "https://svc",
                    "from": {"id": "u"},
                    "conversation": {"id": "c", "conversationType": "groupChat"},
                    "recipient": {"id": "bot", "name": "Display"},
                    "entities": [
                        {"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": "bot"}},
                        {"type": "mention", "text": "<at>Other</at>", "mentioned": {"id": "other"}},
                    ],
                },
            )
        assert response.status_code == 200
        entity.arun.assert_awaited_once()
        assert entity.arun.call_args.args[0] == expected
    finally:
        env.stop()


@pytest.mark.parametrize("scope", ["personal", "groupChat", "channel"])
@pytest.mark.parametrize(
    "bot_text,bot_entity_text,human_name",
    [
        ("<AT>Agno&nbsp;Bot</AT>", "<at>Agno Bot</at>", "Other"),
        ("<at>Agno\u00a0  Bot</at>", "<at>Agno Bot</at>", "Other"),
        ("<at>Agno</at><at>Bot</at>", "<at>Agno</at><at>Bot</at>", "Agno Bot"),
    ],
)
def test_prompt_strips_only_verified_bot_mention(scope, bot_text, bot_entity_text, human_name):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(id="agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="run")))
    client, env = _build_test_client(agent=entity)
    try:
        with patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock):
            assert (
                client.post(
                    "/messages",
                    json={
                        "type": "message",
                        "text": f"{bot_text} please ask <at>{human_name}</at>",
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "recipient": {"id": "bot"},
                        "conversation": {"id": "c", "conversationType": scope},
                        "entities": [
                            {"type": "mention", "text": f"<at>{human_name}</at>", "mentioned": {"id": "human"}},
                            {"type": "mention", "text": bot_entity_text, "mentioned": {"id": "bot"}},
                        ],
                    },
                ).status_code
                == 200
            )
        entity.arun.assert_awaited_once()
        assert entity.arun.call_args.args[0] == f"please ask @{human_name}"
    finally:
        env.stop()


@pytest.mark.parametrize("multipart", [False, True])
def test_reply_tags_only_people_from_the_inbound_activity(multipart):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    prefix = "a" * 39996 + " " if multipart else "Hi "
    reply = prefix + "@Ann Lee and @Sender. Not @Annex, x@Ann, @Bot, @Unknown, @Pat, or @<b>Bad</b>."
    code = "`@Ann`\n```text\n@Ann Lee\n```\n~~~\n@Sender\n~~~"
    entity = SimpleNamespace(
        id="agent",
        name="Agent",
        db=None,
        arun=AsyncMock(return_value=RunOutput(run_id="run", content=f"{reply}\n{code}", reasoning_content="@Ann Lee")),
    )
    client, env = _build_test_client(agent=entity)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post,
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "<at>Bot</at> say hi to <at>Ann Lee</at>",
                    "serviceUrl": "https://svc",
                    "from": {"id": "sender", "name": "Sender"},
                    "conversation": {"id": "c", "conversationType": "channel"},
                    "recipient": {"id": "bot", "name": "Bot"},
                    "entities": [
                        {"type": "mention", "text": f"<at>{name}</at>", "mentioned": {"id": person, "name": name}}
                        for person, name in [
                            ("bot", "Bot"),
                            ("ann", "Ann"),
                            ("ann-lee", "Ann Lee"),
                            ("pat-one", "Pat"),
                            ("pat-two", "Pat"),
                            ("bad", "<b>Bad</b>"),
                        ]
                    ],
                },
            )
        assert response.status_code == 200
        entity.arun.assert_awaited_once()
        assert entity.arun.call_args.args[0] == "say hi to @Ann Lee"
        payloads = [call.args[2] for call in post.await_args_list]
        assert len(payloads) == (2 if multipart else 1)
        assert all(len(payload["text"].encode("utf-16-le")) <= 80_000 for payload in payloads)
        if multipart:
            assert "entities" not in payloads[0]
            assert payloads[0]["text"] == prefix
        payload = payloads[-1]
        actual = "".join(part["text"] for part in payloads).splitlines()[0].rstrip()
        assert actual == reply.replace("@Ann Lee", "<at>Ann Lee</at>").replace("@Sender", "<at>Sender</at>")
        assert "`@Ann`" in payload["text"]
        assert "```text\n@Ann Lee\n```" in payload["text"]
        assert "~~~\n@Sender\n~~~" in payload["text"]
        assert payload["entities"] == [
            {"type": "mention", "text": "<at>Ann Lee</at>", "mentioned": {"id": "ann-lee", "name": "Ann Lee"}},
            {"type": "mention", "text": "<at>Sender</at>", "mentioned": {"id": "sender", "name": "Sender"}},
        ]
    finally:
        env.stop()


@pytest.mark.parametrize(
    "text,attachments,expected_reply",
    [
        ("<at>Bot</at>", [], "Hi! How can I help?"),
        ("<at>Bot</at>", [{"contentType": "text/html", "content": "<div>Bot</div>"}], "Hi! How can I help?"),
        ("<at>Bot</at>", [{"contentType": "text/html", "contentUrl": "https://svc/copy"}], "Hi! How can I help?"),
        ("<at>Bot</at>", [{"contentType": "image/png", "contentUrl": "https://svc/image"}], "hello"),
        ("<at>Bot</at>", [{"name": "report.pdf", "contentUrl": "https://svc/file"}], "hello"),
        (
            "<at>Bot</at>",
            [{"contentType": "application/vnd.microsoft.card.adaptive"}],
            "Sorry, that message type isn't supported yet.",
        ),
        ("  ", [], "Sorry, that message type isn't supported yet."),
        ("", [{"contentType": "text/html"}], "Sorry, that message type isn't supported yet."),
    ],
    ids=["mention-only", "html-copy", "html-copy-url", "with-image", "with-file", "with-card", "blank", "unsupported"],
)
def test_mention_only_and_empty_messages(text, attachments, expected_reply):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(
        id="agent", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(run_id="run", content="hello"))
    )
    client, env = _build_test_client(agent=entity)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
            patch(
                "agno.os.interfaces.msteams.helpers._download_attachment",
                side_effect=lambda url, *args, **kwargs: (
                    (b"%PDF-1.4", "application/pdf") if url.endswith("/file") else (b"image", "image/png")
                ),
            ),
        ):
            assert (
                client.post(
                    "/messages",
                    json={
                        "type": "message",
                        "text": text,
                        "attachments": attachments,
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "conversation": {"id": "c", "conversationType": "channel"},
                        "recipient": {"id": "bot", "name": "Display"},
                        "entities": [{"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": "bot"}}],
                    },
                ).status_code
                == 200
            )
        if expected_reply == "hello":
            entity.arun.assert_awaited_once()
            assert entity.arun.call_args.args[0] == ""
            if attachments[0].get("name"):
                assert entity.arun.call_args.kwargs["files"][0].content == b"%PDF-1.4"
            else:
                assert entity.arun.call_args.kwargs["images"][0].content == b"image"
        else:
            entity.arun.assert_not_called()
        send.assert_awaited_once()
        assert send.call_args.args[2] == expected_reply
    finally:
        env.stop()


@pytest.mark.parametrize("kind", ["agent", "team", "workflow"])
@pytest.mark.parametrize("cancelled", [False, True])
def test_noncompleted_run_sends_only_safe_notice(kind, cancelled, caplog):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus
    from agno.run.team import TeamRunOutput
    from agno.run.workflow import WorkflowRunOutput

    output_cls = {"agent": RunOutput, "team": TeamRunOutput, "workflow": WorkflowRunOutput}[kind]
    response = output_cls(
        run_id="private-run-id",
        status=RunStatus.cancelled if cancelled else RunStatus.paused,
        content="partial content",
    )
    if kind != "workflow":
        response.reasoning_content = "private reasoning"
    entity = SimpleNamespace(id="entity-1", name="Stub", db=None, arun=AsyncMock(return_value=response))
    client, env_patch = _build_test_client(**{kind: entity}, show_reasoning=True)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            assert (
                client.post(
                    "/messages",
                    json={
                        "type": "message",
                        "text": "hello",
                        "serviceUrl": "https://svc/",
                        "from": {"id": "user"},
                        "conversation": {"id": "personal", "conversationType": "personal"},
                    },
                ).status_code
                == 200
            )
        assert send.await_count == 1
        expected = (
            "Sorry, there was an error processing your message. Please try again later."
            if cancelled
            else "This request needs an approval step, which isn't available in Microsoft Teams yet."
        )
        assert send.call_args.args[2] == expected
        for private in ("private-run-id", "partial content", "private reasoning"):
            assert private not in caplog.text
            assert private not in str(send.call_args_list)
    finally:
        env_patch.stop()


@pytest.mark.parametrize("kind", ["personal", "groupChat", "channel"])
@pytest.mark.parametrize("reset_text", ["/new", "<at>Bot</at> /new", "  <at>Bot</at> \n /NeW  "])
def test_conversation_scoped_reset_and_reference(tmp_path, kind, reset_text):
    from unittest.mock import AsyncMock

    db = SqliteDb(db_file=str(tmp_path / "scope.db"))
    seen = []
    seen_text = []
    read_session = db.get_session
    write_session = db.upsert_session

    async def arun(text, **kwargs):
        sid, sender = kwargs["session_id"], kwargs["user_id"]
        seen.append((sid, sender))
        seen_text.append(text)
        existing = read_session(session_id=sid, session_type=SessionType.AGENT)
        if existing is None:
            write_session(AgentSession(session_id=sid, agent_id="agent-1", user_id=sender, session_data={"kept": True}))
        return SimpleNamespace(status="COMPLETED", content="ok", session_id=sid, reasoning_content=None)

    async def get_session(session_id):
        return db.get_session(session_id=session_id, session_type=SessionType.AGENT)

    async def save_session(session):
        db.upsert_session(session)

    agent = SimpleNamespace(
        id="agent-1", name="Stub", db=db, arun=arun, aget_session=get_session, asave_session=save_session
    )
    client, env_patch = _build_test_client(agent=agent)
    activity = {
        "type": "message",
        "id": "act",
        "serviceUrl": "https://svc/",
        "from": {"id": "user-1"},
        "recipient": {"id": "bot", "name": "Display"},
        "entities": [
            {"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": "bot"}},
            {"type": "mention", "text": "<at>Other</at>", "mentioned": {"id": "other"}},
        ],
        "text": "<at>Bot</at> hello <at>Other</at>",
    }
    own_conv = "thread;messageid=root" if kind == "channel" else kind
    other_conv = "thread;messageid=other" if kind == "channel" else "other"
    own_scope = f"msteams:agent-1:{own_conv}"
    other_scope = f"msteams:agent-1:{other_conv}"
    other_sender = "user-1" if kind == "personal" else "user-2"
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
            patch.object(db, "get_session", wraps=read_session) as lookup,
            patch.object(db, "get_sessions", wraps=db.get_sessions) as page,
            patch.object(db, "upsert_session", wraps=write_session) as write,
        ):
            for index, (conv, sender) in enumerate(
                [(own_conv, "user-1"), (other_conv, "user-1"), (own_conv, other_sender)]
            ):
                activity.update(id=f"message-{index}", conversation={"id": conv, "conversationType": kind})
                activity["from"] = {"id": sender}
                assert client.post("/messages", json=activity).status_code == 200
            assert seen == [(own_scope, "user-1"), (other_scope, "user-1"), (own_scope, other_sender)]
            assert seen_text == ["hello @Other"] * 3
            activity.update(id="reset", text=reset_text)
            assert client.post("/messages", json=activity).status_code == 200
            assert len(seen) == 3, "A reset command must not invoke the entity"
            assert send.await_args.args[2] == (
                "Start a new thread to begin a fresh conversation."
                if kind == "channel"
                else "New conversation started!"
            )
            for index, sender in enumerate(["user-1", other_sender]):
                activity.update(id=f"after-reset-{index}", text="after reset")
                activity["from"] = {"id": sender}
                assert client.post("/messages", json=activity).status_code == 200
            active_scope = seen[-1][0]
            assert seen[-2:] == [(active_scope, "user-1"), (active_scope, other_sender)]
            if kind == "channel":
                assert active_scope == own_scope
                lookup.assert_not_called()
                page.assert_not_called()
                write.assert_not_called()
            else:
                assert active_scope.removeprefix(own_scope + ":").isalnum()
                assert active_scope.startswith(own_scope + ":")
                assert len(active_scope.removeprefix(own_scope + ":")) == 17
                if kind == "groupChat":
                    page.assert_not_called()
                    assert [call.kwargs["session_id"] for call in lookup.call_args_list] == [
                        own_scope,
                        other_scope,
                        own_scope,
                        own_scope,
                        own_scope,
                        own_scope,
                    ]
                    assert all("user_id" not in call.kwargs for call in lookup.call_args_list)
                else:
                    assert all(call.kwargs["user_id"] == "user-1" for call in page.call_args_list)
            activity.update(id="other-conversation", conversation={"id": other_conv, "conversationType": kind})
            assert client.post("/messages", json=activity).status_code == 200
            assert seen[-1] == (other_scope, other_sender)
        rows, _ = db.get_sessions(session_type=SessionType.AGENT, deserialize=False)
        assert {row["session_id"] for row in rows} == {own_scope, other_scope, active_scope}
        session = read_session(session_id=own_scope, session_type=SessionType.AGENT)
        assert session.user_id == "user-1"
        assert session.session_data["kept"] is True
        assert ("msteams_conversation_ref" in session.session_data) == (kind == "personal")
        if kind == "groupChat":
            assert session.session_data["msteams_active_session"] == active_scope
    finally:
        env_patch.stop()
