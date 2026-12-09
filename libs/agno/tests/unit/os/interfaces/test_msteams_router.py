from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from agno.db.base import BaseDb, SessionType
from agno.db.sqlite import SqliteDb
from agno.os.interfaces.msteams.router import (
    _SESSION_DISPATCH,
    _format_reasoning,
    _resolve_session_config,
    attach_routes,
)
from agno.session.agent import AgentSession


@pytest.mark.parametrize("text", ["hello", "/new"])
def test_sync_session_db_calls_run_off_event_loop(text):
    import threading
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    loop_threads = []
    db_threads = []
    db = MagicMock(spec=BaseDb)

    def get_sessions(**kwargs):
        db_threads.append(threading.get_ident())
        return [], 0

    def upsert_session(session):
        db_threads.append(threading.get_ident())
        return session

    async def typing(*args, **kwargs):
        loop_threads.append(threading.get_ident())

    db.get_sessions.side_effect = get_sessions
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
                    "conversation": {"id": "c", "conversationType": "groupChat"},
                    "recipient": {"id": "bot"},
                    "entities": [{"type": "mention", "mentioned": {"id": "bot"}}],
                },
            )
        assert response.status_code == 200
        assert len(db_threads) == 1
        assert len(loop_threads) == 1
        assert db_threads[0] != loop_threads[0]
        if text == "/new":
            db.upsert_session.assert_called_once()
            agent.arun.assert_not_called()
        else:
            db.get_sessions.assert_called_once()
            agent.arun.assert_awaited_once()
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
                    "conversation": {"id": "c", "conversationType": "personal"},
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
        ("different", {"id": "c", "conversationType": "personal"}, "processing", 2),
        ("same", {"id": "other", "conversationType": "personal"}, "processing", 2),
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
        "conversation": {"id": "c", "conversationType": "personal"},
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
        "conversation": {"id": "c", "conversationType": "personal"},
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
    scope = "msteams:agent:personal:user"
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


def _build_test_client(agent=None, team=None, workflow=None, *, authorize_senders=False, **options):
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
    attach_routes(router, agent=agent, team=team, workflow=workflow, authorize_senders=authorize_senders, **options)
    app = FastAPI()
    app.include_router(router)
    return TestClient(app), env_patch


@pytest.mark.asyncio
@pytest.mark.parametrize("text,reply", [("/new", "Session reset"), ("", "isn't supported")])
async def test_inflight_typing_ends_with_early_reply(text, reply):
    import asyncio
    import json
    from unittest.mock import AsyncMock

    import httpx

    posts = []
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def handle(request):
        activity = json.loads(request.content)
        posts.append(activity)
        if activity["type"] == "typing":
            started.set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                cancelled.set()
                raise
        if activity["type"] == "message":
            await asyncio.wait_for(started.wait(), timeout=1)
        return httpx.Response(200)

    agent = SimpleNamespace(id="agent", db=None, arun=AsyncMock())
    mounted, env = _build_test_client(agent=agent)
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(handle)
    try:
        async with async_client(transport=httpx.ASGITransport(app=mounted.app), base_url="http://test") as inbound:
            with patch("httpx.AsyncClient", side_effect=lambda **kwargs: async_client(transport=transport, **kwargs)):
                response = await inbound.post(
                    "/messages",
                    json={
                        "type": "message",
                        "text": text,
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "conversation": {"id": "c", "conversationType": "personal"},
                    },
                )
        assert response.status_code == 200
        assert started.is_set() and cancelled.is_set()
        assert [post["type"] for post in posts].count("typing") == 1
        messages = [post["text"] for post in posts if post["type"] == "message"]
        assert len(messages) == 1 and reply in messages[0]
        agent.arun.assert_not_awaited()
    finally:
        env.stop()


@pytest.mark.asyncio
async def test_run_does_not_wait_for_typing_and_typing_repeats():
    import asyncio

    import httpx

    from agno.run.agent import RunOutput

    events = []
    real_sleep = asyncio.sleep

    async def sleep(delay):
        events.append(delay)
        await real_sleep(0)

    async def typing(*args, **kwargs):
        events.append("typing")
        await real_sleep(0)

    async def run(*args, **kwargs):
        events.append("run")
        for _ in range(3):
            await real_sleep(0)
        return RunOutput(run_id="run", content="ok")

    agent = SimpleNamespace(id="agent", db=None, arun=run)
    mounted, env = _build_test_client(agent=agent)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=mounted.app), base_url="http://test") as inbound:
            with (
                patch("asyncio.sleep", side_effect=sleep),
                patch("agno.os.interfaces.msteams.router.typing_indicator_async", side_effect=typing),
                patch("agno.os.interfaces.msteams.router.send_teams_message_async"),
            ):
                response = await inbound.post(
                    "/messages",
                    json={
                        "type": "message",
                        "text": "hello",
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "conversation": {"id": "c", "conversationType": "personal"},
                    },
                )
        assert response.status_code == 200
        assert events == ["run", "typing", 15, "typing"]
    finally:
        env.stop()


@pytest.mark.parametrize(
    "header, show_png",
    [
        pytest.param(None, False, id="insecure-url"),
        pytest.param((8, 0, 0, 0, 0), True, id="valid-png"),
        pytest.param((0, 0, 0, 0, 0), False, id="zero-bit-depth"),
        pytest.param((4, 2, 0, 0, 0), False, id="illegal-depth-for-colour-type"),
        pytest.param((8, 1, 0, 0, 0), False, id="unknown-colour-type"),
        pytest.param((8, 0, 1, 0, 0), False, id="unknown-compression"),
        pytest.param((8, 0, 0, 1, 0), False, id="unknown-filter"),
        pytest.param((8, 0, 0, 0, 2), False, id="unknown-interlace"),
    ],
)
def test_image_reply_excludes_workflow_inputs_and_reports_skips(header, show_png):
    from base64 import b64encode
    from struct import pack
    from unittest.mock import AsyncMock
    from zlib import compress, crc32

    from agno.media import Image
    from agno.run.workflow import WorkflowRunOutput

    def chunk(kind, data):
        return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))

    png = None
    if header is None:
        generated = Image(url="http://example.test/skip.png")
    else:
        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", pack(">IIBBBBB", 1, 1, *header))
            + chunk(b"IDAT", compress(b"\0\0"))
            + chunk(b"IEND", b"")
        )
        generated = Image(content=png)

    async def run(text, images, **kwargs):
        return WorkflowRunOutput(
            content="Keep my text",
            images=[*images, Image(url="https://example.test/result.png"), generated],
        )

    workflow = SimpleNamespace(id="workflow", name="Workflow", db=None, arun=run)
    client, env = _build_test_client(workflow=workflow)
    inbound = Image(url="https://example.test/input.png")
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
            patch(
                "agno.os.interfaces.msteams.router.download_attachments_async", return_value=({"images": [inbound]}, [])
            ),
            patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post,
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "hello",
                    "serviceUrl": "https://svc",
                    "from": {"id": "u"},
                    "conversation": {"id": "c", "conversationType": "personal"},
                },
            )
        assert response.status_code == 200
        post.assert_awaited_once()
        payload = post.await_args.args[2]
        expected_urls = ["https://example.test/result.png"]
        expected_text = "Keep my text"
        if show_png:
            expected_urls.append("data:image/png;base64," + b64encode(png).decode("ascii"))
        else:
            expected_text += "\n\n[Some images could not be shown]"
        assert payload["text"] == expected_text
        assert [att["contentUrl"] for att in payload["attachments"]] == expected_urls
    finally:
        env.stop()


def test_image_reply_never_opens_remote_result_filepath():
    from pathlib import Path
    from unittest.mock import AsyncMock, PropertyMock

    from agno.agent.remote import RemoteAgent
    from agno.media import Image
    from agno.run.agent import RunOutput

    agent = RemoteAgent(base_url="https://example.test", agent_id="agent")
    with (
        patch.object(RemoteAgent, "name", new_callable=PropertyMock, return_value="Remote"),
        patch.object(RemoteAgent, "db", new_callable=PropertyMock, return_value=None),
    ):
        client, env = _build_test_client(agent=agent)
    output = RunOutput(content="Original", images=[Image(filepath="must-not-open.png")])
    try:
        with (
            patch.object(agent, "arun", new_callable=AsyncMock, return_value=output),
            patch.object(
                Path, "open", autospec=True, side_effect=AssertionError("remote path was opened")
            ) as path_open,
            patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
            patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post,
        ):
            response = client.post(
                "/messages",
                json={
                    "type": "message",
                    "text": "hello",
                    "serviceUrl": "https://svc",
                    "from": {"id": "u"},
                    "conversation": {"id": "c", "conversationType": "personal"},
                },
            )
        assert response.status_code == 200
        assert not any(call.args[0].name == "must-not-open.png" for call in path_open.call_args_list)
        post.assert_awaited_once()
        payload = post.await_args.args[2]
        assert payload["text"] == "Original\n\n[Some images could not be shown]"
        assert not payload.get("attachments")
    finally:
        env.stop()


def _sender_activity(activity_id="msg", sender_id="u", chat="personal", **fields):
    return {
        "type": "message",
        "id": activity_id,
        "text": "hello",
        "serviceUrl": "https://svc",
        "from": {"id": sender_id},
        "recipient": {"id": "28:test-bot"},
        "conversation": {"id": "c", "conversationType": chat},
        "channelId": "msteams",
        "channelData": {"tenant": {"id": "tenant"}},
        **fields,
    }


def test_streamed_run_uses_sender_authorization_and_delivers_generated_image():
    from unittest.mock import AsyncMock

    from agno.agent import Agent
    from agno.media import Image
    from agno.run.agent import RunContentEvent, RunOutput
    from agno.run.authorization import current_authorization

    agent = Agent(id="agent", telemetry=False)
    client, env = _build_test_client(agent=agent, authorize_senders=True, tenant_id="tenant")
    client.app.state.authorization_enabled = True
    client.app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=True))
    member = {"id": "u", "tenantId": "tenant", "aadObjectId": "object", "userRole": "user"}
    output_image = Image(url="https://example.com/generated.png")

    async def arun(*args, **kwargs):
        assert kwargs["stream"] is True
        assert current_authorization().context.principal_id == "tenant:object"
        yield RunContentEvent(content="answer")
        assert current_authorization().context.principal_id == "tenant:object"
        yield RunOutput(content="answer", images=[output_image])

    async def send_image(*args, **kwargs):
        assert current_authorization() is None

    try:
        with (
            patch.object(agent, "arun", new=arun),
            patch("agno.os.interfaces.msteams.router.get_member_async", return_value=member),
            patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", side_effect=send_image) as send,
            patch("agno.os.interfaces.msteams.stream._post_activity", return_value={"id": "stream"}) as stream_post,
        ):
            assert client.post("/messages", json=_sender_activity()).status_code == 200
        final_message = stream_post.call_args.args[2]
        assert final_message["text"] == "answer" and final_message["entities"][0]["streamType"] == "final"
        send.assert_awaited_once()
        assert send.await_args.args[2] is None
        assert send.await_args.kwargs["attachments"][0]["contentUrl"] == output_image.url
    finally:
        env.stop()


@pytest.mark.parametrize(
    "mode",
    [
        "allow",
        "deny",
        "directory-only",
        "neither",
        "lookup",
        "reserved",
        "mapped",
        "revoked",
        "fallback",
        "fail-open",
        "fail-closed",
        "guest",
        "other-tenant",
        "missing-role",
    ],
)
def test_checked_sender_admission(mode, caplog):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput
    from agno.run.authorization import current_authorization

    oid = "object"
    principal = "private-sentinel@example.com"
    authorities = []
    account = {"id": "u", "tenantId": "tenant", "aadObjectId": oid, "userRole": "user", "userPrincipalName": principal}
    if mode == "other-tenant":
        account["tenantId"] = "external"
    if mode == "guest":
        account["userRole"] = "guest"
    if mode == "missing-role":
        account.pop("userRole")
    guest = mode in {"guest", "other-tenant", "missing-role"}
    directory = mode not in {"allow", "deny", "neither", "revoked", "fallback"}
    denied = mode == "deny"
    has_role = mode in {"revoked", "fallback"}
    disabled = False
    users = SimpleNamespace(
        aget=AsyncMock(return_value=None),
        aset_disabled=AsyncMock(),
        aupsert=AsyncMock(return_value={"disabled": True}),
        aprovision_from_claims=AsyncMock(return_value=({}, True)),
        ais_disabled=AsyncMock(side_effect=lambda _: disabled),
    )
    if mode.startswith("fail-"):
        users.aget.side_effect = RuntimeError("private-error")

    async def decide(ctx, scopes):
        assert ctx.resource_id == "agent" and ctx.action == "run" and scopes == ["agents:run"]
        return not denied and (mode not in {"revoked", "fallback"} or has_role or ctx.roles == ["member"])

    async def run(*args, **kwargs):
        authorities.append(current_authorization())
        return RunOutput(content="ok")

    async def send_reply(service_url, conversation_id, message, *args, **kwargs):
        if message == "ok":
            assert current_authorization() is None, "Sender authority must end before Teams reply delivery"

    agent = SimpleNamespace(id="agent", db=None, arun=AsyncMock(side_effect=run))
    options = {"resolve_user_identity": True, "tenant_id": "tenant"}
    if mode == "fallback":
        options["default_role"] = "member"
    if mode in {"mapped", "reserved"}:
        options["users"] = {"tenant:object": "__scheduler__" if mode == "reserved" else principal}
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True):
        router = attach_routes(APIRouter(), agent=agent, **options)
        app = FastAPI()
        app.include_router(router)
        app.state.authorization_enabled = mode in {"allow", "deny", "revoked", "fallback"}
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=decide)
        if directory:
            app.state.user_store = users
            app.state.user_auto_provision = True
        app.state.user_directory_fail_closed = mode == "fail-closed"
        app.state.role_store = SimpleNamespace(
            aroles_of=AsyncMock(side_effect=lambda _: ["operator"] if has_role else [])
        )
        with (
            TestClient(app) as client,
            patch(
                "agno.os.interfaces.msteams.router.get_member_async", return_value=None if mode == "lookup" else account
            ) as lookup,
            patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", side_effect=send_reply) as send,
        ):
            assert client.post("/messages", json=_sender_activity()).status_code == 200
            refused = mode in {"deny", "lookup", "reserved", "fail-closed"} or guest
            assert agent.arun.await_count == int(not refused)
            if not refused:
                assert send.await_args.args[2] == "ok"
                assert agent.arun.await_args.kwargs["user_id"] == principal
                if app.state.authorization_enabled:
                    assert authorities[-1].context.principal_id == principal
                else:
                    assert authorities[-1] is None
            assert send.await_count == int(mode != "reserved")
            if mode == "lookup":
                assert send.await_args.args[2] == "Teams could not be reached to check your account. Please try again."
            if mode in {"revoked", "fallback", "mapped"} or guest:
                has_role = False
                disabled = mode == "mapped"
                if guest:
                    users.aget.return_value = {"disabled": False}
                assert client.post("/messages", json=_sender_activity("next")).status_code == 200
                assert agent.arun.await_count == {"revoked": 1, "fallback": 2, "mapped": 1}.get(mode, 1)
                if guest:
                    assert agent.arun.await_args.kwargs["user_id"] == f"{account['tenantId']}:object"
                    users.aset_disabled.assert_awaited_once()
                    users.aprovision_from_claims.assert_not_awaited()
            lookup.assert_awaited_once()
    if mode in {"mapped", "reserved", "lookup"}:
        users.aget.assert_not_awaited()
        users.aprovision_from_claims.assert_not_awaited()
    assert current_authorization() is None
    assert principal[:12] not in caplog.text and "private-error" not in caplog.text


@pytest.mark.parametrize("registered", [False, True])
def test_checked_sender_group_refusal_is_private_and_deduplicated(registered):
    from unittest.mock import AsyncMock

    db = MagicMock(spec=BaseDb)
    db.get_sessions.return_value = [
        {
            "session_id": "other",
            "session_data": {
                "msteams_conversation_ref": {
                    "service_url": "https://svc",
                    "conversation_id": "wrong-person",
                    "bot_identity": {"id": "28:test-bot"},
                    "recipient": {"tenant_id": "tenant", "aad_object_id": "another-object"},
                }
            },
        },
        {
            "session_id": "match",
            "session_data": {
                "msteams_conversation_ref": {
                    "service_url": "https://svc",
                    "conversation_id": "right-person",
                    "bot_identity": {"id": "28:test-bot"},
                    "recipient": {"tenant_id": "tenant", "aad_object_id": "object"},
                }
            },
        }
        if registered
        else {},
    ]
    agent = SimpleNamespace(id="agent", db=db, arun=AsyncMock())
    from agno.os.interfaces.msteams.helpers import MSTeamsConfig

    cfg = MSTeamsConfig(app_id="test-bot", app_password="synthetic", tenant_id="tenant")
    app = FastAPI()
    app.state.user_store = SimpleNamespace(ais_disabled=AsyncMock(return_value=True))
    app.include_router(attach_routes(APIRouter(), agent=agent, config=cfg, users={"tenant:object": "shared"}))
    with (
        TestClient(app) as client,
        patch("agno.os.interfaces.msteams.router.validate_bot_framework_jwt", return_value={}),
        patch(
            "agno.os.interfaces.msteams.router.get_member_async",
            return_value={"id": "u", "tenantId": "tenant", "objectId": "object"},
        ),
        patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
        patch("agno.os.interfaces.msteams.router.send_teams_message_async") as send,
    ):
        activity = _sender_activity(
            chat="groupChat", entities=[{"type": "mention", "mentioned": {"id": "28:test-bot"}, "text": "<at>Bot</at>"}]
        )
        assert client.post("/messages", json=activity).status_code == 200
        assert client.post("/messages", json=activity).json()["status"] == "duplicate"
    send.assert_awaited_once()
    assert send.await_args.args[1] == ("right-person" if registered else "c")
    assert ("disabled" if registered else "Check your private chat") in send.await_args.args[2]
    agent.arun.assert_not_awaited()


def test_checked_sender_private_refusal_saves_created_ref_only_after_send(tmp_path):
    from unittest.mock import AsyncMock

    from agno.os.interfaces.msteams.helpers import MSTeamsConfig

    db = SqliteDb(db_file=str(tmp_path / "refusal.db"))
    identity = {"tenant_id": "tenant", "aad_object_id": "object"}
    address = {**identity, "service_url": "https://svc", "bot_identity": {"id": "28:test-bot"}}
    db.upsert_session(
        AgentSession(
            session_id="session", agent_id="agent", user_id="shared", session_data={"msteams_address": address}
        )
    )
    agent = SimpleNamespace(id="agent", db=db, arun=AsyncMock())
    cfg = MSTeamsConfig(app_id="test-bot", app_password="synthetic", tenant_id="tenant")
    app = FastAPI()
    app.state.user_store = SimpleNamespace(ais_disabled=AsyncMock(return_value=True))
    app.include_router(attach_routes(APIRouter(), agent=agent, config=cfg, users={"tenant:object": "shared"}))
    with (
        TestClient(app) as client,
        patch("agno.os.interfaces.msteams.router.validate_bot_framework_jwt", return_value={}),
        patch(
            "agno.os.interfaces.msteams.router.get_member_async",
            return_value={"id": "u", "tenantId": "tenant", "objectId": "object"},
        ),
        patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
        patch(
            "agno.os.interfaces.msteams.router.create_conversation_async", return_value=("new-private", "https://svc")
        ) as create,
        patch(
            "agno.os.interfaces.msteams.router.send_teams_message_async",
            side_effect=[RuntimeError("rejected"), None, None, None],
        ) as send,
    ):
        activity = _sender_activity(
            chat="groupChat", entities=[{"type": "mention", "mentioned": {"id": "28:test-bot"}}]
        )
        for n in range(3):
            assert client.post("/messages", json={**activity, "id": str(n)}).status_code == 200
            data = db.get_session("session", SessionType.AGENT).session_data
            assert ("msteams_conversation_ref" in data) == (n > 0)
    assert data["msteams_conversation_ref"]["recipient"] == identity
    assert create.await_count == 2
    assert [call.args[1] for call in send.await_args_list] == ["new-private", "c", "new-private", "new-private"]


@pytest.mark.parametrize("checked", [False, True])
def test_sender_identity_stays_consistent_across_reset_and_saved_ref(checked, tmp_path):
    from unittest.mock import AsyncMock

    from agno.os.interfaces.msteams import MSTeams
    from agno.run.agent import RunOutput

    db = SqliteDb(db_file=str(tmp_path / "identity.db"))
    agent = SimpleNamespace(id="agent", db=db)

    async def run(text, *, session_id, user_id, stream):
        db.upsert_session(AgentSession(session_id=session_id, user_id=user_id, agent_id="agent"))
        return RunOutput(session_id=session_id, content="ok")

    agent.arun = AsyncMock(side_effect=run)
    agent.aget_session = AsyncMock(side_effect=lambda session_id: db.get_session(session_id, SessionType.AGENT))
    agent.asave_session = AsyncMock(side_effect=db.upsert_session)
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True):
        interface = MSTeams(agent=agent, tenant_id="tenant", authorize_senders=checked)
        app = FastAPI()
        app.include_router(interface.get_router())
        with (
            TestClient(app) as client,
            patch(
                "agno.os.interfaces.msteams.router.get_member_async",
                return_value={"id": "u", "tenantId": "tenant", "objectId": "oid", "userRole": "user"},
            ) as lookup,
            patch("agno.os.interfaces.msteams.router.typing_indicator_async"),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async"),
        ):
            for i, text in enumerate(["before", "/new", "after"]):
                request = _sender_activity(str(i), text=text, **{"from": {"id": "u", "aadObjectId": "oid"}})
                assert client.post("/msteams/messages", json=request).status_code == 200
            assert lookup.await_count == int(checked)
    before, after = (call.kwargs for call in agent.arun.await_args_list)
    principal = "tenant:oid" if checked else "oid"
    assert before["user_id"] == after["user_id"] == principal
    assert before["session_id"] == f"msteams:agent:c:{principal}"
    assert after["session_id"].startswith(before["session_id"] + ":")
    stored = db.get_session(after["session_id"], SessionType.AGENT, user_id=principal)
    assert stored.session_data["msteams_conversation_ref"]["recipient"] == (
        {"tenant_id": "tenant", "aad_object_id": "oid"} if checked else None
    )
    assert ("msteams_address" in stored.session_data) == checked


@pytest.mark.parametrize("followups", [False, True])
def test_teams_thread_mention_gate(followups, caplog):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(id="agent", db=None, arun=AsyncMock(return_value=RunOutput(content="ok")))
    client, env = _build_test_client(
        agent=entity, authorize_senders=True, tenant_id="tenant", reply_to_thread_after_mention=followups
    )
    mention = [{"type": "mention", "mentioned": {"id": "28:test-bot"}, "text": "<at>Bot</at>"}]

    async def lookup(service_url, conversation_id, sender_id, config):
        return {"id": sender_id, "tenantId": "tenant", "objectId": sender_id, "userRole": "user"}

    def post(activity_id, kind, conv_id, *, tagged=False, sender_id="u", role="user"):
        payload = _sender_activity(
            activity_id,
            text="private-message",
            entities=mention if tagged else [],
            conversation={"conversationType": kind, "id": conv_id},
        )
        payload["from"] = {"id": sender_id, "role": role}
        assert client.post("/messages", json=payload).status_code == 200

    try:
        with (
            patch("agno.os.interfaces.msteams.router.get_member_async", side_effect=lookup) as member,
            patch("agno.os.interfaces.msteams.router.typing_indicator_async") as typing,
            patch("agno.os.interfaces.msteams.router.send_teams_message_async") as send,
        ):
            post("unmentioned-group", "groupChat", "group")
            post("unmentioned-thread", "channel", "channel;messageid=1")
            typing.assert_not_awaited()
            member.assert_not_awaited()
            entity.arun.assert_not_awaited()
            send.assert_not_awaited()
            post("personal", "personal", "dm")
            post("mention", "channel", "channel;messageid=1", tagged=True)
            post("followup", "channel", "channel;messageid=1", sender_id="second")
            post("other-thread", "channel", "channel;messageid=2")
            post("root", "channel", "channel")
            post("other-bot", "channel", "channel;messageid=1", tagged=True, role="bot")
            post("own-bot", "channel", "channel;messageid=1", tagged=True, sender_id="28:test-bot")
            assert entity.arun.await_count == member.await_count == send.await_count == (3 if followups else 2)
            if followups:
                assert entity.arun.await_args.kwargs["user_id"] == "tenant:second"
        assert "private-message" not in caplog.text
    finally:
        env.stop()


def test_engaged_threads_expire_and_evict_oldest():
    from agno.os.interfaces.msteams.router import _EngagedThreads

    with patch("agno.os.interfaces.msteams.router.monotonic", return_value=0) as clock:
        threads = _EngagedThreads()
        first = ("https://svc", "0")
        for i in range(4096):
            threads.engage(("https://svc", str(i)))
        assert threads.contains(first)
        assert not threads.contains(("https://other", "0"))
        threads.engage(("https://svc", "new"))
        assert not threads.contains(first)
        assert threads.contains(("https://svc", "1"))
        clock.return_value = 24 * 60 * 60
        assert not threads.contains(("https://svc", "new"))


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


# === _SESSION_DISPATCH shape ===


def test_session_dispatch_covers_all_entity_kinds():
    assert set(_SESSION_DISPATCH.keys()) == {"agent", "team", "workflow"}
    # SessionType values wired correctly
    assert _SESSION_DISPATCH["agent"][0] == SessionType.AGENT
    assert _SESSION_DISPATCH["team"][0] == SessionType.TEAM
    assert _SESSION_DISPATCH["workflow"][0] == SessionType.WORKFLOW
    # id_field wired correctly
    assert _SESSION_DISPATCH["agent"][2] == "agent_id"
    assert _SESSION_DISPATCH["team"][2] == "team_id"
    assert _SESSION_DISPATCH["workflow"][2] == "workflow_id"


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
    import asyncio
    import json
    from unittest.mock import AsyncMock

    import httpx

    from agno.os.interfaces.msteams import helpers
    from agno.run.agent import RunOutput

    events = []

    async def arun(*args, **kwargs):
        await asyncio.sleep(0)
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
                    "conversation": {"id": "c", "conversationType": "personal"},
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
                    "conversation": {"id": "c", "conversationType": "personal"},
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
    scope = "msteams:agent-1:chat:user"
    reset_id = f"{scope}:00000000000020000"
    for sid, created_at in [
        (f"{scope}:00000000000010000", 1),
        (reset_id, 1),
        (f"{scope}suffix", 100),
        *((f"msteams:agent-1:other-{index}:user", 2 + index) for index in range(61)),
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
        "conversation": {"id": "channel;messageid=root", "conversationType": "channel"},
        "recipient": {"id": "bot"},
        "entities": [{"type": "mention", "mentioned": {"id": "bot"}}],
        "text": "/new",
    }
    scope = "msteams:agent-1:channel;messageid=root:user-1"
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
    old_id = "msteams:agent-1:conv-1:user-1"
    new_id = "msteams:agent-1:conv-1:user-1:0a1b2c3d"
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


def test_conversation_ref_is_written_to_the_run_session_not_the_newest():
    """A concurrent message from the same user can make a newer session exist by
    the time this run finishes, so the two are not the same row."""
    run_session = SimpleNamespace(session_id="teams:agent-1:user-1:OLD", session_data={"existing": "kept"})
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
    fake_db.get_sessions = MagicMock(return_value=([{"session_id": run_session.session_id, "created_at": 1}], 1))
    agent = SimpleNamespace(
        id="agent-1",
        name="Stub Agent",
        db=fake_db,
        arun=fake_arun,
        aget_session=fake_aget_session,
        asave_session=fake_asave_session,
    )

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
    assert seen["requested"] == "teams:agent-1:user-1:OLD"
    assert seen["saved"].session_id == "teams:agent-1:user-1:OLD"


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
        app.include_router(MSTeams(agent=entity, max_file_size=4, authorize_senders=False).get_router())
        with TestClient(app) as webhook:
            response = webhook.post(
                "/msteams/messages",
                json={
                    "type": "message",
                    "text": "keep my text",
                    "serviceUrl": "https://svc",
                    "conversation": {"id": "c", "conversationType": "personal"},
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
                        "text": text if scope == "personal" else f"<at>Bot</at> {text}",
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "conversation": {"id": "c", "conversationType": scope},
                        "recipient": {"id": "bot"},
                        "entities": [{"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": "bot"}}],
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

    async def arun(text, **kwargs):
        sid = kwargs["session_id"]
        seen.append(sid)
        seen_text.append(text)
        existing = db.get_session(session_id=sid, session_type=SessionType.AGENT)
        if existing is None:
            db.upsert_session(AgentSession(session_id=sid, agent_id="agent-1", user_id="user-1"))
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
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock),
        ):
            for index, (conv, conv_type) in enumerate([(own_conv, kind), ("other", "groupChat"), (own_conv, kind)]):
                activity["id"] = f"message-{index}"
                activity["conversation"] = {"id": conv, "conversationType": conv_type}
                assert client.post("/messages", json=activity).status_code == 200
            own_scope = f"msteams:agent-1:{own_conv}:user-1"
            assert seen == [own_scope, "msteams:agent-1:other:user-1", own_scope]
            assert seen_text == ["hello @Other"] * 3
            activity["id"] = "reset"
            activity["text"] = reset_text
            assert client.post("/messages", json=activity).status_code == 200
            assert len(seen) == 3, "A reset command must not invoke the entity"
            activity["id"] = "after-reset"
            activity["text"] = "after reset"
            assert client.post("/messages", json=activity).status_code == 200
            assert seen[-1].startswith(own_scope + ":")
            assert len(seen[-1].removeprefix(own_scope + ":")) == 17
            activity["id"] = "other-conversation"
            activity["conversation"] = {"id": "other", "conversationType": "groupChat"}
            assert client.post("/messages", json=activity).status_code == 200
            assert seen[-1] == "msteams:agent-1:other:user-1"
        session = db.get_session(session_id=own_scope, session_type=SessionType.AGENT)
        assert ("msteams_conversation_ref" in (session.session_data or {})) == (kind == "personal")
    finally:
        env_patch.stop()
