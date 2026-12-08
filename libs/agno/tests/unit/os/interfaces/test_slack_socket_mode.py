import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from slack_bolt.request.async_request import AsyncBoltRequest
from slack_sdk.errors import SlackApiError
from slack_sdk.socket_mode.aiohttp import SocketModeClient
from slack_sdk.socket_mode.request import SocketModeRequest
from slack_sdk.web.async_client import AsyncWebClient

from agno.os.interfaces.slack import Slack, socket_mode
from agno.os.interfaces.slack.router import _build_bolt_app

from .conftest import BOT_ID, BOT_USER_ID, TOKEN, make_action_body, make_agent_mock, make_ctx, make_event_body


@pytest.mark.asyncio
async def test_dispatch_hands_off_work_before_shutdown() -> None:
    ctx = make_ctx()
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    with patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        app = _build_bolt_app(ctx)
        try:
            await app.async_dispatch(AsyncBoltRequest(mode="socket_mode", body=make_event_body()))
            await ctx.runs.aclose(timeout=0.01)
            handler.assert_awaited_once()
        finally:
            # Also clean up a listener that the old dispatcher schedules after it returns.
            await asyncio.sleep(0)
            await ctx.runs.aclose(timeout=0.01)


@pytest.fixture
def transport(monkeypatch):
    clients = []
    ready = asyncio.Event()

    def build(**kwargs):
        client = SocketModeClient(**kwargs)
        client.issue_new_wss_url = AsyncMock(return_value="wss://unused.test")
        client.connect = AsyncMock(side_effect=ready.set)
        client.send_socket_mode_response = AsyncMock()
        clients.append(client)
        return client

    monkeypatch.setattr(socket_mode, "SocketModeClient", build)
    return SimpleNamespace(clients=clients, ready=ready)


@asynccontextmanager
async def running(transport, slack=None, app_token="xapp-test", **kwargs):
    slack = slack or Slack(agent=make_agent_mock(), token=TOKEN)
    transport.ready.clear()
    task = asyncio.create_task(slack.astart_socket_mode(app_token, **kwargs))
    try:
        await asyncio.wait_for(transport.ready.wait(), timeout=2)
        yield slack, transport.clients[-1]
    finally:
        await slack.aclose()
        assert task.done()
        for client in transport.clients:
            assert client.aiohttp_client_session.closed


async def deliver(slack, client, body, envelope_type="events_api", **metadata):
    frame = {"type": envelope_type, "envelope_id": "envelope-1", "payload": body, **metadata}
    # Exercise the real SDK parser and registered listener, not just an application function.
    await client.run_message_listeners(frame, "")
    await slack.ctx.runs.aclose(timeout=0.1)


pytestmark = pytest.mark.usefixtures("auth_test_mock")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event_type,target",
    [
        ("message", "handle_message"),
        ("app_mention", "handle_message"),
        ("app_home_opened", "handle_app_home_opened"),
        ("assistant_thread_started", "handle_assistant_thread_started"),
        ("agent_session_stopped", "handle_session_stopped"),
    ],
)
async def test_registered_socket_events_reuse_bolt_handlers(transport, event_type, target):
    host = FastAPI()
    body = make_event_body(event_type=event_type)
    with patch(f"agno.os.interfaces.slack.router.{target}", new_callable=AsyncMock) as handler:
        async with running(transport, app=host) as (slack, client):
            await deliver(slack, client, body)
            handler.assert_awaited_once()
            payload, web, bound = handler.await_args.args
            assert payload == body
            assert web.token == TOKEN
            assert bound.app is host
            assert bound.runs is slack.ctx.runs
            assert client.send_socket_mode_response.await_args.args[0].envelope_id == "envelope-1"


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["row_approve", "row_reject", "check_status", "submit_pause"])
async def test_registered_socket_actions_reuse_bolt_handlers(transport, action):
    target = "handle_submit" if action == "submit_pause" else f"handle_{action}"
    body = make_action_body(action)
    body["state"] = {"values": {"input": {"name": {"value": "answer"}}}}
    with patch(f"agno.os.interfaces.slack.hitl.{target}", new_callable=AsyncMock) as handler:
        async with running(transport) as (slack, client):
            await deliver(slack, client, body, "interactive")
            handler.assert_awaited_once()
            assert handler.await_args.args[0] == body
            assert client.send_socket_mode_response.await_count == 1


@pytest.mark.asyncio
async def test_wire_ack_precedes_processing_and_slow_work_does_not_delay_next_ack(transport):
    release = asyncio.Event()
    started = asyncio.Event()
    order = []

    async def handle(*args):
        order.append("handle")
        started.set()
        await release.wait()

    with patch("agno.os.interfaces.slack.router.handle_message", side_effect=handle):
        async with running(transport) as (slack, client):
            client.send_socket_mode_response.side_effect = lambda response: order.append("ack")
            listener = client.socket_mode_request_listeners[0]
            try:
                await listener(client, SocketModeRequest("events_api", "one", make_event_body()))
                await asyncio.wait_for(started.wait(), 1)
                await listener(client, SocketModeRequest("events_api", "two", make_event_body(event_id="Ev2")))
                assert order[0:2] == ["ack", "handle"]
                assert client.send_socket_mode_response.await_count == 2
            finally:
                release.set()


@pytest.mark.asyncio
async def test_failed_ack_does_not_dispatch_or_mark_event_seen(transport):
    with patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        async with running(transport) as (slack, client):
            listener = client.socket_mode_request_listeners[0]
            request = SocketModeRequest("events_api", "one", make_event_body())
            client.send_socket_mode_response.side_effect = OSError("send failed")
            with pytest.raises(OSError, match="send failed"):
                await listener(client, request)
            handler.assert_not_awaited()
            client.send_socket_mode_response.side_effect = None
            await deliver(slack, client, request.payload, retry_attempt=1, retry_reason="timeout")
            handler.assert_awaited_once()


@pytest.mark.asyncio
async def test_retries_dedupe_same_id_and_preserve_retry_first_and_idless_policy(transport):
    with patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        async with running(transport) as (slack, client):
            await deliver(slack, client, make_event_body(), retry_attempt=1, retry_reason="timeout")
            await deliver(slack, client, make_event_body(), retry_attempt=2)
            body = make_event_body()
            body.pop("event_id")
            await deliver(slack, client, body, retry_attempt=0)
            await deliver(slack, client, body)
            assert handler.await_count == 2
            assert client.send_socket_mode_response.await_count == 4


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind,body",
    [
        ("slash_commands", {"command": "/unsupported"}),
        ("events_api", {"type": "event_callback", "event": None}),
        ("events_api", {"type": "event_callback", "event": []}),
        ("events_api", {}),
        ("interactive", {"type": "block_actions", "actions": []}),
        ("interactive", {"type": "block_actions", "actions": [None]}),
        ("interactive", {"type": "view_submission", "view": {}}),
        ("events_api", make_event_body(event_type="unsupported_event")),
        ("interactive", make_action_body("unsupported_action")),
    ],
)
async def test_unsupported_or_malformed_application_payload_is_acked(transport, kind, body):
    with patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        async with running(transport) as (slack, client):
            await deliver(slack, client, body, kind)
            assert client.send_socket_mode_response.await_count == 1
            handler.assert_not_awaited()


@pytest.mark.asyncio
async def test_raw_frame_without_envelope_does_not_invent_an_ack(transport):
    async with running(transport) as (slack, client):
        await client.run_message_listeners({"type": "events_api", "payload": make_event_body()}, "")
        client.send_socket_mode_response.assert_not_awaited()


@pytest.mark.asyncio
async def test_handler_failure_is_observed(transport, caplog):
    with patch("agno.os.interfaces.slack.router.handle_message", side_effect=ValueError("handler broke")):
        async with running(transport) as (slack, client):
            await deliver(slack, client, make_event_body())
            assert "Slack handler failed: ValueError: handler broke" in caplog.text


@pytest.mark.asyncio
async def test_shutdown_drains_a_handler_and_rejects_late_socket_admission(transport):
    release, started = asyncio.Event(), asyncio.Event()

    async def handle(*args):
        started.set()
        await release.wait()

    with patch("agno.os.interfaces.slack.router.handle_message", side_effect=handle) as handler:
        async with running(transport) as (slack, client):
            listener = client.socket_mode_request_listeners[0]
            await listener(client, SocketModeRequest("events_api", "one", make_event_body()))
            await started.wait()
            close = asyncio.create_task(slack.aclose())
            # The real SDK closes its session before application drain completes.
            while not client.aiohttp_client_session.closed:
                await asyncio.sleep(0)
            await listener(client, SocketModeRequest("events_api", "late", make_event_body(event_id="Ev2")))
            assert not close.done()
            assert client.send_socket_mode_response.await_count == 1
            release.set()
            await close
            handler.assert_awaited_once()


@pytest.mark.asyncio
async def test_two_lifecycles_keep_dedupe_but_use_fresh_clients(transport):
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    with patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        for _ in range(2):
            async with running(transport, slack) as (slack, client):
                await deliver(slack, client, make_event_body())
                assert len(client.socket_mode_request_listeners) == 1
        assert handler.await_count == 1
        assert len(transport.clients) == 2
        assert transport.clients[0] is not transport.clients[1]


@pytest.mark.asyncio
async def test_independent_instances_do_not_share_dedupe(transport):
    with patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        for _ in range(2):
            async with running(transport) as (slack, client):
                await deliver(slack, client, make_event_body())
        assert handler.await_count == 2


@pytest.mark.asyncio
async def test_reconnect_keeps_state_and_does_not_add_a_listener(transport):
    with patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        async with running(transport) as (slack, client):
            await deliver(slack, client, make_event_body())
            await client.run_message_listeners({"type": "disconnect", "reason": "refresh_requested"}, "")
            await deliver(slack, client, make_event_body())
            await deliver(slack, client, make_event_body(event_id="Ev2"))
            assert client.connect.await_count == 2
            assert len(client.socket_mode_request_listeners) == 1
            assert handler.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "explicit,expected", [("xapp-explicit", "xapp-explicit"), (None, "xapp-env"), ("", "xapp-env")]
)
async def test_app_token_precedence_and_socket_without_signing_secret(transport, monkeypatch, explicit, expected):
    monkeypatch.setenv("SLACK_APP_TOKEN", "xapp-env")
    monkeypatch.delenv("SLACK_SIGNING_SECRET", raising=False)
    async with running(transport, app_token=explicit) as (slack, client):
        assert client.app_token == expected
        assert slack.ctx.signing_secret == ""
        assert client.web_client.token == TOKEN
        assert client.web_client.ssl is slack.ssl


@pytest.mark.asyncio
async def test_missing_app_token_fails_before_auth_or_client_construction(transport, monkeypatch, auth_test_mock):
    monkeypatch.delenv("SLACK_APP_TOKEN", raising=False)
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    with pytest.raises(ValueError, match="SLACK_APP_TOKEN"):
        await slack.astart_socket_mode()
    auth_test_mock.assert_not_awaited()
    assert not transport.clients


@pytest.mark.asyncio
async def test_missing_host_fails_before_auth(transport, auth_test_mock):
    slack = Slack(agent=make_agent_mock(), token=TOKEN, authorize_senders=True)
    with pytest.raises(ValueError, match="app="):
        await slack.astart_socket_mode("xapp-test")
    auth_test_mock.assert_not_awaited()
    assert not transport.clients


@pytest.mark.asyncio
async def test_double_start_is_rejected_and_host_binding_is_restored(transport):
    host = FastAPI()
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    async with running(transport, slack, app=host):
        with pytest.raises(RuntimeError, match="already running"):
            await slack.astart_socket_mode("xapp-test")
        assert slack.ctx.app is host
    assert slack.ctx.app is None


@pytest.mark.asyncio
async def test_bot_token_failure_is_visible_and_start_can_be_retried(transport, auth_test_mock):
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    auth_test_mock.side_effect = SlackApiError("invalid bot", {"ok": False, "error": "invalid_auth"})
    with pytest.raises(SlackApiError):
        await slack.astart_socket_mode("xapp-test")
    assert not transport.clients
    auth_test_mock.side_effect = None
    async with running(transport, slack):
        pass


@pytest.mark.asyncio
async def test_invalid_app_token_closes_real_sdk_session_and_tasks(transport, monkeypatch):
    original = socket_mode.SocketModeClient

    def invalid(**kwargs):
        client = original(**kwargs)
        client.issue_new_wss_url.side_effect = SlackApiError("invalid app", {"ok": False, "error": "invalid_auth"})
        return client

    monkeypatch.setattr(socket_mode, "SocketModeClient", invalid)
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    with pytest.raises(SlackApiError):
        await slack.astart_socket_mode("bad-app-token")
    client = transport.clients[-1]
    assert client.aiohttp_client_session.closed
    assert client.message_processor.done()
    client.connect.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_start_rejects_running_loop_without_creating_a_coroutine(transport):
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    with patch.object(slack, "astart_socket_mode") as start:
        with pytest.raises(RuntimeError, match="await astart_socket_mode"):
            slack.start_socket_mode("xapp-test")
        start.assert_not_called()


def test_sync_start_runs_async_twin():
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    with patch.object(slack, "astart_socket_mode", new_callable=AsyncMock) as start:
        slack.start_socket_mode("xapp-test")
        start.assert_awaited_once_with("xapp-test", app=None)


@pytest.mark.asyncio
async def test_sdk_disconnect_failure_still_releases_session_and_processor(transport, monkeypatch):
    original = socket_mode.SocketModeClient

    def broken_close(**kwargs):
        client = original(**kwargs)
        client.disconnect = AsyncMock(side_effect=OSError("disconnect failed"))
        return client

    monkeypatch.setattr(socket_mode, "SocketModeClient", broken_close)
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    task = asyncio.create_task(slack.astart_socket_mode("xapp-test"))
    await transport.ready.wait()
    with pytest.raises(OSError, match="disconnect failed"):
        await slack.aclose()
    assert task.done()
    client = transport.clients[-1]
    try:
        assert client.aiohttp_client_session.closed
        assert client.message_processor.done()
    finally:
        # The original SDK close skips both steps when disconnect raises.
        client.message_processor.cancel()
        await asyncio.gather(client.message_processor, return_exceptions=True)
        await client.aiohttp_client_session.close()


@pytest.mark.asyncio
async def test_cancel_during_async_auth_keeps_host_loop_responsive(transport, auth_test_mock):
    started = asyncio.Event()

    async def auth():
        started.set()
        await asyncio.Event().wait()

    auth_test_mock.side_effect = auth
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    task = asyncio.create_task(slack.astart_socket_mode("xapp-test"))
    await asyncio.wait_for(started.wait(), 1)
    assert not task.done()
    await slack.aclose()
    assert task.cancelled()
    assert not transport.clients


@pytest.mark.asyncio
async def test_two_thread_turns_use_real_message_handler_and_same_session(transport):
    slack = Slack(agent=make_agent_mock(), token=TOKEN, reply_to_thread_after_mention=True)
    with (
        patch.object(AsyncWebClient, "users_info", new_callable=AsyncMock, return_value={"user": {}}),
        patch.object(AsyncWebClient, "conversations_info", new_callable=AsyncMock, return_value={"channel": {}}),
        patch("agno.os.interfaces.slack.handlers.executor.run_event", new_callable=AsyncMock) as run,
    ):
        async with running(transport, slack) as (slack, client):
            root = make_event_body(event_type="app_mention", text=f"<@{BOT_USER_ID}> hello", channel_type="channel")
            reply = make_event_body(
                event_id="Ev2", thread_ts=root["event"]["ts"], ts="1700000001.0", channel_type="channel"
            )
            await deliver(slack, client, root)
            await deliver(slack, client, reply)
            assert run.await_count == 2
            first, second = [call.args[0] for call in run.await_args_list]
            assert first.session_id == second.session_id
            assert first.team_id == "T123"
            assert first.user_id == "U123"


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True])
async def test_socket_runs_real_agent_and_preserves_generated_media(transport, streaming, tmp_path):
    from contextlib import ExitStack

    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb

    from .conftest import make_client
    from .test_slack_store_media import MockModelWithImage

    model = MockModelWithImage()
    agent = Agent(id="socket-agent", model=model, db=SqliteDb(db_file=str(tmp_path / "sessions.db")), telemetry=False)
    slack = Slack(agent=agent, token=TOKEN, streaming=streaming)
    fake = make_client()
    with ExitStack() as patches:
        for method in (
            "users_info",
            "conversations_info",
            "assistant_threads_setStatus",
            "assistant_threads_setTitle",
            "chat_postMessage",
            "chat_startStream",
            "chat_appendStream",
            "chat_stopStream",
        ):
            patches.enter_context(patch.object(AsyncWebClient, method, getattr(fake, method)))
        upload = patches.enter_context(
            patch("agno.os.interfaces.slack.executor.upload_response_media_async", new_callable=AsyncMock)
        )
        async with running(transport, slack) as (slack, client):
            await deliver(slack, client, make_event_body())
            await deliver(
                slack, client, make_event_body(event_id="Ev2", ts="1700000001.0", thread_ts="1700000000.000100")
            )
            assert upload.await_count == 2
            for call in upload.await_args_list:
                assert call.args[1].images[0].url == "https://example.com/generated.png"
                assert call.args[2:] == ("C123", "1700000000.000100")
            if streaming:
                assert len(fake.fake.msgs) == 2
                assert all(message["stopped"] for message in fake.fake.msgs.values())
            else:
                assert fake.chat_postMessage.await_count == 2
            session = agent.get_session(session_id="socket-agent:C123:1700000000.000100")
            assert session is not None
            assert len(session.runs) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("disabled", [True, False])
async def test_socket_preserves_host_user_directory_authorization(transport, disabled):
    host = FastAPI()
    host.state.user_store = SimpleNamespace(ais_disabled=AsyncMock(return_value=disabled))
    slack = Slack(agent=make_agent_mock(), token=TOKEN, users={"U123": "alice"})
    with (
        patch.object(AsyncWebClient, "users_info", new_callable=AsyncMock, return_value={"user": {}}),
        patch.object(AsyncWebClient, "chat_postEphemeral", new_callable=AsyncMock) as private,
        patch("agno.os.interfaces.slack.handlers.executor.run_event", new_callable=AsyncMock) as run,
    ):
        async with running(transport, slack, app=host) as (slack, client):
            await deliver(slack, client, make_event_body())
            assert run.await_count == (0 if disabled else 1)
            host.state.user_store.ais_disabled.assert_awaited_with("alice")
            assert private.await_count == (1 if disabled else 0)


@pytest.mark.asyncio
async def test_socket_submit_uses_real_hitl_and_replayed_decision_does_not_resume_twice(transport):
    from agno.os.interfaces.slack import hitl
    from agno.run.base import RunStatus

    from .test_slack_hitl import (
        FakeContinue,
        _approved_blocks,
        _make_entity,
        _make_requirement,
        _paused_run,
        _submit_payload,
    )

    requirement = _make_requirement()
    entity = _make_entity(_paused_run([requirement]))
    slack = Slack(agent=entity, token=TOKEN)
    continuation = FakeContinue()
    with (
        patch.object(hitl, "continue_run", new=continuation),
        patch.object(AsyncWebClient, "chat_update", new_callable=AsyncMock),
        patch.object(AsyncWebClient, "chat_delete", new_callable=AsyncMock),
        patch.object(AsyncWebClient, "chat_postEphemeral", new_callable=AsyncMock),
    ):
        async with running(transport, slack) as (slack, client):
            body = _submit_payload(_approved_blocks(), owner="U123")
            await deliver(slack, client, body, "interactive")
            assert len(continuation.calls) == 1
            assert requirement.confirmation is True
            entity.aget_run_output.return_value = _paused_run([requirement], status=RunStatus.completed)
            await deliver(slack, client, body, "interactive")
            assert len(continuation.calls) == 1
            assert client.send_socket_mode_response.await_count == 2


@pytest.mark.asyncio
async def test_shutdown_cancels_unfinished_work_after_bounded_drain(transport):
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def handle(*args):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    original_close = slack.ctx.runs.aclose

    async def short_drain():
        await original_close(timeout=0.01)

    with (
        patch("agno.os.interfaces.slack.router.handle_message", side_effect=handle),
        patch.object(slack.ctx.runs, "aclose", side_effect=short_drain),
    ):
        async with running(transport, slack) as (slack, client):
            await client.socket_mode_request_listeners[0](
                client, SocketModeRequest("events_api", "one", make_event_body())
            )
            await started.wait()
            await slack.aclose()
            assert cancelled.is_set()
            assert client.message_processor.done()


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_kind", ["agent", "team", "workflow", "remote_agent", "remote_team", "remote_workflow"])
async def test_native_and_remote_entity_configuration_reaches_shared_handler(transport, entity_kind):
    from contextlib import nullcontext
    from unittest.mock import PropertyMock

    from agno.agent import Agent, RemoteAgent
    from agno.team import RemoteTeam, Team
    from agno.workflow import RemoteWorkflow, Workflow

    if entity_kind == "agent":
        entity, field = Agent(id="a", telemetry=False), "agent"
    elif entity_kind == "team":
        entity, field = Team(id="t", members=[], telemetry=False), "team"
    elif entity_kind == "workflow":
        entity, field = Workflow(id="w", steps=[], telemetry=False), "workflow"
    elif entity_kind == "remote_agent":
        entity, field = RemoteAgent(base_url="http://unused.test", agent_id="a"), "agent"
    elif entity_kind == "remote_team":
        entity, field = RemoteTeam(base_url="http://unused.test", team_id="t"), "team"
    else:
        entity, field = RemoteWorkflow(base_url="http://unused.test", workflow_id="w"), "workflow"
    # The transport is under test, not the remote configuration HTTP endpoint.
    name = (
        patch.object(type(entity), "name", new_callable=PropertyMock, return_value="Remote")
        if entity_kind.startswith("remote_")
        else nullcontext()
    )
    with name, patch("agno.os.interfaces.slack.router.handle_message", new_callable=AsyncMock) as handler:
        slack = Slack(**{field: entity}, token=TOKEN, streaming=False, buffer_size=42, markdown=False)
        async with running(transport, slack) as (slack, client):
            await deliver(slack, client, make_event_body())
            ctx = handler.await_args.args[2]
            assert ctx.entity is entity
            assert ctx.entity_type == field
            assert (ctx.streaming, ctx.buffer_size, ctx.markdown) == (False, 42, False)


@pytest.mark.asyncio
@pytest.mark.parametrize("respond_to_other_apps,expected", [(False, 0), (True, 1)])
async def test_shared_filter_preserves_own_and_other_app_policy(transport, respond_to_other_apps, expected):
    slack = Slack(agent=make_agent_mock(), token=TOKEN, respond_to_other_apps=respond_to_other_apps)
    with (
        patch.object(AsyncWebClient, "users_info", new_callable=AsyncMock, return_value={"user": {}}),
        patch("agno.os.interfaces.slack.handlers.executor.run_event", new_callable=AsyncMock) as run,
    ):
        async with running(transport, slack) as (slack, client):
            await deliver(slack, client, make_event_body(user=BOT_USER_ID, bot_id=BOT_ID))
            await deliver(
                slack, client, make_event_body(event_id="Ev2", user="U_OTHER", bot_id="B_OTHER", ts="1700000001.0")
            )
            assert run.await_count == expected


@pytest.mark.asyncio
async def test_cancellation_while_connecting_closes_real_sdk_resources(transport, monkeypatch):
    original = socket_mode.SocketModeClient

    async def blocked_connect():
        transport.ready.set()
        await asyncio.Event().wait()

    def connecting(**kwargs):
        client = original(**kwargs)
        client.connect = AsyncMock(side_effect=blocked_connect)
        return client

    monkeypatch.setattr(socket_mode, "SocketModeClient", connecting)
    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    task = asyncio.create_task(slack.astart_socket_mode("xapp-test"))
    await asyncio.wait_for(transport.ready.wait(), 1)
    await slack.aclose()
    client = transport.clients[-1]
    assert task.cancelled()
    assert client.aiohttp_client_session.closed
    assert client.message_processor.done()


@pytest.mark.asyncio
async def test_close_during_cancelled_startup_still_waits_for_application_drain(transport):
    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def handle(*args):
        started.set()
        try:
            await release.wait()
        finally:
            finished.set()

    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    with patch("agno.os.interfaces.slack.router.handle_message", side_effect=handle):
        task = asyncio.create_task(slack.astart_socket_mode("xapp-test"))
        await transport.ready.wait()
        client = transport.clients[-1]
        await client.socket_mode_request_listeners[0](client, SocketModeRequest("events_api", "one", make_event_body()))
        await started.wait()
        task.cancel()
        while not client.aiohttp_client_session.closed:
            await asyncio.sleep(0)
        close = asyncio.create_task(slack.aclose())
        try:
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(asyncio.shield(close), timeout=0.02)
        finally:
            release.set()
            await close
            await slack.ctx.runs.aclose(timeout=0.1)
        assert finished.is_set()
        assert task.cancelled()


@pytest.mark.asyncio
@pytest.mark.parametrize("stopper,expected", [("U123", True), ("U_OTHER", False)])
async def test_native_stop_reaches_real_cancellation_and_checks_owner(transport, stopper, expected):
    from .conftest import make_event_context, make_stop_body

    entity = make_agent_mock()
    slack = Slack(agent=entity, token=TOKEN)
    event = make_event_context(channel="C123", thread_ts="1700000000.000100", owner="U123")
    slack.ctx.runs.register(event)
    slack.ctx.runs.mark_started(event.run_id)
    async with running(transport, slack) as (slack, client):
        await deliver(slack, client, make_stop_body(user=stopper))
        assert event.stopped is expected
        assert entity.acancel_run.await_count == (1 if expected else 0)
        if expected:
            entity.acancel_run.assert_awaited_once_with(run_id=event.run_id)


@pytest.mark.asyncio
async def test_context_refresh_with_remote_metadata_does_not_run_on_host_loop(transport):
    from threading import get_ident

    slack = Slack(agent=make_agent_mock(), token=TOKEN)
    loop_thread = get_ident()
    threads = []
    build = slack._build_context

    def refresh():
        # Remote entity names may synchronously refresh their cached configuration here.
        threads.append(get_ident())
        return build()

    with patch.object(slack, "_build_context", side_effect=refresh):
        async with running(transport, slack):
            assert threads
            assert all(thread != loop_thread for thread in threads)
