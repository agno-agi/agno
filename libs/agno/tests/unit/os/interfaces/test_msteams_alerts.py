from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agno.db.base import BaseDb

from .test_msteams_helpers import teams_http


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["delivered", "shutdown", "failed", "rejected"])
async def test_proactive_cookbook_lifespan(outcome, monkeypatch, capsys):
    import asyncio
    import runpy
    from pathlib import Path

    import httpx2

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
    # A Bot Connector refusal reaches the caller as the SDK's httpx2 error
    rejected = httpx2.HTTPStatusError(
        "private failure detail",
        request=httpx2.Request("POST", "https://svc"),
        response=httpx2.Response(403),
    )
    failures = {"failed": RuntimeError("private failure detail"), "rejected": rejected}
    failing = outcome in failures
    send = AsyncMock(side_effect=[failures[outcome]] if failing else [False, True])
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
    assert delays == ([30] if failing else [30, 15])
    assert send.await_count == (2 if outcome == "delivered" else 1)
    output = capsys.readouterr().out
    assert "private-user-fixture" not in output
    assert "private failure detail" not in output
    assert ("[demo] Proactive alert delivery failed; stopping." in output) is failing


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


# === Happy path ===


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,async_db", [("agent", False), ("team", False), ("workflow", False), ("agent", True)])
async def test_send_alert_delivers_to_the_saved_personal_chat(kind, async_db):
    from agno.db.base import AsyncBaseDb
    from agno.os.interfaces.msteams import MSTeams

    db = MagicMock(spec=AsyncBaseDb if async_db else BaseDb)
    db.get_sessions = (AsyncMock if async_db else MagicMock)(return_value=[_make_session_with_ref()])
    entity = SimpleNamespace(id=f"{kind}-1", name="Stub", db=db)
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        teams = MSTeams(**{kind: entity})
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as mock_send:
            ok = await teams.asend_alert(user_id="user-1", text="Regulatory update: ...")
    assert ok is True
    if async_db:
        db.get_sessions.assert_awaited_once()
    mock_send.assert_awaited_once()
    kwargs = mock_send.call_args.kwargs
    assert kwargs["service_url"] == "https://svc"
    assert kwargs["conversation_id"] == "conv-1"
    assert kwargs["message"] == "Regulatory update: ..."
    assert kwargs["bot_identity"] == {"id": "28:app-id", "name": "Bot"}
    assert kwargs["proactive"] is True
    # No reply_to_activity_id — proactive messages must not be thread replies
    assert kwargs.get("reply_to_activity_id") is None


# === Missing ref / no history ===


@pytest.mark.asyncio
@pytest.mark.parametrize("total,pages", [(0, 1), (1, 1), (500, 5)])
async def test_send_alert_bounds_lookup_and_explains_missing_reference(total, pages, caplog):
    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions.return_value = ([{"session_data": {}}] * min(total, 50), total)
        with patch("agno.os.interfaces.msteams.msteams.send_teams_message_async", new_callable=AsyncMock) as send:
            assert await teams.asend_alert(user_id="private-user-fixture", text="hi") is False
        send.assert_not_called()
        assert [call.kwargs["page"] for call in agent.db.get_sessions.call_args_list] == list(range(1, pages + 1))
        expected = (
            "No sessions for this user" if not total else "Sessions found but no personal-chat reference in lookup"
        )
        assert expected in caplog.text
        assert "private-user-fixture" not in caplog.text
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
async def test_alert_uses_the_newest_created_session_that_carries_a_ref(tmp_path):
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

        # any save rewrites updated_at, so a later save on the old session must not resurrect its reference
        _write_session(db, "teams:agent-1:user-1", 1_700_000_000, conv_id="conv-A", updated_at=1_700_000_900)
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="again") is True
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-B"

        # a user with no reference anywhere is still False, with nothing sent
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-2", text="four") is False
        mock_send.assert_not_called()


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


# === AsyncBaseDb path — asend_alert must await get_sessions when the db is async ===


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


def _counting_token_post(token_fetches):
    """Stand in for the token endpoint, counting logins."""
    import httpx

    async def fake_post(self, url, data=None, **kwargs):
        token_fetches.append(str(url))
        return httpx.Response(
            200, request=httpx.Request("POST", str(url)), json={"access_token": "tok", "expires_in": 3600}
        )

    return fake_post


@pytest.mark.parametrize("sync", [False, True])
def test_two_alerts_reuse_one_bot_token(sync):
    """The cached token lives on MSTeamsConfig, so a per-call config re-authenticates; the sync wrapper shares it."""
    import asyncio

    teams, agent, env_patch = _build_teams_interface()
    try:
        agent.db.get_sessions = MagicMock(return_value=[_make_session_with_ref()])
        token_fetches: list = []
        with (
            patch("httpx.AsyncClient.post", new=_counting_token_post(token_fetches)),
            teams_http(real_token=True) as http,
        ):
            for text in ("one", "two"):
                sent = (
                    teams.send_alert(user_id="user-1", text=text)
                    if sync
                    else asyncio.run(teams.asend_alert(user_id="user-1", text=text))
                )
                assert sent is True
        assert [body["text"] for body in http.bodies] == ["one", "two"]
        assert all(request.headers["Authorization"] == "Bearer tok" for request in http.requests)
        assert len(token_fetches) == 1
    finally:
        env_patch.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("json_data", [False, True])
async def test_alert_finds_personal_ref_beyond_sixty_newer_sessions_off_the_event_loop(tmp_path, json_data):
    import json
    import threading

    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams

    db = SqliteDb(db_file=str(tmp_path / "paged.db"))
    _write_session(db, "msteams:agent-1:personal", 100, conv_id="personal")
    for i in range(60):
        _write_session(db, f"msteams:agent-1:channel-{i}", 200 + i)
    original_get = db.get_sessions
    db_threads = []

    def get_sessions(**kwargs):
        db_threads.append(threading.get_ident())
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
        interface._config = SimpleNamespace(app_id="app-id")
        assert await interface.asend_alert("user-1", "hello") is True
        assert [call.kwargs["page"] for call in lookup.call_args_list] == [1, 2]
        assert send.call_args.kwargs["conversation_id"] == "personal"
    assert threading.get_ident() not in db_threads


# === create_chat: open a personal chat for a checked sender ===

_TEAMS_ENV = {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"}
_ADDRESS = {
    "user_id": "user-1",
    "tenant_id": "tenant",
    "aad_object_id": "sentinel-oid",
    "service_url": "https://svc",
    "bot_identity": {"id": "28:app-id", "name": "Bot"},
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        "off",
        "success",
        "save-fails",
        "first-403",
        "first-404",
        "create-403",
        "create-without-id",
        "other-bot",
        "http",
        "userinfo",
        "other-user",
        "other-host",
        "same-host",
    ],
)
async def test_create_chat_alert(mode, tmp_path, caplog):
    """An alert opens a personal chat only for the address's own user and this bot, and saves it once delivered."""
    import json
    from contextlib import nullcontext

    import httpx2

    from agno.db.base import SessionType
    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams
    from agno.session.agent import AgentSession

    from .test_msteams_security import _debug_logs

    changes = {
        "other-bot": {"bot_identity": {"id": "28:other-app"}},
        "http": {"service_url": "http://svc"},
        "userinfo": {"service_url": "https://user@svc"},
        "other-user": {"user_id": "someone-else"},
    }.get(mode, {})
    db = SqliteDb(db_file=str(tmp_path / "alerts.db"))
    db.upsert_session(
        AgentSession(
            session_id="group",
            user_id="user-1",
            agent_id="agent-1",
            session_data={"kept": True, "msteams_address": {**_ADDRESS, **changes}},
        )
    )
    created_url = {"other-host": "https://other.example/", "same-host": "https://svc/amer/"}.get(mode)

    def route(request):
        if request.url.path.endswith("/v3/conversations"):
            if mode == "create-403":
                return httpx2.Response(403, json={})
            if mode == "create-without-id":
                return httpx2.Response(201, content=b"")
            return httpx2.Response(
                201, json={"id": "a:new-chat", **({"serviceUrl": created_url} if created_url else {})}
            )
        status = {"first-403": 403, "first-404": 404}.get(mode, 201)
        return httpx2.Response(status, json={"id": "sent"} if status < 300 else {})

    saving = patch.object(db, "upsert_session", side_effect=RuntimeError("sentinel-error"))
    with _debug_logs(caplog), patch.dict("os.environ", _TEAMS_ENV, clear=True), teams_http(fallback=route) as http:
        teams = MSTeams(agent=SimpleNamespace(id="agent-1", db=db))
        with saving if mode == "save-fails" else nullcontext():
            first = await teams.asend_alert("user-1", "alert one", create_chat=mode != "off")
        second = await teams.asend_alert("user-1", "alert two", create_chat=mode != "off")

    creates = [request for request in http.requests if request.url.path.endswith("/v3/conversations")]
    messages = [request for request in http.requests if request.url.path.endswith("/activities")]
    delivered = mode in {"success", "save-fails", "other-host", "same-host"}
    assert (first, second) == (delivered, delivered)
    if mode in {"off", "other-bot", "http", "userinfo", "other-user"}:
        assert http.requests == []
    else:
        assert json.loads(creates[0].content) == {
            "isGroup": False,
            "bot": {"id": "28:app-id", "name": "Bot"},
            "members": [{"id": "sentinel-oid"}],
            "channelData": {"tenant": {"id": "tenant"}},
        }
        assert all(request.headers["Authorization"] == "Bearer bot-token" for request in http.requests)
        # A saved chat is reused; a failed first send or save leaves nothing behind, so the next alert creates again
        assert len(creates) == (1 if mode in {"success", "other-host", "same-host"} else 2)
    if delivered:
        assert [json.loads(request.content)["text"] for request in messages] == ["alert one", "alert two"]
        expected_url = "https://svc/amer/" if mode == "same-host" else "https://svc"
        assert str(messages[0].url).startswith(expected_url.rstrip("/") + "/v3/conversations/a:new-chat/activities")
    session = db.get_session("group", SessionType.AGENT)
    assert session.session_data["kept"] is True
    ref = session.session_data.get("msteams_conversation_ref")
    # After a failed save the second alert opens the chat again and saves it
    if delivered:
        assert ref == {
            "service_url": "https://svc/amer/" if mode == "same-host" else "https://svc",
            "conversation_id": "a:new-chat",
            "bot_identity": {"id": "28:app-id", "name": "Bot"},
        }
    else:
        assert ref is None
    if mode == "save-fails":
        assert "RuntimeError" in caplog.text
    assert "sentinel" not in caplog.text


@pytest.mark.parametrize("mode", ["unchecked", "two-senders"])
def test_create_chat_after_runs_reaches_only_the_session_owner(mode, tmp_path):
    """A shared group-chat session keeps its first owner: only that owner's address is stored, and only for checked runs."""
    import json
    from unittest.mock import AsyncMock

    import httpx2
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agno.db.base import SessionType
    from agno.db.sqlite import SqliteDb
    from agno.os.interfaces.msteams import MSTeams
    from agno.run.agent import RunOutput
    from agno.session.agent import AgentSession

    from .test_msteams_router import _BOT_ACCOUNT, _TEAMS_ENV, _mention, _roster, _teams_activity
    from .test_msteams_security import signed_headers

    db = SqliteDb(db_file=str(tmp_path / "group.db"))

    async def run(text, *, session_id, user_id, stream):
        if db.get_session(session_id, SessionType.AGENT) is None:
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
    senders = [("29:sender-a", "oid-a"), ("29:sender-b", "oid-b")]
    accounts = [
        {"id": sender_id, "aadObjectId": oid, "tenantId": "tenant", "userRole": "user", "name": "Member"}
        for sender_id, oid in senders
    ]
    with patch.dict("os.environ", _TEAMS_ENV, clear=True):
        teams = MSTeams(agent=agent, authorize_senders=mode != "unchecked")
        app = FastAPI()
        app.include_router(teams.get_router())

    def route(request):
        if request.url.path.endswith("/v3/conversations"):
            return httpx2.Response(201, json={"id": "a:new-chat"})
        return _roster(*accounts)(request)

    with signed_headers() as headers, TestClient(app) as client, teams_http(fallback=route) as http:
        for index, (sender_id, oid) in enumerate(senders):
            activity = _teams_activity(f"m{index}", chat="groupChat", text="<at>Bot</at> hello", entities=_mention())
            activity["from"] = {"id": sender_id, "aadObjectId": oid}
            assert client.post("/msteams/messages", json=activity, headers=headers).status_code == 200
        assert agent.arun.await_count == 2
        owner = "oid-a" if mode == "unchecked" else "tenant:oid-a"
        other = "oid-b" if mode == "unchecked" else "tenant:oid-b"
        assert teams.send_alert(owner, "for a", create_chat=True) is (mode == "two-senders")
        assert teams.send_alert(other, "for b", create_chat=True) is False
    creates = [
        json.loads(request.content) for request in http.requests if request.url.path.endswith("/v3/conversations")
    ]
    assert [body["members"] for body in creates] == ([[{"id": "oid-a"}]] if mode == "two-senders" else [])
    (session,) = db.get_sessions(session_type=SessionType.AGENT, deserialize=False)[0]
    address = (session["session_data"] or {}).get("msteams_address")
    assert session["user_id"] == owner
    assert address == (
        None
        if mode == "unchecked"
        else {
            "user_id": "tenant:oid-a",
            "tenant_id": "tenant",
            "aad_object_id": "oid-a",
            "service_url": "https://svc/",
            "bot_identity": _BOT_ACCOUNT,
        }
    )
