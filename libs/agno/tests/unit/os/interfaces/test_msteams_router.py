import json
from contextlib import ExitStack, nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx2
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

from .test_msteams_helpers import teams_http
from .test_msteams_security import APP_ID, SERVICE_URL
from .test_msteams_stream import sent
from .test_msteams_stream import streaming as streaming_http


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
                    "recipient": {"id": "bot"},
                    # Group chats and channels answer only messages that @mention the bot
                    "entities": [{"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": "bot"}}],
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


@pytest.mark.parametrize("text", ["hello", "/new"])
def test_group_chat_base_session_read_failure_falls_back_to_the_base_session(text):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    db = MagicMock(spec=BaseDb)
    db.get_session.side_effect = RuntimeError("database unavailable")
    agent = SimpleNamespace(
        id="agent", name="Agent", db=db, arun=AsyncMock(return_value=RunOutput(run_id="run", content="ok"))
    )
    client, env = _build_test_client(agent=agent)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            for activity_id in ("first", "second"):
                response = client.post(
                    "/messages",
                    json={
                        "type": "message",
                        "id": activity_id,
                        "text": text,
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "recipient": {"id": "bot"},
                        # Group chats and channels answer only messages that @mention the bot
                        "entities": [{"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": "bot"}}],
                        "conversation": {"id": "c", "conversationType": "groupChat"},
                    },
                )
                assert response.status_code == 200
        replies = [call.args[2] for call in send.call_args_list]
        if text == "/new":
            # The pointer lives on the base row, so a reset that cannot read it writes nothing
            agent.arun.assert_not_called()
            db.upsert_session.assert_not_called()
            assert replies == ["Sorry, there was an error processing your message. Please try again later."] * 2
        else:
            assert [call.kwargs["session_id"] for call in agent.arun.call_args_list] == ["msteams:agent:c"] * 2
            assert replies == ["ok", "ok"]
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
            streaming_http() as (_, http),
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
                    "recipient": {"id": "28:bot", "name": "Bot"},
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
            assert sent(http) == [("message", "final reply")]
        else:
            # An agent or team streams one message and finishes it with the reply
            assert sent(http) == [("streaming", "final reply"), ("final", "final reply")]
            assert all(body["replyToId"] == "request" for body in http.bodies)
        assert entity.stream is True
    finally:
        env.stop()


def _streamed_activity(**overrides):
    activity = {
        "type": "message",
        "id": "request",
        "text": "hello",
        "serviceUrl": "https://svc",
        "from": {"id": "u"},
        "recipient": {"id": "28:bot", "name": "Bot"},
        "conversation": {"id": "c"},
    }
    activity.update(overrides)
    return activity


def _run_streamed(entity, events, activity=None):
    """Post one message to an interface whose entity streams `events`, and return the requests Teams got."""
    from unittest.mock import AsyncMock

    def arun(*args, stream=False, **kwargs):
        assert stream is True and kwargs["stream_events"] is True and kwargs["yield_run_output"] is True

        async def run():
            for event in events:
                yield event

        return run()

    kind = "team" if type(entity).__name__ == "Team" else "agent"
    client, env = _build_test_client(**{kind: entity})
    try:
        with (
            patch.object(entity, "arun", side_effect=arun),
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            streaming_http() as (_, http),
        ):
            assert client.post("/messages", json=activity or _streamed_activity()).status_code == 200
        return sent(http)
    finally:
        env.stop()


def test_a_team_streams_its_leaders_answer_and_shows_members_tools_as_status():
    from agno.agent import Agent
    from agno.models.response import ToolExecution
    from agno.run.agent import RunContentEvent, ToolCallStartedEvent
    from agno.run.team import RunContentEvent as TeamRunContentEvent
    from agno.run.team import TeamRunOutput
    from agno.run.team import ToolCallStartedEvent as TeamToolCallStartedEvent
    from agno.team import Team

    team = Team(id="team", members=[Agent(id="researcher", telemetry=False)], telemetry=False)
    events = [
        TeamToolCallStartedEvent(team_id="team", tool=ToolExecution(tool_name="delegate_task_to_member")),
        ToolCallStartedEvent(agent_name="Researcher", tool=ToolExecution(tool_name="search_web")),
        RunContentEvent(agent_name="Researcher", content="member notes"),
        TeamRunContentEvent(team_id="team", parent_run_id="outer", content="nested team text"),
        TeamRunContentEvent(team_id="team", content="Answer"),
        TeamRunOutput(run_id="run", content="Answer"),
    ]
    assert _run_streamed(team, events) == [
        ("informative", "Running Researcher: search_web"),
        ("streaming", "Answer"),
        ("final", "Answer"),
    ]


@pytest.mark.parametrize("ending", ["run_error", "paused", "cancelled"])
def test_a_streamed_reply_that_does_not_complete_keeps_its_text_and_ends_with_a_notice(ending):
    from agno.agent import Agent
    from agno.run.agent import RunContentEvent, RunErrorEvent, RunOutput
    from agno.run.base import RunStatus

    agent = Agent(id="agent", telemetry=False)
    events: list = [RunContentEvent(content="Let me check")]
    if ending == "run_error":
        events.append(RunErrorEvent(content="https://example.com/doc?sig=SECRET123"))
    else:
        status = RunStatus.paused if ending == "paused" else RunStatus.cancelled
        events.append(RunOutput(run_id="run", status=status, content="Let me check"))
    notice = (
        "This request needs an approval step, which isn't available in Microsoft Teams yet."
        if ending == "paused"
        else "Sorry, there was an error processing your message. Please try again later."
    )
    assert _run_streamed(agent, events) == [
        ("streaming", "Let me check"),
        ("final", "Let me check"),
        ("message", notice),
    ]


def test_a_reply_without_the_bots_identity_is_sent_whole():
    from unittest.mock import AsyncMock

    from agno.agent import Agent
    from agno.run.agent import RunOutput

    agent = Agent(id="agent", telemetry=False)
    activity = _streamed_activity()
    del activity["recipient"]
    client, env = _build_test_client(agent=agent)
    try:
        with (
            patch.object(agent, "arun", new_callable=AsyncMock, return_value=RunOutput(run_id="run", content="Hi")),
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            streaming_http() as (_, http),
        ):
            assert client.post("/messages", json=activity).status_code == 200
            assert agent.arun.call_args.kwargs["stream"] is False
        assert sent(http) == [("message", "Hi")]
    finally:
        env.stop()


def test_typing_repeats_every_fifteen_seconds_until_the_first_words():
    import asyncio
    from unittest.mock import AsyncMock

    from agno.agent import Agent
    from agno.os.interfaces.msteams import router as router_module
    from agno.run.agent import RunContentEvent, RunOutput

    real_sleep = asyncio.sleep
    typing = AsyncMock()
    sleeps = []
    at_first_words = {}

    async def sleep(seconds):
        sleeps.append(seconds)
        await real_sleep(0)

    async def events():
        while typing.await_count < 3:
            await real_sleep(0)
        yield RunContentEvent(content="Hi")
        at_first_words["typing"] = typing.await_count
        for _ in range(20):
            await real_sleep(0)
        yield RunOutput(run_id="run", content="Hi")

    agent = Agent(id="agent", telemetry=False)
    client, env = _build_test_client(agent=agent)
    try:
        with (
            patch.object(agent, "arun", side_effect=lambda *args, **kwargs: events()),
            patch.object(router_module, "typing_indicator_async", typing),
            patch.object(
                router_module,
                "asyncio",
                SimpleNamespace(
                    sleep=sleep,
                    create_task=asyncio.create_task,
                    to_thread=asyncio.to_thread,
                    CancelledError=asyncio.CancelledError,
                ),
            ),
            streaming_http() as (_, http),
        ):
            assert client.post("/messages", json=_streamed_activity()).status_code == 200
    finally:
        env.stop()
    # One typing indicator on arrival, then one every 15 seconds, none after the reply's first words
    assert sleeps[:2] == [15, 15]
    assert typing.await_count == at_first_words["typing"] == 3
    assert sent(http) == [("streaming", "Hi"), ("final", "Hi")]


def test_a_hung_typing_indicator_never_holds_up_the_reply():
    import asyncio
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    typing_started = []
    typing_cancelled = []

    async def hung_typing(*args, **kwargs):
        typing_started.append(True)
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            typing_cancelled.append(True)
            raise

    async def arun(*args, **kwargs):
        # A model call waits on the network, which lets the typing indicator start
        await asyncio.sleep(0)
        return RunOutput(content="ok")

    entity = SimpleNamespace(id="agent", name="Agent", db=None, arun=AsyncMock(side_effect=arun))
    client, env = _build_test_client(agent=entity, streaming=False)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", side_effect=hung_typing),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            assert client.post("/messages", json=_streamed_activity()).status_code == 200
    finally:
        env.stop()
    entity.arun.assert_awaited_once()
    assert send.call_args.args[2] == "ok"
    assert typing_started and typing_cancelled


def test_typing_stops_when_a_streamed_reply_cannot_be_set_up():
    import asyncio
    import time
    from unittest.mock import AsyncMock

    from agno.agent import Agent
    from agno.os.interfaces.msteams import router as router_module

    real_sleep = asyncio.sleep
    typing = AsyncMock()

    async def quick_sleep(seconds):
        await real_sleep(0.01)

    agent = Agent(id="agent", telemetry=False)
    client, env = _build_test_client(agent=agent)
    # A bot identity without an id cannot open a stream, so the reply fails before the run starts
    activity = _streamed_activity(recipient={"name": "Bot"})
    try:
        with (
            client,
            patch.object(router_module, "typing_indicator_async", typing),
            patch.object(
                router_module,
                "asyncio",
                SimpleNamespace(
                    sleep=quick_sleep,
                    create_task=asyncio.create_task,
                    to_thread=asyncio.to_thread,
                    CancelledError=asyncio.CancelledError,
                ),
            ),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            assert client.post("/messages", json=activity).status_code == 200
            after_reply = typing.await_count
            time.sleep(0.2)
            assert typing.await_count == after_reply
    finally:
        env.stop()
    assert send.call_args.args[2] == "Sorry, there was an error processing your message. Please try again later."


@pytest.mark.parametrize("enabled", [False, True])
def test_send_user_id_to_context_adds_the_teams_ids_as_dependencies(enabled):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    entity = SimpleNamespace(id="agent", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(content="ok")))
    client, env = _build_test_client(agent=entity, send_user_id_to_context=enabled)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock),
        ):
            activity = _streamed_activity(**{"from": {"id": "29:u", "aadObjectId": "user-1"}})
            assert client.post("/messages", json=activity).status_code == 200
    finally:
        env.stop()
    kwargs = entity.arun.call_args.kwargs
    assert kwargs["user_id"] == "user-1"
    if enabled:
        assert kwargs["dependencies"] == {"Teams user id": "user-1", "Teams conversation id": "c"}
        assert kwargs["add_dependencies_to_context"] is True
    else:
        assert "dependencies" not in kwargs and "add_dependencies_to_context" not in kwargs


@pytest.mark.parametrize("failure", ["lookup", "reset"])
def test_session_storage_failures_fall_back_to_the_base_session_or_an_error_notice(failure):
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    db = MagicMock(spec=BaseDb)
    db.get_sessions.side_effect = RuntimeError("database unavailable")
    db.upsert_session.side_effect = RuntimeError("database unavailable")
    entity = SimpleNamespace(id="agent", name="Agent", db=db, arun=AsyncMock(return_value=RunOutput(content="ok")))
    client, env = _build_test_client(agent=entity, streaming=False)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            activity = _streamed_activity(
                text="/new" if failure == "reset" else "hello", conversation={"id": "c", "conversationType": "personal"}
            )
            assert client.post("/messages", json=activity).status_code == 200
    finally:
        env.stop()
    if failure == "lookup":
        assert entity.arun.call_args.kwargs["session_id"] == "msteams:agent:c"
        assert send.call_args.args[2] == "ok"
    else:
        entity.arun.assert_not_called()
        assert send.call_args.args[2] == "Sorry, there was an error processing your message. Please try again later."


def test_a_run_paused_for_an_mcp_form_gets_the_approval_notice():
    from unittest.mock import AsyncMock

    from agno.models.response import ToolExecution
    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus
    from agno.run.requirement import RunRequirement

    # An MCP server asking the user a question mid-call pauses the run like any approval
    question = ToolExecution(tool_name="book_table", requires_user_input=True, pause_source="mcp_elicitation")
    paused = RunOutput(run_id="run", status=RunStatus.paused, requirements=[RunRequirement(tool_execution=question)])
    entity = SimpleNamespace(id="agent", name="Agent", db=None, arun=AsyncMock(return_value=paused))
    client, env = _build_test_client(agent=entity)
    try:
        with (
            patch("agno.os.interfaces.msteams.router.typing_indicator_async", new_callable=AsyncMock),
            patch("agno.os.interfaces.msteams.router.send_teams_message_async", new_callable=AsyncMock) as send,
        ):
            assert client.post("/messages", json=_streamed_activity()).status_code == 200
    finally:
        env.stop()
    assert [call.args[2] for call in send.call_args_list] == [
        "This request needs an approval step, which isn't available in Microsoft Teams yet."
    ]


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


def _build_test_client(agent=None, team=None, workflow=None, *, show_reasoning=False, streaming=True, **options):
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
    attach_routes(
        router,
        agent=agent,
        team=team,
        workflow=workflow,
        show_reasoning=show_reasoning,
        streaming=streaming,
        **options,
    )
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


@pytest.mark.parametrize(
    "kind,db,expected",
    [
        ("agent", MagicMock(spec=BaseDb), (SessionType.AGENT, "agent_id", True, False)),
        ("agent", None, (SessionType.AGENT, "agent_id", False, False)),
        ("team", MagicMock(spec=BaseDb), (SessionType.TEAM, "team_id", True, False)),
        ("workflow", MagicMock(spec=BaseDb), (SessionType.WORKFLOW, "workflow_id", True, False)),
        ("agent", "async", (SessionType.AGENT, "agent_id", True, True)),
    ],
    ids=["agent-sync", "agent-no-db", "team", "workflow", "agent-async"],
)
def test_resolve_session_config(kind, db, expected):
    from agno.db.base import AsyncBaseDb

    db = MagicMock(spec=AsyncBaseDb) if db == "async" else db
    cfg = _resolve_session_config(SimpleNamespace(id="entity-1", name="Stub", db=db), kind)
    assert (cfg.session_type, cfg.id_field, cfg.has_db, cfg.is_async_db) == expected


# === _format_reasoning ===


@pytest.mark.parametrize(
    "raw,expected",
    [
        (
            "Thinking about it.\nAction: search\nNext Action: reply\nConfidence: 0.9\nFinal thought.",
            "Thinking about it.\nFinal thought.",
        ),
        ("line one\n\n---\n—\nline two", "line one\n\nline two"),
        ("", ""),
        (
            "Action: drop this\r\n- ```text\r\n  Action: preserve this\r\n  Confidence: also this\r\n  ```\r\n"
            "Confidence: drop this",
            "- ```text\r\n  Action: preserve this\r\n  Confidence: also this\r\n  ```\r\n",
        ),
    ],
    ids=["action-lines", "dividers", "empty", "code-kept"],
)
def test_format_reasoning(raw, expected):
    assert _format_reasoning(raw) == expected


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
            teams_http() as post,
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
        assert [body["text"] for body in post.bodies] == ["_Compare both options._", "Use caching."]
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

    import httpx2

    from agno.os.interfaces.msteams import helpers
    from agno.run.agent import RunOutput

    real_sleep = asyncio.sleep
    events = []

    async def arun(*args, **kwargs):
        events.append("run")
        # A model call waits on the network, which lets the typing indicator go out
        await real_sleep(0)
        return RunOutput(run_id="run", content="answer")

    async def sleep(seconds):
        events.append(seconds)

    def handle(request):
        activity_type = json.loads(request.content)["type"]
        first = activity_type not in events
        events.append(activity_type)
        return httpx2.Response(429 if first else 200, headers={"Retry-After": "20"})

    entity = SimpleNamespace(id="agent", name="Agent", db=None, arun=AsyncMock(side_effect=arun))
    client, env = _build_test_client(agent=entity)
    try:
        with (
            teams_http(*[handle] * 3),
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
        # Typing is tried once and never retried, and the run starts without waiting for it; only the reply retries
        assert events.count("typing") == 1
        assert sorted(events[:2]) == ["run", "typing"]
        assert events[2:] == ["message", 20, "message"]
    finally:
        env.stop()


@pytest.mark.parametrize("mode", ["failed-reply", "multipart", "model-error"])
def test_final_reply_retries_only_its_failed_part_and_sends_at_most_one_notice(mode):
    import json
    from unittest.mock import AsyncMock

    import httpx2

    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus

    first = "a" * 39997 + "\n" if mode == "multipart" else "first"
    content = first + "second" if mode == "multipart" else first
    output = RunOutput(content=content, status=RunStatus.error if mode == "model-error" else RunStatus.completed)
    entity = SimpleNamespace(id="a", name="Agent", db=None, arun=AsyncMock(return_value=output))
    webhook, env = _build_test_client(agent=entity)
    posts = []

    def handle(request):
        body = json.loads(request.content)
        posts.append(body["text"])
        if mode == "failed-reply":
            return httpx2.Response(502 if len(posts) == 1 else 429, headers={"Retry-After": "0"})
        return httpx2.Response(429 if mode == "multipart" and len(posts) == 2 else 200, headers={"Retry-After": "0"})

    try:
        with (
            teams_http(*[handle] * 3),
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


@pytest.mark.parametrize("name,suffix", [("Weather Bot", "weather_bot"), (None, "agent")])
def test_operation_ids_name_the_entity(name, suffix):
    stub = SimpleNamespace(id="agent-1", name=name, db=MagicMock(spec=BaseDb))
    router = APIRouter()
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app", "MICROSOFT_APP_PASSWORD": "pw", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        attach_routes(router, agent=stub)

    operation_ids = {route.operation_id for route in router.routes if hasattr(route, "operation_id")}
    assert {f"msteams_status_{suffix}", f"msteams_webhook_{suffix}"} <= operation_ids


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
        teams_http() as post,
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
    assert [body["text"] for body in post.bodies] == [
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
            teams_http() as post,
        ):
            assert (
                client.post(
                    "/messages",
                    json={
                        "type": "message",
                        "text": text,
                        "serviceUrl": "https://svc",
                        "from": {"id": "u"},
                        "recipient": {"id": "bot"},
                        # Group chats and channels answer only messages that @mention the bot
                        "entities": [{"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": "bot"}}],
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
        assert [body["text"] for body in post.bodies] == replies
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
            teams_http() as post,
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
        payloads = post.bodies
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


# === Sender authorization: credentials configured, so the check runs ===

_TEAMS_ENV = {"MICROSOFT_APP_ID": APP_ID, "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"}
_BOT_ACCOUNT = {"id": f"28:{APP_ID}", "name": "Bot"}
_SENDER_ID = "29:sentinel-sender"
_UPN = "sentinel-upn@example.com"
_ACCOUNT = {
    "id": _SENDER_ID,
    "aadObjectId": "sentinel-oid",
    "tenantId": "tenant",
    "userRole": "user",
    "userPrincipalName": _UPN,
    "name": "Sentinel Name",
}
_ROSTER_UNAVAILABLE = "Teams could not be reached to check your account. Please try again."
_DIRECTORY_UNAVAILABLE = "The user directory is unavailable. Please try again later."
_OUTSIDER = "Your Teams account needs approval. Ask your admin to enable it on this AgentOS."
_DISABLED = "Your account on this AgentOS is disabled. Ask your admin to enable it."
_NO_ACCESS = "You don't have access to run this on AgentOS. Ask your admin for access."
_GENERIC_REFUSAL = "I can't run this for you. Ask your admin for access."


def _checked_app(entity, kind="agent", **options) -> FastAPI:
    with patch.dict("os.environ", _TEAMS_ENV, clear=True):
        router = attach_routes(APIRouter(), **{kind: entity}, **options)
    app = FastAPI()
    app.include_router(router)
    return app


def _teams_activity(activity_id="m1", text="hello", chat="personal", **overrides) -> dict:
    conversation_id = {"personal": "a:personal", "groupChat": "19:group", "channel": "19:channel;messageid=root"}[chat]
    return {
        "type": "message",
        "id": activity_id,
        "text": text,
        "channelId": "msteams",
        "serviceUrl": SERVICE_URL,
        "channelData": {"tenant": {"id": "tenant"}},
        "from": {"id": _SENDER_ID, "aadObjectId": "sentinel-oid"},
        "recipient": dict(_BOT_ACCOUNT),
        "conversation": {"id": conversation_id, "conversationType": chat},
        **overrides,
    }


def _roster(*accounts: dict):
    """Bot Connector answers: member lookups from ``accounts`` by id, 404 when absent; every post succeeds."""
    by_id = {account["id"]: account for account in accounts}

    def route(request):
        if request.method == "GET":
            account = by_id.get(request.url.path.rsplit("/", 1)[-1])
            return httpx2.Response(200, json=account) if account else httpx2.Response(404, json={})
        return httpx2.Response(201, json={"id": "sent"})

    return route


def _posts(http) -> list:
    return [(request, json.loads(request.content)) for request in http.requests if request.method == "POST"]


def _replies(http) -> list:
    return [body.get("text") for _, body in _posts(http) if body.get("type") == "message"]


def _lookups(http) -> list:
    return [request.url.path for request in http.requests if request.method == "GET"]


_ADMISSION = {
    # mode: (options, state, roster change, first outcome, transition, second outcome)
    "revoked": ({}, {"authorization": True, "roles": ["operator"]}, {}, "tenant:sentinel-oid", "revoke", _NO_ACCESS),
    "revoked-with-default": (
        {"default_role": "member"},
        {"authorization": True, "roles": ["operator"]},
        {},
        "tenant:sentinel-oid",
        "revoke",
        "tenant:sentinel-oid",
    ),
    "no-role": ({}, {"authorization": True}, {}, _NO_ACCESS, None, None),
    "member-default-role": ({"default_role": "member"}, {"authorization": True}, {}, "tenant:sentinel-oid", None, None),
    "directory-only": ({}, {"directory": True}, {}, "tenant:sentinel-oid", None, None),
    "directory-and-authorization": (
        {"default_role": "member"},
        {"directory": True, "authorization": True},
        {},
        "tenant:sentinel-oid",
        None,
        None,
    ),
    "neither": ({}, {}, {}, "tenant:sentinel-oid", None, None),
    "resolved-identity": ({"resolve_user_identity": True}, {}, {}, _UPN, None, None),
    "lookup-fails": ({}, {"directory": True}, None, _ROSTER_UNAVAILABLE, None, None),
    "mapped": (
        {"users": {"tenant:sentinel-oid": "sentinel-owner"}},
        {"directory": True},
        {},
        "sentinel-owner",
        "disable",
        _DISABLED,
    ),
    "reserved": ({"users": {"tenant:sentinel-oid": "__scheduler__"}}, {"directory": True}, {}, None, None, None),
    "guest": (
        {"resolve_user_identity": True},
        {"directory": True},
        {"userRole": "guest"},
        _OUTSIDER,
        "enable",
        "tenant:sentinel-oid",
    ),
    "other-tenant": ({}, {"directory": True}, {"tenantId": "other"}, _OUTSIDER, "enable", "other:sentinel-oid"),
    "guest-without-directory": ({}, {}, {"userRole": "guest"}, _OUTSIDER, None, None),
    "guest-directory-down": ({}, {"directory": "down"}, {"userRole": "guest"}, _DIRECTORY_UNAVAILABLE, None, None),
    "member-directory-down": ({}, {"directory": "down"}, {}, "tenant:sentinel-oid", None, None),
    "directory-down-fail-closed": (
        {},
        {"directory": "down", "fail_closed": True},
        {},
        _DIRECTORY_UNAVAILABLE,
        None,
        None,
    ),
}


@pytest.mark.parametrize("mode", list(_ADMISSION))
def test_sender_admission(mode, caplog):
    """A personal-chat sender runs as their own AgentOS user, or is told why not; policy is read on every message."""
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput
    from agno.run.authorization import current_authorization

    from .test_msteams_security import _debug_logs, signed_headers

    options, state, roster_change, first, transition, second = _ADMISSION[mode]
    held = list(state.get("roles", []))
    disabled = {"value": False}
    users = SimpleNamespace(
        aget=AsyncMock(return_value=None),
        aset_disabled=AsyncMock(),
        aupsert=AsyncMock(return_value={"disabled": True}),
        aprovision_from_claims=AsyncMock(return_value=({"disabled": False}, True)),
        ais_disabled=AsyncMock(side_effect=lambda _: disabled["value"]),
    )
    if state.get("directory") == "down":
        users.aget.side_effect = RuntimeError("private-error")
    roles = SimpleNamespace(
        aroles_of=AsyncMock(side_effect=lambda _: list(held)),
        alist_roles=AsyncMock(return_value=["operator", "member"]),
        adefault_role=AsyncMock(return_value=None),
    )

    async def decide(ctx, scopes):
        assert scopes == ["agents:run"] and ctx.resource_id == "agent-1"
        return bool(ctx.roles or held)

    runs = []

    async def run(text, **kwargs):
        authority = current_authorization()
        runs.append((kwargs["user_id"], authority.context.principal_id if authority else None))
        return RunOutput(content="ok")

    agent = SimpleNamespace(id="agent-1", name="Agent", db=None, arun=AsyncMock(side_effect=run))
    app = _checked_app(agent, **options)
    app.state.authorization_enabled = bool(state.get("authorization"))
    app.state.authorization_provider = SimpleNamespace(aauthorize_route=decide)
    app.state.role_store = roles
    app.state.user_directory_fail_closed = bool(state.get("fail_closed"))
    if state.get("directory"):
        app.state.user_store = users
        app.state.user_auto_provision = True
    account = None if roster_change is None else {**_ACCOUNT, **roster_change}

    with (
        _debug_logs(caplog),
        signed_headers() as headers,
        TestClient(app) as client,
        teams_http(fallback=_roster(*([account] if account else []))) as http,
    ):

        def send(activity_id: str):
            """The principal the message ran as, or the reply it got; None when nothing was sent."""
            ran, replied = len(runs), len(_replies(http))
            assert client.post("/messages", json=_teams_activity(activity_id), headers=headers).status_code == 200
            if len(runs) > ran:
                return runs[-1][0]
            replies = _replies(http)
            return replies[-1] if len(replies) > replied else None

        assert send("m1") == first
        if transition is not None:
            if transition == "revoke":
                held.clear()
            elif transition == "disable":
                disabled["value"] = True
            else:
                users.aget.return_value = {"disabled": False}
            assert send("m2") == second
            # A validated roster account is looked up once for both messages
            assert len(_lookups(http)) == 1
    assert _lookups(http)[0] == f"/v3/conversations/a:personal/members/{_SENDER_ID}"
    for user_id, authority_principal in runs:
        assert authority_principal == (user_id if state.get("authorization") else None)
    if mode == "reserved":
        assert _replies(http) == [] and runs == []
    if mode in {"mapped", "reserved", "lookup-fails"}:
        users.aget.assert_not_awaited()
        users.aprovision_from_claims.assert_not_awaited()
    if mode in {"directory-only", "directory-and-authorization"}:
        users.aprovision_from_claims.assert_awaited_once_with(
            "tenant:sentinel-oid", {"email": _UPN, "name": "Sentinel Name"}
        )
    if mode in {"guest", "other-tenant"}:
        users.aprovision_from_claims.assert_not_awaited()
        users.aupsert.assert_awaited_once()
        assert users.aupsert.await_args.kwargs["email"] is None
    assert current_authorization() is None
    assert "sentinel" not in caplog.text and "private-error" not in caplog.text


@pytest.mark.parametrize("checked", [False, True])
def test_sender_identity_across_reset_and_ref(checked, tmp_path):
    """One principal names the run, the /new session and the saved personal-chat reference."""
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    from .test_msteams_security import signed_headers

    db = SqliteDb(db_file=str(tmp_path / "identity.db"))

    async def run(text, *, session_id, user_id, stream):
        db.upsert_session(AgentSession(session_id=session_id, user_id=user_id, agent_id="agent-1"))
        return RunOutput(session_id=session_id, content="ok")

    agent = SimpleNamespace(
        id="agent-1",
        name="Agent",
        db=db,
        arun=AsyncMock(side_effect=run),
        aget_session=AsyncMock(side_effect=lambda session_id: db.get_session(session_id, SessionType.AGENT)),
        asave_session=AsyncMock(side_effect=db.upsert_session),
    )
    app = _checked_app(agent, authorize_senders=checked)
    with signed_headers() as headers, TestClient(app) as client, teams_http(fallback=_roster(_ACCOUNT)) as http:
        for index, text in enumerate(["before", "/new", "after"]):
            activity = _teams_activity(f"m{index}", text=text)
            assert client.post("/messages", json=activity, headers=headers).status_code == 200
    assert len(_lookups(http)) == int(checked)
    principal = "tenant:sentinel-oid" if checked else "sentinel-oid"
    before, after = (call.kwargs for call in agent.arun.await_args_list)
    assert before["user_id"] == after["user_id"] == principal
    assert before["session_id"] == "msteams:agent-1:a:personal"
    assert after["session_id"].startswith(before["session_id"] + ":")
    stored = db.get_session(after["session_id"], SessionType.AGENT, user_id=principal)
    assert stored.session_data["msteams_conversation_ref"]["conversation_id"] == "a:personal"
    # Only a checked run stores the address a create_chat alert needs
    assert stored.session_data.get("msteams_address") == (
        {
            "user_id": principal,
            "tenant_id": "tenant",
            "aad_object_id": "sentinel-oid",
            "service_url": SERVICE_URL,
            "bot_identity": _BOT_ACCOUNT,
        }
        if checked
        else None
    )


def test_refused_sender_typing_stops():
    import asyncio
    import time

    from agno.os.interfaces.msteams import router as router_module

    from .test_msteams_security import signed_headers

    real_sleep = asyncio.sleep

    async def quick_sleep(seconds):
        await real_sleep(0.01)

    async def slow_roster(request):
        # Teams answers the lookup after the typing indicator has started
        if request.method == "GET":
            await real_sleep(0.05)
        return _roster()(request)

    agent = SimpleNamespace(id="agent-1", name="Agent", db=None, arun=MagicMock())
    app = _checked_app(agent)
    with (
        signed_headers() as headers,
        TestClient(app) as client,
        teams_http(fallback=slow_roster) as http,
        patch.object(
            router_module,
            "asyncio",
            SimpleNamespace(
                sleep=quick_sleep,
                create_task=asyncio.create_task,
                to_thread=asyncio.to_thread,
                CancelledError=asyncio.CancelledError,
            ),
        ),
    ):
        assert client.post("/messages", json=_teams_activity(), headers=headers).status_code == 200
        typing = sum(body.get("type") == "typing" for _, body in _posts(http))
        time.sleep(0.2)
        assert sum(body.get("type") == "typing" for _, body in _posts(http)) == typing
    assert typing >= 1
    assert _replies(http) == [_ROSTER_UNAVAILABLE]
    agent.arun.assert_not_called()


@pytest.mark.parametrize("streamed", [False, True])
def test_run_uses_sender_authority(streamed):
    """The sender's authority is active for the whole run, streamed or not, and not for reply delivery."""
    from unittest.mock import AsyncMock

    from agno.agent import Agent
    from agno.run.agent import RunContentEvent, RunOutput
    from agno.run.authorization import current_authorization

    from .test_msteams_security import signed_headers

    seen = []

    def principal():
        authority = current_authorization()
        return authority.context.principal_id if authority else None

    async def events(*args, **kwargs):
        seen.append(principal())
        yield RunContentEvent(content="answer")
        seen.append(principal())
        yield RunOutput(content="answer")

    async def respond(*args, **kwargs):
        seen.append(principal())
        return RunOutput(content="answer")

    if streamed:
        agent = Agent(id="agent-1", telemetry=False)
        run_patch = patch.object(agent, "arun", new=events)
    else:
        agent = SimpleNamespace(id="agent-1", name="Agent", db=None, arun=AsyncMock(side_effect=respond))
        run_patch = nullcontext()
    app = _checked_app(agent)
    app.state.authorization_enabled = True
    app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=True))
    delivered = []

    def route(request):
        if request.method == "POST":
            delivered.append(principal())
        return _roster(_ACCOUNT)(request)

    with (
        signed_headers() as headers,
        TestClient(app) as client,
        teams_http(fallback=route) as http,
        run_patch,
    ):
        assert client.post("/messages", json=_teams_activity(), headers=headers).status_code == 200
    assert seen == ["tenant:sentinel-oid"] * (2 if streamed else 1)
    assert "answer" in json.dumps([body for _, body in _posts(http)])
    if not streamed:
        # The reply is the last post: it is sent after the run, outside the sender's authority
        assert delivered[-1] is None
    assert current_authorization() is None


def test_sender_check_skipped_only_without_credentials(caplog):
    """Dev mode (no credentials) runs without a roster lookup and warns once per mount."""
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    from .test_msteams_security import _debug_logs

    agent = SimpleNamespace(id="agent-1", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(content="ok")))
    with _debug_logs(caplog):
        client, env = _build_test_client(agent=agent)
        _build_test_client(agent=agent)[1].stop()
    try:
        with teams_http(fallback=_roster(_ACCOUNT)) as http:
            assert client.post("/messages", json=_teams_activity()).status_code == 200
    finally:
        env.stop()
    assert caplog.text.count("sender check is off") == 2
    assert _lookups(http) == []
    assert agent.arun.await_args.kwargs["user_id"] == "sentinel-oid"


@pytest.mark.parametrize(
    "option,via_interface", [({"users": {"tenant:oid": "owner"}}, False), ({"default_role": "member"}, True)]
)
def test_users_require_sender_check(option, via_interface):
    from agno.os.interfaces.msteams import MSTeams

    agent = SimpleNamespace(id="agent-1", name="Agent", db=None)
    with patch.dict("os.environ", _TEAMS_ENV, clear=True), pytest.raises(ValueError, match="authorize_senders"):
        if via_interface:
            MSTeams(agent=agent, authorize_senders=False, **option).get_router()
        else:
            attach_routes(APIRouter(), agent=agent, authorize_senders=False, **option)


def _mention(bot_id=_BOT_ACCOUNT["id"]) -> list:
    return [{"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": bot_id, "name": "Bot"}}]


@pytest.mark.parametrize("chat,targeted_fails", [("channel", False), ("groupChat", True)])
def test_group_refusal_private(chat, targeted_fails, caplog):
    """Outside a personal chat the reason goes only to the sender; if Teams refuses that, a generic note in place."""
    from unittest.mock import AsyncMock

    from .test_msteams_security import _debug_logs, signed_headers

    def route(request):
        if request.method == "POST" and "isTargetedActivity=true" in str(request.url) and targeted_fails:
            return httpx2.Response(403, json={"error": {"message": "sentinel-error"}})
        return _roster()(request)

    agent = SimpleNamespace(id="agent-1", name="Agent", db=None, arun=AsyncMock())
    app = _checked_app(agent)
    activity = _teams_activity(chat=chat, text="<at>Bot</at> hello", entities=_mention())
    with (
        _debug_logs(caplog),
        signed_headers() as headers,
        TestClient(app) as client,
        teams_http(fallback=route) as http,
    ):
        assert client.post("/messages", json=activity, headers=headers).json() == {"status": "processing"}
        assert client.post("/messages", json=activity, headers=headers).json() == {"status": "duplicate"}
    messages = [(request, body) for request, body in _posts(http) if body.get("type") == "message"]
    targeted = [(request, body) for request, body in messages if "isTargetedActivity=true" in str(request.url)]
    assert len(targeted) == 1
    request, body = targeted[0]
    conversation_id = activity["conversation"]["id"]
    assert request.url.path == f"/v3/conversations/{conversation_id}/activities"
    assert body["text"] == _ROSTER_UNAVAILABLE
    assert body["recipient"] == {"id": _SENDER_ID, "isTargeted": True}
    assert body["replyToId"] == "m1"
    in_place = [body["text"] for request, body in messages if "isTargetedActivity" not in str(request.url)]
    assert in_place == ([_GENERIC_REFUSAL] if targeted_fails else [])
    agent.arun.assert_not_awaited()
    assert "sentinel" not in caplog.text


_GATE = {
    # mode: (options, [(conversation id, conversation type, sender, mentions bot, runs)])
    "unmentioned-group": (
        {},
        [("19:group", "groupChat", None, False, False), ("19:group", "groupChat", None, True, True)],
    ),
    "bot-sender": ({}, [("19:group", "groupChat", {"id": "28:other-bot", "role": "bot"}, True, False)]),
    "own-message": ({}, [("a:personal", "personal", {"id": _BOT_ACCOUNT["id"]}, False, False)]),
    "followups-off": (
        {},
        [
            ("19:channel;messageid=root", "channel", None, True, True),
            ("19:channel;messageid=root", "channel", None, False, False),
        ],
    ),
    "followups-on": (
        {"reply_to_thread_after_mention": True},
        [
            ("19:channel;messageid=root", "channel", None, True, True),
            ("19:channel;messageid=root", "channel", None, False, True),
            ("19:channel;messageid=root", "channel", None, False, True),
            ("19:channel;messageid=other", "channel", None, False, False),
            ("19:channel", "channel", None, False, False),
        ],
    ),
    "followups-on-group-chat": (
        {"reply_to_thread_after_mention": True},
        [("19:group", "groupChat", None, True, True), ("19:group", "groupChat", None, False, False)],
    ),
}


@pytest.mark.parametrize("mode", list(_GATE))
def test_mention_gate(mode, caplog):
    """Group chats and channels answer @mentions; channel threads answer follow-ups only when opted in."""
    from unittest.mock import AsyncMock

    from agno.run.agent import RunOutput

    from .test_msteams_security import _debug_logs, signed_headers

    options, messages = _GATE[mode]
    agent = SimpleNamespace(id="agent-1", name="Agent", db=None, arun=AsyncMock(return_value=RunOutput(content="ok")))
    app = _checked_app(agent, **options)
    with (
        _debug_logs(caplog),
        signed_headers() as headers,
        TestClient(app) as client,
        teams_http(fallback=_roster(_ACCOUNT)) as http,
    ):
        for index, (conversation_id, chat, sender, mentioned, runs) in enumerate(messages):
            activity = _teams_activity(
                f"m{index}",
                text="<at>Bot</at> hello" if mentioned else "sentinel-text",
                conversation={"id": conversation_id, "conversationType": chat},
                entities=_mention() if mentioned else [],
            )
            if sender is not None:
                activity["from"] = sender
            sent, ran = len(http.requests), agent.arun.await_count
            assert client.post("/messages", json=activity, headers=headers).status_code == 200
            assert agent.arun.await_count == ran + int(runs)
            if not runs:
                # An ignored message shows nothing: no lookup, typing or reply
                assert len(http.requests) == sent
    for call in agent.arun.await_args_list:
        assert call.args[0] in ("hello", "sentinel-text")
    assert "sentinel" not in caplog.text


def test_engaged_threads_expire_and_evict_oldest():
    from agno.os.interfaces.msteams.router import _EngagedThreads

    threads = _EngagedThreads()
    with patch("agno.os.interfaces.msteams.router.monotonic", side_effect=[0, 86_399, 86_399, 172_798]):
        threads.engage(("svc", "thread"))
        assert threads.contains(("svc", "thread"))
        # Each mention keeps the thread engaged for another day
        threads.engage(("svc", "thread"))
        assert threads.contains(("svc", "thread"))
    with patch("agno.os.interfaces.msteams.router.monotonic", return_value=172_799 + 86_399):
        assert not threads.contains(("svc", "thread"))
    with patch("agno.os.interfaces.msteams.router.monotonic", return_value=0):
        for index in range(4097):
            threads.engage(("svc", str(index)))
        assert not threads.contains(("svc", "0"))
        assert threads.contains(("svc", "4096"))


@pytest.mark.parametrize("mode", ["workflow", "remote", "workflow-file", "streamed"])
def test_image_reply(mode, tmp_path):
    """Images the run produced reach Teams within its limits; inputs, unsendable images and file paths not
    produced by a local Agent do not."""
    from unittest.mock import AsyncMock, PropertyMock

    from agno.agent import Agent, RemoteAgent
    from agno.media import Image
    from agno.os.interfaces.msteams import helpers
    from agno.run.agent import RunContentEvent, RunOutput
    from agno.run.workflow import WorkflowRunOutput

    from .test_msteams_helpers import _data_uri, _png
    from .test_msteams_security import signed_headers

    path = tmp_path / "chart.png"
    path.write_bytes(_png())
    linked = Image(url="https://example.com/generated.png")

    async def workflow_run(text, **kwargs):
        # A workflow's output also lists the images it was given
        inbound = kwargs["images"][0]
        webp = Image(content=b"RIFF\x04\x00\x00\x00WEBPVP8 " + b"\x00" * 20)
        return WorkflowRunOutput(content="Here you go", images=[inbound, Image(content=_png(4, 4)), webp])

    async def events(*args, **kwargs):
        yield RunContentEvent(content="answer")
        yield RunOutput(content="answer", images=[Image(filepath=str(path)), linked])

    activity = _teams_activity()
    patches = [patch.object(helpers, "_read_image_file", wraps=helpers._read_image_file)]
    if mode == "workflow":
        entity = SimpleNamespace(id="workflow-1", name="Flow", db=None, arun=AsyncMock(side_effect=workflow_run))
        activity["attachments"] = [{"contentType": "image/png", "contentUrl": "https://svc/inbound"}]
        patches.append(patch.object(helpers, "_download_attachment", AsyncMock(return_value=(_png(), "image/png"))))
    elif mode == "remote":
        entity = RemoteAgent(base_url="https://remote.example", agent_id="remote-agent")
        output = RunOutput(content="remote", images=[Image(filepath=str(path))])
        patches += [
            patch.object(RemoteAgent, "name", new_callable=PropertyMock, return_value="Remote"),
            patch.object(RemoteAgent, "db", new_callable=PropertyMock, return_value=None),
            patch.object(entity, "arun", new_callable=AsyncMock, return_value=output),
        ]
    elif mode == "workflow-file":
        # A local Team or Workflow can carry a remote member's or step's image, whose path names a remote file
        output = WorkflowRunOutput(content="local", images=[Image(filepath=str(path))])
        entity = SimpleNamespace(id="entity-1", name="Local", db=None, arun=AsyncMock(return_value=output))
    else:
        entity = Agent(id="agent-1", telemetry=False)
        patches.append(patch.object(entity, "arun", new=events))

    with ExitStack() as stack:
        for active in patches:
            stack.enter_context(active)
        kind = {"workflow": "workflow", "workflow-file": "workflow"}.get(mode, "agent")
        app = _checked_app(entity, kind=kind)
        headers = stack.enter_context(signed_headers())
        client = stack.enter_context(TestClient(app))
        http = stack.enter_context(teams_http(fallback=_roster(_ACCOUNT)))
        assert client.post("/messages", json=activity, headers=headers).status_code == 200
        reads = helpers._read_image_file.call_count
    messages = [body for _, body in _posts(http) if body.get("type") == "message"]
    with_images = [body for body in messages if body.get("attachments")]
    if mode == "workflow":
        assert [body.get("text") for body in messages] == ["Here you go\n\n[Some images could not be shown]"]
        assert with_images[0]["attachments"] == [
            {"contentType": "image/png", "contentUrl": _data_uri("image/png", _png(4, 4)), "name": "image"}
        ]
    elif mode != "streamed":
        # Only a local Agent's file paths are opened here
        assert reads == 0
        text = "remote" if mode == "remote" else "local"
        assert [body.get("text") for body in messages] == [f"{text}\n\n[Some images could not be shown]"]
        assert with_images == []
    else:
        # The streamed reply ends first; its images follow as one message in the same thread
        assert reads == 1
        assert messages[-1] is with_images[0] and len(with_images) == 1
        assert messages[-1]["attachments"] == [
            {"contentType": "image/png", "contentUrl": _data_uri("image/png", _png()), "name": "image"},
            {"contentType": "image/png", "contentUrl": linked.url, "name": "image"},
        ]
        assert messages[-1]["replyToId"] == "m1" and not messages[-1].get("text")
        assert any(body.get("text") == "answer" for body in messages[:-1])
