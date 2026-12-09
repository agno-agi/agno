from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agno.db.base import BaseDb


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["delivered", "shutdown", "failed"])
async def test_proactive_cookbook_lifespan(outcome, monkeypatch, capsys):
    import asyncio
    import runpy
    from pathlib import Path

    cookbook = Path(__file__).resolve().parents[6] / "cookbook/05_agent_os/33_msteams/proactive_alert.py"
    monkeypatch.setenv("ALERT_USER_ID", "private-user-fixture")
    with (
        patch("agno.os.AgentOS") as os_cls,
        patch("agno.db.sqlite.SqliteDb"),
        patch("agno.os.interfaces.msteams.MSTeams") as teams_cls,
    ):
        runpy.run_path(str(cookbook))
    assert "lifespan" in os_cls.call_args.kwargs
    lifespan = os_cls.call_args.kwargs["lifespan"]
    send = AsyncMock(side_effect=[RuntimeError("private failure detail")] if outcome == "failed" else [False, True])
    teams_cls.return_value.asend_alert = send
    delays = []
    tasks = []
    waiting = asyncio.Event()

    async def sleep(seconds):
        delays.append(seconds)
        if seconds == 15:
            waiting.set()
            if outcome == "shutdown":
                await asyncio.Event().wait()

    def create_task(coro):
        task = asyncio.create_task(coro)
        tasks.append(task)
        return task

    monkeypatch.setitem(
        lifespan.__wrapped__.__globals__,
        "asyncio",
        SimpleNamespace(sleep=sleep, create_task=create_task, CancelledError=asyncio.CancelledError),
    )
    async with lifespan(os_cls.return_value.get_app.return_value, os_cls.return_value):
        if outcome == "shutdown":
            await asyncio.wait_for(waiting.wait(), timeout=1)
        else:
            await asyncio.wait_for(tasks[0], timeout=1)
    assert len(tasks) == 1
    assert tasks[0].cancelled() is (outcome == "shutdown")
    assert delays == ([30] if outcome == "failed" else [30, 15])
    assert send.await_count == (2 if outcome == "delivered" else 1)
    output = capsys.readouterr().out
    assert "private-user-fixture" not in output
    assert "private failure detail" not in output
    assert ("[demo] Proactive alert delivery failed; stopping." in output) is (outcome == "failed")


@pytest.mark.asyncio
async def test_alert_sync_paging_runs_off_event_loop():
    import threading

    teams, agent, env = _build_teams_interface()
    loop_thread = threading.get_ident()
    db_threads = []

    def get_sessions(**kwargs):
        db_threads.append(threading.get_ident())
        if kwargs["page"] == 1:
            return [{"session_data": {}}] * 50, 51
        return [_make_session_with_ref()], 51

    agent.db.get_sessions.side_effect = get_sessions
    try:
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as send:
            assert await teams.asend_alert("u", "hello") is True
        assert len(db_threads) == 2
        assert all(thread != loop_thread for thread in db_threads)
        send.assert_awaited_once()
    finally:
        env.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["", " ", "\t\n"])
@pytest.mark.parametrize("has_db", [True, False])
async def test_blank_alert_is_rejected_before_any_lookup(text, has_db):
    teams, agent, env = _build_teams_interface()
    db = agent.db
    db.get_sessions.return_value = []
    if not has_db:
        agent.db = None
    try:
        with pytest.raises(ValueError, match="^text must not be blank$"):
            await teams.asend_alert("user", text)
        db.get_sessions.assert_not_called()
        assert teams._config is None
    finally:
        env.stop()


def _build_teams_interface(env=None):
    """MagicMock(spec=BaseDb) so ``isinstance(db, BaseDb)`` succeeds without
    implementing BaseDb's ~50 abstract methods."""
    from unittest.mock import patch as _patch

    from agno.os.interfaces.msteams import MSTeams

    fake_db = MagicMock(spec=BaseDb)
    stub_agent = SimpleNamespace(id="agent-1", name="Stub", db=fake_db)
    env_patch = _patch.dict(
        "os.environ",
        {
            "MICROSOFT_APP_ID": "app-id",
            "MICROSOFT_APP_PASSWORD": "secret",
            "MICROSOFT_APP_TENANT_ID": "tenant",
            **(env or {}),
        },
        clear=True,
    )
    env_patch.start()
    return MSTeams(agent=stub_agent), stub_agent, env_patch


def _make_session_with_ref(service_url="https://svc", conv_id="conv-1"):
    return {
        "session_id": "s-1",
        "session_data": {
            "msteams_conversation_ref": {
                "service_url": service_url,
                "conversation_id": conv_id,
                "bot_identity": {"id": "28:app-id", "name": "Bot"},
            }
        },
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        "success",
        "create-403",
        "first-403",
        "first-404",
        "refresh-403",
        "save-error",
        "other-bot",
        "http",
        "bypass",
        "off",
        "same-host",
    ],
)
async def test_create_chat_alert(mode, tmp_path, caplog):
    import json

    import httpx

    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams
    from agno.session.agent import AgentSession

    db = SqliteDb(db_file=str(tmp_path / "alert.db"))
    bot = {"id": "28:other" if mode == "other-bot" else "28:app-id"}
    address = {
        "service_url": "http://svc" if mode == "http" else "https://svc",
        "tenant_id": "tenant",
        "aad_object_id": "oid",
        "bot_identity": bot,
    }
    db.upsert_session(
        AgentSession(
            session_id="session",
            agent_id="agent",
            user_id="principal",
            session_data={"msteams_address": address, "keep": True},
        )
    )
    sent = []
    request_paths = []
    returned = "https://svc/region" if mode == "same-host" else "https://different.example"
    first_rejection = int(mode.split("-")[1]) if mode.startswith("first-") else None
    token_path = "/tenant/oauth2/v2.0/token"

    def connector(request):
        request_paths.append((request.url.host, request.url.path))
        if request.url.host == "login.microsoftonline.com":
            if mode == "refresh-403" and sent:
                return httpx.Response(403)
            return httpx.Response(
                200, json={"access_token": "synthetic", "expires_in": 0 if mode == "refresh-403" else 3600}
            )
        body = json.loads(request.content)
        sent.append((request.url.host, request.url.path, body))
        assert request.headers["Authorization"] == "Bearer synthetic"
        if request.url.path == "/v3/conversations":
            return (
                httpx.Response(403)
                if mode == "create-403"
                else httpx.Response(201, json={"id": "new-chat", "serviceUrl": returned})
            )
        if first_rejection and len(sent) == 2:
            return httpx.Response(first_rejection)
        return httpx.Response(201, json={"id": "activity"})

    transport = httpx.MockTransport(connector)
    async_client = httpx.AsyncClient
    env = (
        {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}
        if mode == "bypass"
        else {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "synthetic", "MICROSOFT_APP_TENANT_ID": "tenant"}
    )

    async def send():
        return await teams.asend_alert("principal", "alert", create_chat=mode != "off")

    def persisted():
        return db.get_session("session", SessionType.AGENT).session_data

    from agno.db.base import SessionType

    with (
        patch.dict("os.environ", env, clear=True),
        patch("httpx.AsyncClient", side_effect=lambda **options: async_client(transport=transport, **options)),
    ):
        teams = MSTeams(agent=SimpleNamespace(id="agent", db=db))
        if mode in {"other-bot", "http", "bypass", "off"}:
            assert await send() is False
            assert not request_paths
            return
        if mode == "refresh-403":
            with pytest.raises(httpx.HTTPStatusError) as exc:
                await send()
            assert exc.value.response.status_code == 403 and exc.value.request.url.path == token_path
            assert request_paths == [
                ("login.microsoftonline.com", token_path),
                ("svc", "/v3/conversations"),
                ("login.microsoftonline.com", token_path),
            ]
            assert "msteams_conversation_ref" not in persisted()
            return
        if mode == "create-403":
            assert await send() is False
            assert len(sent) == 1
            assert "msteams_conversation_ref" not in persisted()
            return
        if mode == "save-error":
            with patch.object(db, "upsert_session", side_effect=RuntimeError("private-error")):
                assert await send() is True
            assert "RuntimeError" in caplog.text and "private-error" not in caplog.text
            assert "msteams_conversation_ref" not in persisted()
            return
        if first_rejection:
            assert await send() is False
            assert "msteams_conversation_ref" not in persisted()
        assert await send() is True
        assert await send() is True
        assert sum(path == "/v3/conversations" for _, path, _ in sent) == (2 if first_rejection else 1)
    assert sent[0][2] == {
        "isGroup": False,
        "bot": bot,
        "members": [{"id": "oid"}],
        "channelData": {"tenant": {"id": "tenant"}},
    }
    assert all(host == "svc" for host, _, _ in sent)
    expected_path = (
        "/region/v3/conversations/new-chat/activities"
        if mode == "same-host"
        else "/v3/conversations/new-chat/activities"
    )
    assert all(
        path == expected_path and payload["from"] == bot for _, path, payload in sent if path != "/v3/conversations"
    )
    assert persisted()["keep"] is True
    assert persisted()["msteams_conversation_ref"]["recipient"] == {"tenant_id": "tenant", "aad_object_id": "oid"}


# === Happy path ===


@pytest.mark.asyncio
async def test_send_alert_delivers_when_ref_saved():
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(return_value=[_make_session_with_ref()])
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="Regulatory update: ...")
        assert ok is True
        mock_send.assert_awaited_once()
        kwargs = mock_send.call_args.kwargs
        assert kwargs["service_url"] == "https://svc"
        assert kwargs["conversation_id"] == "conv-1"
        assert kwargs["message"] == "Regulatory update: ..."
        assert kwargs["bot_identity"] == {"id": "28:app-id", "name": "Bot"}
        # No reply_to_activity_id — proactive messages must not be thread replies
        assert kwargs.get("reply_to_activity_id") is None
    finally:
        env_patch.stop()


# === Missing ref / no history ===


@pytest.mark.parametrize("blocking", [False, True], ids=["async", "blocking"])
@pytest.mark.parametrize("create_chat", [False, True], ids=["saved-chat-only", "create-chat"])
def test_unmounted_alert_without_trusted_destination_does_not_require_credentials(tmp_path, blocking, create_chat):
    import asyncio

    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams

    db = SqliteDb(db_file=str(tmp_path / "no-destination.db"))
    with patch.dict("os.environ", {}, clear=True):
        teams = MSTeams(agent=SimpleNamespace(id="agent-1", db=db))

        def send():
            if blocking:
                return teams.send_alert("user-1", "hi", create_chat=create_chat)
            return asyncio.run(teams.asend_alert("user-1", "hi", create_chat=create_chat))

        assert send() is False
        _write_session(db, "s-1", 1_700_000_000, conv_id="conv-1")
        assert send() is False  # The saved ref cannot be trusted without a configured bot ID.

        with patch.dict("os.environ", {"MICROSOFT_APP_ID": "app-id"}):
            with pytest.raises(ValueError, match="MICROSOFT_APP_PASSWORD"):
                send()


@pytest.mark.asyncio
async def test_send_alert_returns_false_when_no_sessions():
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(return_value=[])
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="never-chatted", text="hi")
        assert ok is False
        mock_send.assert_not_called()
    finally:
        env_patch.stop()


@pytest.mark.asyncio
async def test_send_alert_returns_false_when_session_has_no_ref():
    teams, agent, env_patch = _build_teams_interface()
    try:
        stale_session = {"session_id": "s-old", "session_data": {"other": "keys"}}
        agent.db.get_sessions = MagicMock(return_value=[stale_session])
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="hi")
        assert ok is False
        mock_send.assert_not_called()
    finally:
        env_patch.stop()


# === Which session's reference an alert uses ===


def _conv_ref(conv_id):
    return {"service_url": "https://svc", "conversation_id": conv_id, "bot_identity": {"id": "28:app-id"}}


def _write_session(db, session_id, created_at, conv_id=None, updated_at=None):
    from agno.session.agent import AgentSession

    db.upsert_sessions(
        [
            AgentSession(
                session_id=session_id,
                user_id="user-1",
                agent_id="agent-1",
                created_at=created_at,
                updated_at=created_at if updated_at is None else updated_at,
                session_data={"msteams_conversation_ref": _conv_ref(conv_id)} if conv_id else None,
            )
        ],
        preserve_updated_at=True,
    )


@pytest.mark.asyncio
async def test_alert_uses_the_newest_session_that_carries_a_ref(tmp_path):
    """`/new` starts a session with no conversation reference on it. Until the
    user's next message the only reference that can be delivered to sits on the
    session before it."""
    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams

    db = SqliteDb(db_file=str(tmp_path / "alerts.db"))
    stub_agent = SimpleNamespace(id="agent-1", name="Stub", db=db)
    send_target = "agno.os.interfaces.msteams.msteams.send_teams_message_async"

    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        teams = MSTeams(agent=stub_agent)

        _write_session(db, "teams:agent-1:user-1", 1_700_000_000, conv_id="conv-A")
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="one") is True
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-A"

        # `/new`: newest session, and it carries no reference yet
        _write_session(db, "teams:agent-1:user-1:0a1b2c3d", 1_700_000_060)
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="two") is True
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-A"

        # the user's next inbound message lands a reference on the new session
        _write_session(db, "teams:agent-1:user-1:0a1b2c3d", 1_700_000_060, conv_id="conv-B")
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="three") is True
        # the ref moved with the conversation; it did not stay pinned to the old one
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-B"

        # a user with no reference anywhere is still False, with nothing sent
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-2", text="four") is False
        mock_send.assert_not_called()


@pytest.mark.asyncio
async def test_alert_orders_candidates_by_created_at_not_updated_at(tmp_path):
    """Any save on an older session rewrites its updated_at. Ordering the
    candidates on that would resurrect its reference over the current one's."""
    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams

    db = SqliteDb(db_file=str(tmp_path / "alerts_order.db"))
    stub_agent = SimpleNamespace(id="agent-1", name="Stub", db=db)

    # Older session, but written to most recently.
    _write_session(db, "teams:agent-1:user-1", 1_700_000_000, conv_id="conv-A", updated_at=1_700_000_900)
    _write_session(db, "teams:agent-1:user-1:0a1b2c3d", 1_700_000_060, conv_id="conv-B")

    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        teams = MSTeams(agent=stub_agent)
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="hi") is True

    assert mock_send.call_args.kwargs["conversation_id"] == "conv-B"


# === Guardrails: no DB / lookup errors / async DB ===


@pytest.mark.asyncio
async def test_send_alert_returns_false_when_entity_has_no_db():
    from unittest.mock import patch as _patch

    from agno.os.interfaces.msteams import MSTeams

    stub_agent = SimpleNamespace(id="agent-1", name="Stub", db=None)
    with _patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        teams = MSTeams(agent=stub_agent)
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="hi")
        assert ok is False
        mock_send.assert_not_called()


@pytest.mark.asyncio
async def test_send_alert_swallows_lookup_errors(caplog):
    """A clean boolean, so a batch of alerts does not abort mid-way."""
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(side_effect=RuntimeError("https://example.com/doc?sig=SECRET123"))
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="hi")
        assert ok is False
        mock_send.assert_not_called()
        assert "RuntimeError" in caplog.text
        assert "SECRET123" not in caplog.text
    finally:
        env_patch.stop()


# === Team / Workflow entity binding ===


@pytest.mark.asyncio
async def test_send_alert_works_with_team_entity():
    from unittest.mock import patch as _patch

    from agno.os.interfaces.msteams import MSTeams

    fake_db = MagicMock(spec=BaseDb)
    fake_db.get_sessions = MagicMock(return_value=[_make_session_with_ref()])
    stub_team = SimpleNamespace(id="team-1", name="Squad", db=fake_db)
    with _patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        teams = MSTeams(team=stub_team)
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="alert")
        assert ok is True
        mock_send.assert_awaited_once()


@pytest.mark.asyncio
async def test_send_alert_works_with_workflow_entity():
    from unittest.mock import patch as _patch

    from agno.os.interfaces.msteams import MSTeams

    fake_db = MagicMock(spec=BaseDb)
    fake_db.get_sessions = MagicMock(return_value=[_make_session_with_ref()])
    stub_wf = SimpleNamespace(id="wf-1", name="Nightly", db=fake_db)
    with _patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        teams = MSTeams(workflow=stub_wf)
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="alert")
        assert ok is True
        mock_send.assert_awaited_once()


# === AsyncBaseDb path — asend_alert must await get_sessions when the db is async ===


@pytest.mark.asyncio
async def test_send_alert_awaits_async_db():
    from unittest.mock import patch as _patch

    from agno.db.base import AsyncBaseDb
    from agno.os.interfaces.msteams import MSTeams

    fake_async_db = MagicMock(spec=AsyncBaseDb)
    fake_async_db.get_sessions = AsyncMock(return_value=[_make_session_with_ref()])
    stub_agent = SimpleNamespace(id="agent-1", name="Stub", db=fake_async_db)
    with _patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        teams = MSTeams(agent=stub_agent)
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="hi")
        assert ok is True
        fake_async_db.get_sessions.assert_awaited_once()
        mock_send.assert_awaited_once()


# === Constructor validation ===


def test_microsoft_teams_requires_entity():
    from agno.os.interfaces.msteams import MSTeams

    with pytest.raises(ValueError, match="requires an agent, team, or workflow"):
        MSTeams()


# === send_alert — blocking wrapper around asend_alert ===


def test_sync_send_alert_delegates_to_async():
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(return_value=[_make_session_with_ref()])
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = teams.send_alert(user_id="user-1", text="sync alert")
        assert ok is True
        mock_send.assert_awaited_once()
    finally:
        env_patch.stop()


@pytest.mark.asyncio
async def test_sync_send_alert_rejects_running_loop_without_starting_work():
    teams, agent, env_patch = _build_teams_interface()
    try:
        with patch.object(teams, "asend_alert", new_callable=AsyncMock) as send:
            with pytest.raises(
                RuntimeError, match="send_alert cannot be called from a running event loop; await asend_alert instead"
            ):
                teams.send_alert("user-1", "hello")
            send.assert_not_called()
    finally:
        env_patch.stop()


def test_sync_send_alert_returns_false_on_missing_session():
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(return_value=[])
        ok = teams.send_alert(user_id="user-1", text="hi")
        assert ok is False
    finally:
        env_patch.stop()


# === Bot-token reuse across alerts ===


def _counting_post(token_fetches, activity_posts):
    """Stand in for the token endpoint and the Bot Connector, counting logins."""
    import httpx

    async def fake_post(self, url, data=None, headers=None, json=None):
        url_s = str(url)
        req = httpx.Request("POST", url_s)
        if "login.microsoftonline.com" in url_s:
            token_fetches.append(url_s)
            return httpx.Response(200, request=req, json={"access_token": "tok", "expires_in": 3600})
        activity_posts.append(json)
        return httpx.Response(201, request=req, json={"id": "out-1"})

    return fake_post


@pytest.mark.asyncio
async def test_two_alerts_reuse_one_bot_token():
    """The cached token lives on MSTeamsConfig, so a per-call config re-authenticates."""
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(return_value=[_make_session_with_ref()])
        token_fetches: list = []
        activity_posts: list = []
        with patch("httpx.AsyncClient.post", new=_counting_post(token_fetches, activity_posts)):
            assert await teams.asend_alert(user_id="user-1", text="one") is True
            assert await teams.asend_alert(user_id="user-1", text="two") is True
        assert len(activity_posts) == 2
        assert len(token_fetches) == 1
    finally:
        env_patch.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("json_data", [False, True])
async def test_alert_finds_personal_ref_beyond_sixty_newer_sessions(tmp_path, json_data):
    import json

    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams

    db = SqliteDb(db_file=str(tmp_path / "paged.db"))
    _write_session(db, "msteams:agent-1:personal:user-1", 100, conv_id="personal")
    for i in range(60):
        _write_session(db, f"msteams:agent-1:channel-{i}:user-1", 200 + i)
    original_get = db.get_sessions

    def get_sessions(**kwargs):
        assert kwargs["limit"] == 50
        assert kwargs["deserialize"] is False
        rows, total = original_get(**kwargs)
        if json_data:
            for row in rows:
                row["session_data"] = json.dumps(row["session_data"])
        return rows, total

    with (
        patch.object(db, "get_sessions", side_effect=get_sessions) as lookup,
        patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        interface = MSTeams(agent=SimpleNamespace(id="agent-1", db=db))
        from agno.os.interfaces.msteams.helpers import MSTeamsConfig

        interface._config = MSTeamsConfig(app_id="app-id", app_password="synthetic", tenant_id="tenant")
        assert await interface.asend_alert("user-1", "hello") is True
        assert [call.kwargs["page"] for call in lookup.call_args_list] == [1, 2]
        assert send.call_args.kwargs["conversation_id"] == "personal"


def test_two_sync_alerts_reuse_one_bot_token():
    """Same for the sync wrapper — it shares the interface's config too."""
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(return_value=[_make_session_with_ref()])
        token_fetches: list = []
        activity_posts: list = []
        with patch("httpx.AsyncClient.post", new=_counting_post(token_fetches, activity_posts)):
            assert teams.send_alert(user_id="user-1", text="one") is True
            assert teams.send_alert(user_id="user-1", text="two") is True
        assert len(activity_posts) == 2
        assert len(token_fetches) == 1
    finally:
        env_patch.stop()
