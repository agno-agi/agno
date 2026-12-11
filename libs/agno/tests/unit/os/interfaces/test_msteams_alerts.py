import asyncio
import json
import os
import runpy
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

import pytest

# The Teams SDK loads a .env from the working directory when it is first imported; these tests must not read one
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
pytest.importorskip("microsoft_teams.apps", reason="microsoft-teams-apps not installed")
os.environ.pop("PYTHON_DOTENV_DISABLED")

import httpx
import httpx2
from fastapi import APIRouter

from agno.db.base import AsyncBaseDb, BaseDb
from agno.db.mysql import MySQLDb
from agno.db.sqlite import SqliteDb
from agno.os.interfaces.msteams import MSTeams, MSTeamsAlertError
from agno.os.interfaces.msteams.router import attach_routes
from agno.session.agent import AgentSession

from .test_msteams_helpers import teams_credentials, teams_http

_SEND = "agno.os.interfaces.msteams.msteams.send_teams_message_async"


def _session_with_ref():
    return {
        "session_id": "s-1",
        "session_data": {
            "msteams_conversation_ref": {
                "service_url": "https://svc",
                "conversation_id": "conv-1",
                "bot_identity": {"id": "28:bot", "name": "Bot"},
            }
        },
    }


def _stub(db=None):
    """An entity with a session store; MagicMock(spec=BaseDb) passes isinstance without BaseDb's abstract methods."""
    if db is None:
        db = MagicMock(spec=BaseDb)
        db.get_sessions.return_value = [_session_with_ref()]
    return SimpleNamespace(id="agent-1", name="Stub", db=db)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["delivered", "shutdown", "failed", "maybe-delivered"])
async def test_proactive_cookbook_lifespan(outcome, monkeypatch, capsys):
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
    failures = {
        "failed": MSTeamsAlertError("private failure detail", maybe_delivered=False),
        "maybe-delivered": MSTeamsAlertError("private failure detail", maybe_delivered=True),
    }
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
    assert ("Proactive alert delivery failed; stopping." in output) is (outcome == "failed")
    assert ("Proactive alert may have been delivered; not sending it again." in output) is (
        outcome == "maybe-delivered"
    )
    assert "[demo]" not in output


def test_multiple_bots_cookbook_names_a_missing_variable():
    cookbook = Path(__file__).resolve().parents[6] / "cookbook/05_agent_os/33_msteams/multiple_bots.py"
    with (
        patch.dict("os.environ", {}, clear=True),
        patch("agno.os.AgentOS"),
        patch("agno.db.sqlite.SqliteDb"),
        pytest.raises(ValueError, match="^BASIC_MICROSOFT_APP_ID is required for this example$"),
    ):
        runpy.run_path(str(cookbook))


@pytest.mark.asyncio
@pytest.mark.parametrize("has_db", [True, False])
async def test_blank_alert_is_rejected_before_any_lookup(has_db):
    entity = _stub()
    db = entity.db
    if not has_db:
        entity.db = None
    with teams_credentials():
        teams = MSTeams(agent=entity)
        with pytest.raises(ValueError, match="^text must not be blank$"):
            await teams.asend_alert("user", " \t\n")
    db.get_sessions.assert_not_called()
    assert teams._config is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,async_db", [("agent", False), ("team", False), ("workflow", False), ("agent", True)])
async def test_send_alert_delivers_to_the_saved_personal_chat(kind, async_db):
    db = MagicMock(spec=AsyncBaseDb if async_db else BaseDb)
    db.get_sessions = (AsyncMock if async_db else MagicMock)(return_value=[_session_with_ref()])
    with teams_credentials(), patch(_SEND, new_callable=AsyncMock) as send:
        assert await MSTeams(**{kind: _stub(db)}).asend_alert(user_id="user-1", text="Regulatory update: ...") is True
    if async_db:
        db.get_sessions.assert_awaited_once()
    send.assert_awaited_once()
    kwargs = send.call_args.kwargs
    assert kwargs["service_url"] == "https://svc"
    assert kwargs["conversation_id"] == "conv-1"
    assert kwargs["message"] == "Regulatory update: ..."
    assert kwargs["bot_identity"] == {"id": "28:bot", "name": "Bot"}
    assert kwargs["proactive"] is True
    # Proactive messages must not be thread replies
    assert kwargs.get("reply_to_activity_id") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "total,pages,log_line",
    [
        (0, 1, "MSTeams: alert lookup found no sessions for this user"),
        (1, 1, "MSTeams: alert lookup found sessions but no personal-chat reference"),
        (500, 5, "MSTeams: alert lookup found sessions but no personal-chat reference"),
        ("no store", 0, ""),
    ],
)
async def test_an_alert_with_no_reachable_chat_returns_false_and_sends_nothing(total, pages, log_line, caplog):
    # A clean boolean, so a batch of alerts does not abort mid-way
    db = MagicMock(spec=BaseDb)
    if isinstance(total, int):
        db.get_sessions.return_value = ([{"session_data": {}}] * min(total, 50), total)
    entity = SimpleNamespace(id="agent-1", name="Stub", db=None if total == "no store" else db)
    with teams_credentials(), patch(_SEND, new_callable=AsyncMock) as send:
        assert await MSTeams(agent=entity).asend_alert(user_id="private-user-fixture", text="hi") is False
    send.assert_not_called()
    assert [call.kwargs["page"] for call in db.get_sessions.call_args_list] == list(range(1, pages + 1))
    assert log_line in caplog.text
    assert "private-user-fixture" not in caplog.text
    assert "SECRET123" not in caplog.text


def _conv_ref(conv_id):
    return {"service_url": "https://svc", "conversation_id": conv_id, "bot_identity": {"id": "28:bot"}}


def _write_session(db, session_id, created_at, conv_id=None, updated_at=None):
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
    db = SqliteDb(db_file=str(tmp_path / "alerts.db"))
    send_target = _SEND

    with teams_credentials():
        teams = MSTeams(agent=_stub(db))

        _write_session(db, "msteams:agent-1:conv-A", 1_700_000_000, conv_id="conv-A")
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="one") is True
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-A"

        # `/new`: newest session, and it carries no reference yet
        _write_session(db, "msteams:agent-1:conv-A:0a1b2c3d", 1_700_000_060)
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="two") is True
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-A"

        # the user's next inbound message lands a reference on the new session
        _write_session(db, "msteams:agent-1:conv-A:0a1b2c3d", 1_700_000_060, conv_id="conv-B")
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="three") is True
        # the ref moved with the conversation; it did not stay pinned to the old one
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-B"

        # any save rewrites updated_at, so a later save on the old session must not resurrect its reference
        _write_session(db, "msteams:agent-1:conv-A", 1_700_000_000, conv_id="conv-A", updated_at=1_700_000_900)
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-1", text="again") is True
        assert mock_send.call_args.kwargs["conversation_id"] == "conv-B"

        # a user with no reference anywhere is still False, with nothing sent
        with patch(send_target, new_callable=AsyncMock) as mock_send:
            assert await teams.asend_alert(user_id="user-2", text="four") is False
        mock_send.assert_not_called()


def _alert_failure(failure):
    def handle(request):
        if failure == "never-connected":
            raise httpx2.ConnectError("no route", request=request)
        if failure == "late-timeout":
            raise httpx2.ReadTimeout("timeout", request=request)
        # A token or lookup failure never reaches this point
        return httpx2.Response(502 if failure == "server-error" else 403)

    return handle


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure,maybe_delivered",
    [
        # Teams refused it, or it never left: safe to send again
        ("refused", False),
        ("never-connected", False),
        ("token", False),
        ("lookup", False),
        # It may be in the chat already: sending it again could post it twice
        ("server-error", True),
        ("late-timeout", True),
    ],
)
async def test_a_failed_alert_raises_one_error_that_says_whether_it_may_have_arrived(failure, maybe_delivered):
    entity = _stub()
    if failure == "lookup":
        entity.db.get_sessions.side_effect = RuntimeError("https://example.com/doc?sig=SECRET123")

    async def refused_token(self, url, data=None, **kwargs):
        return httpx.Response(401, request=httpx.Request("POST", str(url)))

    with (
        teams_credentials(),
        teams_http(*[_alert_failure(failure)] * 4, real_token=failure == "token"),
        patch("httpx.AsyncClient.post", new=refused_token),
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        with pytest.raises(MSTeamsAlertError) as raised:
            await MSTeams(agent=entity).asend_alert("user-1", "hello")
    assert raised.value.maybe_delivered is maybe_delivered
    # The cause is kept for the caller; the message itself carries no ids or URLs
    assert raised.value.__cause__ is not None
    assert "SECRET123" not in str(raised.value)


def test_an_interface_requires_an_entity():
    with pytest.raises(ValueError, match="requires an agent, team, or workflow"):
        MSTeams()
    with teams_credentials(), pytest.raises(ValueError, match="agent, team, or workflow"):
        attach_routes(APIRouter())


@pytest.mark.asyncio
async def test_sync_send_alert_rejects_running_loop_without_starting_work():
    with teams_credentials():
        teams = MSTeams(agent=_stub())
    with patch.object(teams, "asend_alert", new_callable=AsyncMock) as send:
        with pytest.raises(
            RuntimeError, match="send_alert cannot be called from a running event loop; await asend_alert instead"
        ):
            teams.send_alert("user-1", "hello")
    send.assert_not_called()


def _counting_token_post(token_fetches):
    """Stand in for the token endpoint, counting logins."""

    async def fake_post(self, url, data=None, **kwargs):
        token_fetches.append(str(url))
        return httpx.Response(
            200, request=httpx.Request("POST", str(url)), json={"access_token": "tok", "expires_in": 3600}
        )

    return fake_post


@pytest.mark.parametrize("sync", [False, True])
def test_two_alerts_reuse_one_bot_token(sync):
    """The cached token lives on MSTeamsConfig, so a per-call config re-authenticates; the sync wrapper shares it."""
    with teams_credentials():
        teams = MSTeams(agent=_stub())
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


@pytest.mark.asyncio
async def test_alert_finds_the_personal_chat_past_hundreds_of_newer_sessions_in_one_read(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "many.db"))
    _write_session(db, "msteams:agent-1:personal", 100, conv_id="personal")
    # API runs and other sessions of the same user and agent, all newer than the chat
    for i in range(262):
        _write_session(db, f"api-session-{i}", 200 + i)
    with (
        patch.object(db, "get_sessions", wraps=db.get_sessions) as lookup,
        patch(_SEND, new_callable=AsyncMock) as send,
    ):
        interface = MSTeams(agent=SimpleNamespace(id="agent-1", db=db))
        interface._config = SimpleNamespace()
        assert await interface.asend_alert("user-1", "hello") is True
    assert send.call_args.kwargs["conversation_id"] == "personal"
    assert lookup.call_count == 1
    assert lookup.call_args.kwargs["filter_expr"] == {
        "op": "STARTSWITH",
        "key": "session_id",
        "value": "msteams:agent-1:",
    }


@pytest.mark.asyncio
async def test_alert_lookup_works_on_a_store_without_the_include_runs_option():
    # MySQL's get_sessions takes no include_runs; autospec raises TypeError if the lookup passes it anyway
    db = create_autospec(MySQLDb, instance=True)
    db.get_sessions.return_value = [_session_with_ref()]
    with teams_credentials(), patch(_SEND, new_callable=AsyncMock) as send:
        assert await MSTeams(agent=SimpleNamespace(id="agent-1", db=db)).asend_alert("user-1", "hello") is True
    send.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("json_data", [False, True])
async def test_alert_finds_personal_ref_beyond_sixty_newer_sessions_off_the_event_loop(tmp_path, json_data):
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
        assert kwargs["include_runs"] is False
        rows, total = original_get(**kwargs)
        if json_data:
            for row in rows:
                row["session_data"] = json.dumps(row["session_data"])
        return rows, total

    with (
        patch.object(db, "get_sessions", side_effect=get_sessions) as lookup,
        patch(_SEND, new_callable=AsyncMock) as send,
    ):
        interface = MSTeams(agent=SimpleNamespace(id="agent-1", db=db))
        interface._config = SimpleNamespace()
        assert await interface.asend_alert("user-1", "hello") is True
        assert [call.kwargs["page"] for call in lookup.call_args_list] == [1, 2]
        assert send.call_args.kwargs["conversation_id"] == "personal"
    assert threading.get_ident() not in db_threads
