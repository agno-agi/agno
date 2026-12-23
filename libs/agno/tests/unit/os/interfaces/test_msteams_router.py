import asyncio
import base64
import json
import logging
import os
import re
import runpy
import threading
from contextlib import asynccontextmanager, contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest

# The Teams SDK loads a .env from the working directory when it is first imported; these tests must not read one
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
pytest.importorskip("microsoft_teams.apps", reason="microsoft-teams-apps not installed")
os.environ.pop("PYTHON_DOTENV_DISABLED")

import httpx
import httpx2
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from agno.agent import Agent, RemoteAgent
from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.db.sqlite import SqliteDb
from agno.exceptions import RunCancelledException
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.openai import OpenAIResponses
from agno.models.response import ModelResponse, ToolExecution
from agno.os.interfaces.msteams import MSTeams, helpers
from agno.os.interfaces.msteams import router as router_module
from agno.os.interfaces.msteams.formatting import format_reasoning
from agno.os.interfaces.msteams.router import attach_routes
from agno.os.interfaces.msteams.security import _VerifiedToken
from agno.os.interfaces.msteams.state import MSTeamsState, resolve_session_config
from agno.remote.base import RemoteDb
from agno.run.agent import RunContentEvent, RunErrorEvent, RunOutput, ToolCallStartedEvent
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.run.team import RunContentEvent as TeamRunContentEvent
from agno.run.team import TeamRunOutput
from agno.run.team import ToolCallStartedEvent as TeamToolCallStartedEvent
from agno.run.workflow import (
    StepStartedEvent,
    WorkflowCancelledEvent,
    WorkflowCompletedEvent,
    WorkflowErrorEvent,
    WorkflowPausedEvent,
    WorkflowRunOutput,
)
from agno.session.agent import AgentSession
from agno.team import Team
from agno.utils import log
from agno.workflow import Step, StepOutput, Workflow

from .test_msteams_helpers import debug_logs, sent, teams_credentials, teams_http
from .test_msteams_helpers import streaming as streaming_http

_TYPING = "agno.os.interfaces.msteams.router.typing_indicator_async"
_SEND = "agno.os.interfaces.msteams.router.send_teams_message_async"
_ERROR = "Sorry, there was an error processing your message. Please try again later."
_APPROVAL = "This request needs an approval step, which isn't available in Microsoft Teams yet."
_UNREADABLE = "I couldn't read that file. Please attach a fresh copy from your device in this chat."
_ARCHIVE = "I can't read ZIP or other archive files. Please send the files inside instead."
_SECRET_URL = "https://example.com/doc?sig=SECRET123"


def _entity(content="ok", **fields):
    """An entity stub whose run returns `content`."""
    return SimpleNamespace(
        **{
            "id": "agent",
            "name": "Agent",
            "db": None,
            "arun": AsyncMock(return_value=RunOutput(run_id="run", content=content)),
            **fields,
        }
    )


def _activity(**overrides):
    return {
        "type": "message",
        "id": "request",
        "text": "hello",
        "serviceUrl": "https://svc",
        "from": {"id": "u"},
        "recipient": {"id": "28:bot", "name": "Bot"},
        "conversation": {"id": "c", "conversationType": "personal"},
        **overrides,
    }


def _mentions(*people):
    return [{"type": "mention", "text": f"<at>{name}</at>", "mentioned": {"id": person}} for person, name in people]


@contextmanager
def _webhook(agent=None, team=None, workflow=None, **options):
    """A client for an interface with no credentials and the bypass flag, the only shape the bypass applies to.

    The webhook reads the flag on each request, so it stays set until the block ends.
    """
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True):
        router = APIRouter()
        attach_routes(router, agent=agent, team=team, workflow=workflow, **options)
        app = FastAPI()
        app.include_router(router)
        yield TestClient(app)


@contextmanager
def _chat(entity, kind="agent", **options):
    """`_webhook` with typing quiet and the bot's messages captured."""
    with (
        _webhook(**{kind: entity}, **options) as client,
        patch(_TYPING, new_callable=AsyncMock),
        patch(_SEND, new_callable=AsyncMock) as send,
    ):
        yield client, send


def _post(entity, activity=None, kind="agent", **options):
    """Post one message; return the texts the bot sent."""
    with _chat(entity, kind, **options) as (client, send):
        assert client.post("/messages", json=activity or _activity()).status_code == 200
    return [call.args[2] for call in send.call_args_list]


class _ReplyModel(Model):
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


def _run_streamed(entity, events, activity=None, typing=None):
    """Post one message to an interface whose entity streams `events` (a list, or an async generator function), and
    return the requests Teams got."""

    def arun(*args, stream=False, **kwargs):
        assert stream is True and kwargs["stream_events"] is True
        # Agents and teams also yield their run output; a workflow's last event ends its run
        assert kwargs.get("yield_run_output") is (None if isinstance(entity, Workflow) else True)
        if callable(events):
            return events()

        async def run():
            for event in events:
                yield event

        return run()

    kind = "team" if isinstance(entity, Team) else "workflow" if isinstance(entity, Workflow) else "agent"
    with (
        _webhook(**{kind: entity}) as client,
        patch.object(entity, "arun", side_effect=arun),
        patch(_TYPING, typing or AsyncMock()),
        streaming_http() as (_, http),
    ):
        assert client.post("/messages", json=activity or _activity()).status_code == 200
    return sent(http)


def _router_asyncio(**overrides):
    """The router's `asyncio`, with `sleep` or `create_task` replaced."""
    names = {
        "sleep": asyncio.sleep,
        "create_task": asyncio.create_task,
        "CancelledError": asyncio.CancelledError,
        "Lock": asyncio.Lock,
        "timeout": asyncio.timeout,
    }
    return SimpleNamespace(**{**names, **overrides})


@pytest.mark.parametrize("text", ["hello", "/new"])
def test_sync_session_db_calls_run_off_event_loop(text):
    loop_threads, db_threads = [], []
    db = MagicMock(spec=BaseDb)

    def on_a_db_thread(result):
        def call(*args, **kwargs):
            db_threads.append(threading.get_ident())
            return result

        return call

    async def reply(*args, **kwargs):
        loop_threads.append(threading.get_ident())

    db.get_sessions.side_effect = on_a_db_thread(([], 0))
    db.get_session.side_effect = on_a_db_thread(None)
    db.upsert_session.side_effect = on_a_db_thread(None)
    agent = _entity(db=db)
    with (
        _webhook(agent=agent) as client,
        patch(_TYPING, new_callable=AsyncMock),
        patch(_SEND, side_effect=reply),
    ):
        assert client.post("/messages", json=_activity(text=text)).status_code == 200
    assert len(loop_threads) == 1
    assert db_threads and all(thread != loop_threads[0] for thread in db_threads)
    if text == "/new":
        agent.arun.assert_not_called()
        (reset,) = [call.args[0] for call in db.upsert_session.call_args_list]
        assert reset.session_id.startswith("msteams:agent:c:")
        db.get_session.assert_not_called()
        db.get_sessions.assert_not_called()
    else:
        agent.arun.assert_awaited_once()
        db.upsert_session.assert_not_called()
        db.get_sessions.assert_called_once()


@pytest.mark.parametrize("streaming", [True, False])
@pytest.mark.parametrize("kind", ["agent", "team", "workflow", "no-bot-identity"])
def test_agents_and_teams_stream_their_reply_and_workflows_their_status(kind, streaming):
    member = Agent(id="member", name="Member", model=_ReplyModel(), telemetry=False)
    if kind == "team":
        entity = Team(id="team", model=_ReplyModel(), members=[member], stream=True, telemetry=False)
    elif kind == "workflow":
        entity = Workflow(id="workflow", steps=[Step(name="Reply", agent=member)], stream=True, telemetry=False)
    else:
        entity = Agent(id="agent", model=_ReplyModel(), stream=True, telemetry=False)
    # A message that tags someone streams too: the streamed text carries the tags
    activity = _activity(
        text="hello <at>Ravi</at>",
        **{"from": {"id": "u", "name": "Priti"}},
        entities=[{"type": "mention", "text": "<at>Ravi</at>", "mentioned": {"id": "29:ravi", "name": "Ravi"}}],
    )
    if kind == "no-bot-identity":
        # Every streamed request names the bot
        del activity["recipient"]
    with (
        _webhook(**{kind if kind in ("team", "workflow") else "agent": entity}, streaming=streaming) as client,
        patch(_TYPING, new_callable=AsyncMock),
        streaming_http() as (_, http),
    ):
        assert client.post("/messages", json=activity).status_code == 200
    if kind == "no-bot-identity" or not streaming:
        assert sent(http) == [("message", "final reply")]
    elif kind == "workflow":
        # A workflow shows its running step, then its answer once: its agents' own text stays hidden
        assert sent(http) == [("informative", "Running Reply"), ("streaming", "final reply"), ("final", "final reply")]
    else:
        assert sent(http) == [("streaming", "final reply"), ("final", "final reply")]
        assert all(body["replyToId"] == "request" for body in http.bodies)
    assert entity.stream is True


@pytest.mark.parametrize(
    "ending,expected",
    [
        (WorkflowCompletedEvent(content=None, step_results=[StepOutput(content="Done")]), [("final", "Done")]),
        (WorkflowErrorEvent(error=_SECRET_URL), [("final", _ERROR)]),
        (WorkflowCancelledEvent(), [("final", _ERROR)]),
        (WorkflowPausedEvent(), [("final", _APPROVAL)]),
    ],
    ids=["completed", "error", "cancelled", "paused"],
)
def test_a_streamed_workflow_shows_its_steps_hides_its_agents_and_ends_once(ending, expected):
    workflow = Workflow(id="workflow", steps=[Step(name="Research", agent=Agent(telemetry=False))], telemetry=False)
    events = [StepStartedEvent(step_name="Research"), RunContentEvent(content="inner notes"), ending]
    kinds = _run_streamed(workflow, events)
    assert kinds[0] == ("informative", "Running Research")
    assert kinds[-1:] == expected
    assert all("inner notes" not in (text or "") for _, text in kinds)


def test_a_streamed_workflow_saves_its_session(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "teams.db"))
    step = Step(name="Reply", executor=lambda step_input: StepOutput(content="Done"))
    workflow = Workflow(id="workflow", db=db, steps=[step], telemetry=False)
    with _webhook(workflow=workflow) as client, patch(_TYPING, new_callable=AsyncMock), streaming_http() as (_, http):
        assert client.post("/messages", json=_activity()).status_code == 200
    assert sent(http)[-1] == ("final", "Done")
    (session,) = db.get_sessions(session_type=SessionType.WORKFLOW, deserialize=False)[0]
    assert [run["status"] for run in session["runs"]] == [RunStatus.completed.value]


def test_a_streamed_workflow_answers_with_its_own_result_not_a_nested_workflows():
    ran = []

    def last(step_input):
        ran.append("last")
        return StepOutput(content="Outer answer")

    inner = Workflow(
        id="inner", steps=[Step(name="Inner", executor=lambda step_input: StepOutput(content="Inner answer"))]
    )
    outer = Workflow(
        id="outer", steps=[Step(name="Nested", workflow=inner), Step(name="Last", executor=last)], telemetry=False
    )
    with _webhook(workflow=outer) as client, patch(_TYPING, new_callable=AsyncMock), streaming_http() as (_, http):
        assert client.post("/messages", json=_activity()).status_code == 200
    assert ran == ["last"]
    assert sent(http)[-1] == ("final", "Outer answer")


def test_a_cancelled_streamed_workflow_ends_with_the_error_notice():
    def cancel(step_input):
        raise RunCancelledException("stopped")

    first = Step(name="First", executor=lambda step_input: StepOutput(content="Partial work"))
    workflow = Workflow(id="workflow", steps=[first, Step(name="Cancel", executor=cancel)], telemetry=False)
    with _webhook(workflow=workflow) as client, patch(_TYPING, new_callable=AsyncMock), streaming_http() as (_, http):
        assert client.post("/messages", json=_activity()).status_code == 200
    assert sent(http)[-1] == ("final", _ERROR)


def test_a_team_streams_its_leaders_answer_and_shows_members_tools_as_status():
    team = Team(id="team", members=[Agent(id="researcher", telemetry=False)], telemetry=False)
    events = [
        TeamToolCallStartedEvent(team_id="team", tool=ToolExecution(tool_name="delegate_task_to_member")),
        ToolCallStartedEvent(agent_name="Researcher", tool=ToolExecution(tool_name="search_web")),
        RunContentEvent(agent_name="Researcher", content="member notes"),
        TeamRunContentEvent(team_id="team", parent_run_id="outer", content="nested team text"),
        TeamRunContentEvent(team_id="team", content="Answer"),
        TeamRunOutput(run_id="run", content="Answer"),
    ]
    # Statuses a second apart, as a member's first tool follows the hand-off
    with patch("agno.os.interfaces.msteams.stream._STREAM_INTERVAL_SECONDS", 0):
        sent_requests = _run_streamed(team, events)
    assert sent_requests == [
        ("informative", "Running delegate_task_to_member"),
        ("informative", "Running Researcher: search_web"),
        ("streaming", "Answer"),
        ("final", "Answer"),
    ]


@pytest.mark.parametrize("ending", ["run_error", "paused", "cancelled"])
def test_a_streamed_reply_that_does_not_complete_keeps_its_text_and_ends_with_a_notice(ending, caplog):
    events: list = [RunContentEvent(content="Let me check")]
    if ending == "run_error":
        events.append(RunErrorEvent(run_id="run-7", content=_SECRET_URL, error_type="model_provider_error"))
    else:
        status = RunStatus.paused if ending == "paused" else RunStatus.cancelled
        events.append(RunOutput(run_id="run", status=status, content="Let me check"))
    assert _run_streamed(Agent(id="agent", telemetry=False), events) == [
        ("streaming", "Let me check"),
        ("final", "Let me check"),
        ("message", _APPROVAL if ending == "paused" else _ERROR),
    ]
    if ending == "run_error":
        assert (
            "MSTeams: run did not complete: run_id=run-7, status=ERROR, error_type=model_provider_error" in caplog.text
        )
        assert "SECRET123" not in caplog.text


@pytest.mark.parametrize("content", [None, "", " \n"], ids=["none", "empty", "blank"])
@pytest.mark.parametrize("tool", [True, False], ids=["status", "nothing-shown"])
def test_a_run_with_no_answer_ends_with_one_error_notice_never_the_status(tool, content):
    events: list = [ToolCallStartedEvent(tool=ToolExecution(tool_name="search_web"))] if tool else []
    events.append(RunOutput(run_id="run", content=content))
    expected = (
        [("informative", "Running search_web"), ("streaming", _ERROR), ("final", _ERROR)]
        if tool
        else [("message", _ERROR)]
    )
    assert _run_streamed(Agent(id="agent", telemetry=False), events) == expected


def test_a_streamed_reply_tags_the_sender():
    events = [RunContentEvent(content="Hi @Priti, done"), RunOutput(run_id="run", content="Hi @Priti, done")]
    activity = _activity(**{"from": {"id": "29:priti", "name": "Priti"}})
    assert _run_streamed(Agent(id="agent", telemetry=False), events, activity) == [
        ("streaming", "Hi <at>Priti</at>, done"),
        ("final", "Hi <at>Priti</at>, done"),
    ]


def test_typing_repeats_every_fifteen_seconds_until_the_first_words():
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

    with patch.object(router_module, "asyncio", _router_asyncio(sleep=sleep)):
        kinds = _run_streamed(Agent(id="agent", telemetry=False), events, typing=typing)
    # One typing indicator on arrival, then one every 15 seconds, none after the reply's first words
    assert sleeps[:2] == [15, 15]
    assert typing.await_count == at_first_words["typing"] == 3
    assert kinds == [("streaming", "Hi"), ("final", "Hi")]


def test_typing_resumes_while_a_tool_runs_after_the_reply_has_text():
    typing = AsyncMock()

    async def network_wait():
        for _ in range(5):
            await asyncio.sleep(0)

    async def events():
        await network_wait()
        yield RunContentEvent(content="Let me check.")
        yield ToolCallStartedEvent(tool=ToolExecution(tool_name="search_web"))
        # The tool runs; Teams shows no status once the reply has text
        await network_wait()
        yield RunContentEvent(content=" Found it.")
        await network_wait()
        yield RunOutput(run_id="run", content="Let me check. Found it.")

    kinds = _run_streamed(Agent(id="agent", telemetry=False), events, typing=typing)
    # Once on arrival, and once more while the tool runs after the first words
    assert typing.await_count == 2
    assert kinds[-1] == ("final", "Let me check. Found it.")


def test_a_hung_typing_indicator_never_holds_up_the_reply():
    typing_cancelled = []

    async def hung_typing(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            typing_cancelled.append(True)
            raise

    async def arun(*args, **kwargs):
        # A model call waits on the network, which lets the typing indicator start
        await asyncio.sleep(0)
        return RunOutput(content="ok")

    entity = _entity(arun=AsyncMock(side_effect=arun))
    with (
        _webhook(agent=entity) as client,
        patch(_TYPING, side_effect=hung_typing),
        patch(_SEND, new_callable=AsyncMock) as send,
    ):
        assert client.post("/messages", json=_activity()).status_code == 200
    assert send.call_args.args[2] == "ok"
    assert typing_cancelled


def test_typing_stops_when_a_streamed_reply_cannot_be_set_up():
    tasks = []

    def create_task(coro):
        tasks.append(asyncio.create_task(coro))
        return tasks[-1]

    async def sleep(seconds):
        # The typing loop's wait for its next indicator never ends, so only a cancel finishes the task
        await asyncio.Event().wait()

    agent = Agent(id="agent", telemetry=False)
    # A bot identity without an id cannot open a stream, so the reply fails before the run starts
    with (
        _webhook(agent=agent) as client,
        client,
        patch(_TYPING, new_callable=AsyncMock),
        patch.object(router_module, "asyncio", _router_asyncio(sleep=sleep, create_task=create_task)),
        patch(_SEND, new_callable=AsyncMock) as send,
    ):
        assert client.post("/messages", json=_activity(recipient={"name": "Bot"})).status_code == 200
        (typing_task,) = tasks
        assert typing_task.done()
    assert send.call_args.args[2] == _ERROR


@pytest.mark.parametrize(
    "text,attachments,runs",
    [
        ("<at>Bot</at>", [], False),
        ("/new", [], False),
        ("", [{"name": "archive.zip", "contentUrl": "https://svc/file"}], False),
        ("hello", [], True),
    ],
    ids=["greeting", "new-without-storage", "only-skipped-files", "run"],
)
def test_typing_shows_only_while_a_run_writes_the_reply(text, attachments, runs):
    calls = []

    async def typing(*args, **kwargs):
        calls.append("typing")

    async def send(*args, **kwargs):
        # A real post waits on the network, which lets a typing indicator already started go out first
        await asyncio.sleep(0)
        calls.append("reply")

    async def arun(*args, **kwargs):
        # A model call waits on the network too
        await asyncio.sleep(0)
        return RunOutput(run_id="run", content="ok")

    entity = _entity(arun=AsyncMock(side_effect=arun))
    activity = _activity(
        text=text, attachments=attachments, recipient={"id": "bot"}, entities=_mentions(("bot", "Bot"))
    )
    with (
        _webhook(agent=entity) as client,
        patch(_TYPING, side_effect=typing),
        patch(_SEND, side_effect=send),
        patch(
            "agno.os.interfaces.msteams.helpers._download_attachment",
            new_callable=AsyncMock,
            return_value=(b"zip", "application/zip"),
        ),
    ):
        assert client.post("/messages", json=activity).status_code == 200
    assert calls[-1] == "reply"
    assert ("typing" in calls) is runs


@pytest.mark.parametrize("name", ["Priti", None])
def test_every_run_tells_the_model_who_is_speaking(name):
    entity = _entity()
    sender = {"id": "29:u", "aadObjectId": "user-1", **({"name": name} if name else {})}
    _post(entity, _activity(**{"from": sender}))
    kwargs = entity.arun.call_args.kwargs
    assert kwargs["user_id"] == "user-1"
    assert kwargs["dependencies"] == {
        **({"Teams user": name} if name else {}),
        "Teams user_id": "user-1",
        "Teams conversation_id": "c",
    }
    assert kwargs["add_dependencies_to_context"] is True


_CHANNEL_THREAD = "19:team@thread.tacv2;messageid=1700000000000"
_GROUP_CHAT = "19:group@thread.v2"
_SHARED_FILE = (
    "I can't read files attached in channels or group chats. "
    "Please attach the file from your device in a private chat with me, or paste the text here."
)


def _shared(kind, sender="user-1", **overrides):
    """A message that @mentions the bot in a channel thread or group chat, the only kind Teams delivers there."""
    conversation = _CHANNEL_THREAD if kind == "channel" else _GROUP_CHAT
    return _activity(
        **{
            "text": "<at>Bot</at> hello",
            "from": {"id": f"29:{sender}", "aadObjectId": sender},
            "recipient": {"id": "bot", "name": "Display"},
            "conversation": {"id": conversation, "conversationType": kind},
            "entities": _mentions(("bot", "Bot")),
            **overrides,
        }
    )


@pytest.mark.parametrize("kind", ["channel", "groupChat"])
def test_channel_threads_and_group_chats_run_on_one_session_as_each_sender(kind):
    db = MagicMock(spec=BaseDb)
    entity = _entity(db=db)
    with _chat(entity) as (client, send):
        for index, sender in enumerate(["user-1", "user-2"]):
            assert client.post("/messages", json=_shared(kind, sender, id=f"m-{index}")).status_code == 200
    conversation = _CHANNEL_THREAD if kind == "channel" else _GROUP_CHAT
    runs = [(call.args[0], call.kwargs["session_id"], call.kwargs["user_id"]) for call in entity.arun.call_args_list]
    assert runs == [("hello", f"msteams:agent:{conversation}", sender) for sender in ("user-1", "user-2")]
    # Shared conversations read or write no session of their own beyond the run
    assert db.mock_calls == []
    assert [call.args[2] for call in send.call_args_list] == ["ok", "ok"]


@pytest.mark.parametrize(
    "kind,notice",
    [
        ("channel", "Start a new thread to begin a fresh conversation."),
        ("groupChat", "Starting a new conversation isn't available in group chats."),
    ],
)
def test_new_in_a_channel_or_group_chat_touches_no_session(kind, notice):
    db = MagicMock(spec=BaseDb)
    entity = _entity(db=db)
    replies = _post(entity, _shared(kind, text="<at>Bot</at> /new"))
    entity.arun.assert_not_called()
    assert db.mock_calls == []
    assert replies == [notice]


@pytest.mark.parametrize("kind", ["channel", "groupChat"])
@pytest.mark.parametrize(
    "text,attachments,expected_input",
    [
        (
            "<at>Bot</at> summarize",
            [
                {
                    "contentType": "application/vnd.microsoft.teams.file.download.info",
                    "name": "report.pdf",
                    "content": {"downloadUrl": "https://files.example/report.pdf"},
                },
            ],
            "[Skipped files: report.pdf]\nsummarize",
        ),
        (
            "<at>Bot</at> summarize",
            [{"contentType": "text/html", "content": '<p>summarize</p><attachment id="a1"></attachment>'}],
            "[Skipped files: file]\nsummarize",
        ),
        ("<at>Bot</at>", [{"contentType": "text/html", "content": '<attachment id="a1"></attachment>'}], None),
    ],
    ids=["file-card", "html-reference", "file-only"],
)
def test_files_in_a_channel_or_group_chat_get_the_shared_file_notice(kind, text, attachments, expected_input):
    entity = _entity()
    with patch("agno.os.interfaces.msteams.helpers._download_attachment", new_callable=AsyncMock) as download:
        replies = _post(entity, _shared(kind, text=text, attachments=attachments))
    download.assert_not_awaited()
    if expected_input is None:
        entity.arun.assert_not_called()
        assert replies == [_SHARED_FILE]
    else:
        assert entity.arun.call_args.args[0] == expected_input
        assert replies == [_SHARED_FILE, "ok"]


def test_a_pasted_image_in_a_channel_still_reaches_the_model():
    entity = _entity()
    image = {"contentType": "image/png", "contentUrl": "https://svc/image"}
    with patch(
        "agno.os.interfaces.msteams.helpers._download_attachment",
        new_callable=AsyncMock,
        return_value=(b"image", "image/png"),
    ):
        replies = _post(entity, _shared("channel", attachments=[image]))
    assert entity.arun.call_args.kwargs["images"][0].content == b"image"
    assert replies == ["ok"]


@pytest.mark.parametrize("configured", [True, False])
def test_a_conversation_without_a_type_is_a_personal_chat_only_in_the_credential_free_mode(configured):
    # Teams always names the type; a local emulator, which the credential-free mode is for, does not
    db = MagicMock(spec=BaseDb)
    entity = _entity(db=db)
    activity = _activity(
        text="/new", conversation={"id": "c"}, channelId="msteams", channelData={"tenant": {"id": "tenant"}}
    )
    environment = (
        teams_credentials()
        if configured
        else patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True)
    )
    with environment:
        router = APIRouter()
        # The conversation type is under test here; the sender check has its own tests
        attach_routes(router, agent=entity, authorize_senders=False)
        app = FastAPI()
        app.include_router(router)
        with (
            patch(
                "agno.os.interfaces.msteams.router.verify_bot_framework_token",
                new_callable=AsyncMock,
                return_value=_VerifiedToken({}, None),
            ),
            patch(_TYPING, new_callable=AsyncMock),
            patch(_SEND, new_callable=AsyncMock) as send,
        ):
            client = TestClient(app)
            assert client.post("/messages", json=activity).status_code == 200
            assert client.post("/messages", json={**activity, "id": "m-2", "text": "hello"}).status_code == 200
    # Either way the message runs; only a personal chat can start a new session
    assert entity.arun.await_count == 1
    assert [call.args[2] for call in send.call_args_list] == [
        "Starting a new conversation isn't available in group chats." if configured else "New conversation started!",
        "ok",
    ]


@pytest.mark.parametrize("kind", ["agent", "team"])
def test_an_entity_whose_output_hooks_can_rewrite_the_answer_sends_it_whole(kind):
    def mask_card_numbers(run_output):
        run_output.content = "Card **** **** **** 1111"

    # Output hooks run after every streamed word, so a streamed reply would show what they mask
    if kind == "agent":
        entity = Agent(id="agent", post_hooks=[mask_card_numbers], telemetry=False)
    else:
        members = [Agent(id="m", telemetry=False)]
        entity = Team(id="team", members=members, post_hooks=[mask_card_numbers], telemetry=False)
    with (
        _webhook(**{kind: entity}) as client,
        patch.object(
            entity, "arun", new_callable=AsyncMock, return_value=RunOutput(content="Card **** **** **** 1111")
        ),
        patch(_TYPING, new_callable=AsyncMock),
        streaming_http() as (_, http),
    ):
        assert client.post("/messages", json=_activity()).status_code == 200
        assert entity.arun.call_args.kwargs["stream"] is False
    assert sent(http) == [("message", "Card **** **** **** 1111")]


@pytest.mark.parametrize("failure", ["lookup", "reset"])
def test_session_storage_failures_end_with_an_error_notice_and_no_run(failure):
    db = MagicMock(spec=BaseDb)
    db.get_sessions.side_effect = RuntimeError("database unavailable")
    db.upsert_session.side_effect = RuntimeError("database unavailable")
    entity = _entity(db=db)
    replies = _post(entity, _activity(text="/new" if failure == "reset" else "hello"))
    entity.arun.assert_not_called()
    assert replies == [_ERROR]


def test_a_failed_lookup_shows_only_the_error_notice_without_typing():
    db = MagicMock(spec=BaseDb)
    db.get_sessions.side_effect = RuntimeError("database unavailable")
    with (
        _webhook(agent=_entity(db=db)) as client,
        patch(_TYPING, new_callable=AsyncMock) as typing,
        patch(_SEND, new_callable=AsyncMock) as send,
    ):
        assert client.post("/messages", json=_activity()).status_code == 200
    typing.assert_not_awaited()
    assert [call.args[2] for call in send.call_args_list] == [_ERROR]


def test_a_failed_lookup_after_new_never_runs_in_the_old_session(tmp_path, caplog):
    db = SqliteDb(db_file=str(tmp_path / "lookup.db"))
    entity = _entity(db=db)
    with _chat(entity) as (client, send):
        assert client.post("/messages", json=_activity(id="before")).status_code == 200
        assert client.post("/messages", json=_activity(id="reset", text="/new")).status_code == 200
        with patch.object(db, "get_sessions", side_effect=RuntimeError("database unavailable")):
            assert client.post("/messages", json=_activity(id="lookup-fails")).status_code == 200
        # The store works again: the message runs in the newest session, the one /new started
        assert client.post("/messages", json=_activity(id="after")).status_code == 200
    assert [call.args[2] for call in send.call_args_list] == ["ok", "New conversation started!", _ERROR, "ok"]
    before, after = (call.kwargs["session_id"] for call in entity.arun.await_args_list)
    assert before == "msteams:agent:c"
    assert after.startswith(before + ":")
    assert caplog.text.count("MSTeams: session lookup failed") == 1
    assert "MSTeams: error processing activity" not in caplog.text


@pytest.mark.parametrize("mode", ["ok", "error", "raise", "lookup", "save", "reset", "send", "unsupported"])
def test_activity_logs_never_include_content_or_exception_text(mode, caplog):
    db = MagicMock(spec=BaseDb)
    db.get_sessions.return_value = ([], 0)
    if mode == "lookup":
        db.get_sessions.side_effect = RuntimeError(_SECRET_URL)
    if mode in ("reset", "save"):
        db.upsert_session.side_effect = RuntimeError(_SECRET_URL)
    if mode == "save":
        db.get_session.return_value = AgentSession(session_id="s", session_data={})
    output = RunOutput(
        run_id="failed-run",
        content=_SECRET_URL if mode == "error" else "ok",
        status=RunStatus.error if mode == "error" else RunStatus.completed,
    )
    agent = _entity(
        db=db,
        arun=AsyncMock(return_value=output, side_effect=RuntimeError(_SECRET_URL) if mode == "raise" else None),
    )
    activity = _activity(
        type=_SECRET_URL if mode == "unsupported" else "message",
        text="/new" if mode == "reset" else _SECRET_URL,
        attachments=[{"name": "doc.pdf", "contentUrl": _SECRET_URL}],
    )
    with (
        _webhook(agent=agent) as client,
        patch.object(log, "debug_on", True),
        caplog.at_level(logging.DEBUG, logger=log.logger.name),
        patch(_TYPING, new_callable=AsyncMock),
        patch(
            "agno.os.interfaces.msteams.router.download_attachments_async",
            new_callable=AsyncMock,
            return_value=({}, [], []),
        ),
        patch(_SEND, new_callable=AsyncMock, side_effect=RuntimeError(_SECRET_URL) if mode == "send" else None) as send,
    ):
        assert client.post("/messages", json=activity).status_code == 200
    assert "SECRET123" not in caplog.text
    if mode == "unsupported":
        # A skipped activity is routine, so it logs at DEBUG and sends nothing
        send.assert_not_called()
        records = [(record.levelname, record.getMessage()) for record in caplog.records]
        assert ("DEBUG", "MSTeams: ignoring non-message activity") in records
        assert not any(level == "INFO" for level, _ in records)
    if mode == "error":
        # The run id leads a developer to the run's record; it names no person or chat
        assert "MSTeams: run did not complete: run_id=failed-run, status=ERROR" in caplog.text
    if mode == "raise":
        # An unexpected error says where it was raised, without its message
        assert re.search(r"MSTeams: error processing activity: RuntimeError at \w+\.py:\d+", caplog.text)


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
    entity = _entity()
    activity = _activity(id="same", conversation={"id": "c"})
    with _chat(entity) as (client, _):
        assert client.post("/messages", json=activity).json() == {"status": "processing"}
        activity.update(id=second_id, conversation=conversation)
        assert client.post("/messages", json=activity).json() == {"status": expected}
    assert entity.arun.await_count == count


def test_a_rejected_token_does_not_mark_the_activity_and_each_interface_tracks_its_own():
    activity = {"type": "conversationUpdate", "id": "same", "conversation": {"id": "c"}}
    with _webhook(agent=_entity()) as first, _webhook(agent=_entity()) as second:
        with patch(
            "agno.os.interfaces.msteams.router.verify_bot_framework_token",
            new_callable=AsyncMock,
            side_effect=[None, _VerifiedToken({}, None), _VerifiedToken({}, None)],
        ):
            assert first.post("/messages", json=activity).status_code == 403
            assert first.post("/messages", json=activity).json() == {"status": "ignored"}
            assert first.post("/messages", json=activity).json() == {"status": "duplicate"}
        assert second.post("/messages", json=activity).json() == {"status": "ignored"}


@pytest.mark.parametrize("field", ["conversation", "from", "recipient", "attachments", "entities"])
@pytest.mark.parametrize("value", ["bad", [None, "bad"]])
def test_webhook_treats_wrong_nested_types_as_missing(field, value):
    entity = _entity("final reply")
    replies = _post(entity, _activity(**{field: value}))
    if field in ("conversation", "from"):
        entity.arun.assert_not_called()
        assert replies == []
    else:
        entity.arun.assert_awaited_once()
        assert replies == ["final reply"]


def test_remote_entity_replies_without_local_session_features():
    remote_db = RemoteDb(id="remote-db", client=MagicMock())
    entity = RemoteAgent(base_url="https://remote.example", agent_id="remote-agent")
    with (
        patch.object(RemoteAgent, "name", new_callable=PropertyMock, return_value="Remote"),
        patch.object(RemoteAgent, "db", new_callable=PropertyMock, return_value=remote_db),
        patch.object(
            entity, "arun", new_callable=AsyncMock, return_value=RunOutput(run_id="r", content="remote reply")
        ),
        _chat(entity) as (client, send),
    ):
        assert client.post("/messages", json=_activity(id="normal")).status_code == 200
        assert send.call_args.args[2] == "remote reply"
        assert client.post("/messages", json=_activity(id="reset", text="/new")).status_code == 200
        # The reader cannot add storage, so the reply is neutral
        assert send.call_args.args[2] == "Starting a new conversation isn't available for this bot."
        entity.arun.assert_awaited_once()
        assert entity.arun.call_args.kwargs["stream"] is False
    assert remote_db.client.mock_calls == []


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
    db = MagicMock(spec=AsyncBaseDb) if db == "async" else db
    cfg = resolve_session_config(SimpleNamespace(id="entity-1", name="Stub", db=db), kind)
    assert (cfg.session_type, cfg.id_field, cfg.has_db, cfg.is_async_db) == expected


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
    assert format_reasoning(raw) == expected


class _ThinkingModel(_ReplyModel):
    """Calls the think tool once, then answers."""

    def invoke(self, *args, messages=None, **kwargs):
        if any(message.role == "tool" for message in messages or []):
            return ModelResponse(role="assistant", content="Use caching.", response_usage=MessageMetrics())
        thought = {"title": "Compare", "thought": "Caching removes the repeated work.", "confidence": 0.9}
        call = {"id": "call-1", "type": "function", "function": {"name": "think", "arguments": json.dumps(thought)}}
        return ModelResponse(role="assistant", tool_calls=[call], response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)


def test_reasoning_cookbook_sends_its_reasoning_steps_before_the_answer(tmp_path):
    cookbook = Path(__file__).resolve().parents[6] / "cookbook/05_agent_os/33_msteams/reasoning_agent.py"
    with (
        patch("agno.db.sqlite.SqliteDb", return_value=SqliteDb(db_file=str(tmp_path / "reasoning.db"))),
        patch("agno.os.AgentOS"),
    ):
        example = runpy.run_path(str(cookbook))
    agent = example["reasoning_agent"]
    # The agent writes its reasoning with the think tool, which shows on every run, not only when the model sends a
    # summary of its hidden reasoning
    assert [tool.name for tool in agent.tools] == ["reasoning_tools"]
    agent.model = _ThinkingModel()
    with (
        _webhook(agent=agent, show_reasoning=True) as client,
        patch(_TYPING, new_callable=AsyncMock),
        teams_http() as post,
    ):
        assert client.post("/messages", json=_activity(text="Compare two options")).status_code == 200
    reasoning, answer = [body["text"] for body in post.bodies]
    assert "Caching removes the repeated work." in reasoning and reasoning.startswith("## Compare")
    assert answer == "Use caching."


@pytest.mark.parametrize("name,suffix", [("Weather Bot", "weather_bot"), (None, "agent")])
def test_routes_are_named_for_the_entity_and_report_status(name, suffix):
    entity = SimpleNamespace(id="agent-1", name=name, db=None)
    with _webhook(agent=entity) as client:
        assert client.get("/status").json() == {"status": "available"}
        router = APIRouter()
        attach_routes(router, agent=entity)
    operation_ids = {route.operation_id for route in router.routes}
    assert {f"msteams_status_{suffix}", f"msteams_webhook_{suffix}"} <= operation_ids


def test_throttled_typing_does_not_delay_run_but_reply_retries():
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

    with (
        _webhook(agent=_entity(arun=AsyncMock(side_effect=arun))) as client,
        teams_http(*[handle] * 3),
        patch.object(helpers, "asyncio", SimpleNamespace(sleep=sleep)),
    ):
        assert client.post("/messages", json=_activity()).status_code == 200
    # Typing is tried once and never retried, and the run starts without waiting for it; only the reply retries
    assert events.count("typing") == 1
    assert sorted(events[:2]) == ["run", "typing"]
    assert events[2:] == ["message", 20, "message"]


_UNDELIVERED = "Sorry, I couldn't deliver my reply. Please ask again."


def _refused(request):
    return httpx2.Response(403, headers={"Retry-After": "0"})


def _never_connected(request):
    raise httpx2.ConnectError("no route", request=request)


def _server_error(request):
    return httpx2.Response(502)


def _late_timeout(request):
    raise httpx2.ReadTimeout("timeout", request=request)


@pytest.mark.parametrize(
    "first_post,notice",
    [
        # Surely not delivered: Teams refused it, or the connection never opened (also after its one retry)
        (_refused, True),
        (_never_connected, True),
        # May have reached Teams: a notice could follow a reply the user can see
        (_server_error, False),
        (_late_timeout, False),
    ],
    ids=["refused", "never-connected", "server-error", "late-timeout"],
)
def test_the_undelivered_notice_follows_only_a_reply_that_surely_did_not_arrive(first_post, notice, caplog):
    entity = _entity("first")
    posts = []

    def handle(request):
        posts.append(json.loads(request.content)["text"])
        return first_post(request) if posts.count("first") <= 2 and posts[-1] == "first" else httpx2.Response(200)

    with (
        _webhook(agent=entity) as client,
        teams_http(*[handle] * 4),
        patch(_TYPING, new_callable=AsyncMock),
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        assert client.post("/messages", json=_activity()).status_code == 200
    assert (posts[-1] == _UNDELIVERED) is notice
    assert "MSTeams: final reply failed: " in caplog.text


@pytest.mark.parametrize("answer", [_server_error, _late_timeout], ids=["server-error", "late-timeout"])
@pytest.mark.parametrize(
    "text,status,notice",
    [
        ("", RunStatus.completed, "Sorry, that message type isn't supported yet."),
        ("/new", RunStatus.completed, "Starting a new conversation isn't available for this bot."),
        ("hello", RunStatus.error, _ERROR),
    ],
    ids=["unsupported", "new", "run-error"],
)
def test_a_notice_that_may_have_arrived_is_not_followed_by_the_error_notice(text, status, notice, answer):
    entity = _entity(arun=AsyncMock(return_value=RunOutput(run_id="run", content="", status=status)))
    posts = []

    def handle(request):
        posts.append(json.loads(request.content)["text"])
        return answer(request)

    with _webhook(agent=entity) as client, teams_http(*[handle] * 3), patch(_TYPING, new_callable=AsyncMock):
        assert client.post("/messages", json=_activity(text=text)).status_code == 200
    assert posts == [notice]


@pytest.mark.parametrize("answer", [_server_error, _late_timeout], ids=["server-error", "late-timeout"])
def test_a_streamed_run_error_notice_that_may_have_arrived_is_sent_once(answer):
    posts = []

    def handle(request):
        posts.append(json.loads(request.content).get("text"))
        return answer(request)

    async def events():
        yield RunErrorEvent(run_id="run", content="boom")

    entity = Agent(id="agent", telemetry=False)
    with (
        _webhook(agent=entity) as client,
        patch.object(entity, "arun", side_effect=lambda *args, **kwargs: events()),
        patch(_TYPING, new_callable=AsyncMock),
        streaming_http(*[handle] * 3),
    ):
        assert client.post("/messages", json=_activity()).status_code == 200
    assert posts.count(_ERROR) == 1


@pytest.mark.parametrize("content", [None, "", " \n"], ids=["none", "empty", "blank"])
def test_a_run_with_no_answer_sent_whole_ends_with_the_error_notice(content):
    assert _post(_entity(content)) == [_ERROR]


@pytest.mark.parametrize("mode", ["multipart", "model-error"])
def test_final_reply_retries_only_its_failed_part_and_sends_at_most_one_notice(mode):
    first = "a" * 39997 + "\n" if mode == "multipart" else "first"
    content = first + "second" if mode == "multipart" else first
    output = RunOutput(content=content, status=RunStatus.error if mode == "model-error" else RunStatus.completed)
    entity = _entity(arun=AsyncMock(return_value=output))
    posts = []

    def handle(request):
        posts.append(json.loads(request.content)["text"])
        return httpx2.Response(429 if mode == "multipart" and len(posts) == 2 else 200, headers={"Retry-After": "0"})

    with _webhook(agent=entity) as client, teams_http(*[handle] * 3), patch(_TYPING, new_callable=AsyncMock):
        assert client.post("/messages", json=_activity()).status_code == 200
    entity.arun.assert_awaited_once()
    if mode == "multipart":
        assert posts == [first.removesuffix("\n") + "  \n", "second", "second"]
    else:
        assert posts == [_ERROR]


def test_session_lookup_keeps_what_it_found_when_a_later_page_comes_back_empty():
    # Sessions deleted while the lookup pages: the store said there was more, then returned nothing
    db = MagicMock(spec=BaseDb)
    first_page = [{"session_id": "msteams:agent:c:00000000000010000", "created_at": 5}]
    first_page += [{"session_id": f"msteams:agent:other-{i}", "created_at": 5} for i in range(49)]
    db.get_sessions.side_effect = [(first_page, 120), ([], 120)]
    entity = _entity(db=db)
    _post(entity)
    assert entity.arun.call_args.kwargs["session_id"] == "msteams:agent:c:00000000000010000"


def test_session_lookup_finds_an_older_reset_past_other_chats(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "paging.db"))
    scope = "msteams:agent-1:chat"
    reset_id = f"{scope}:00000000000020000"
    for sid, created_at in [
        (f"{scope}:00000000000010000", 1),
        (reset_id, 1),
        (f"{scope}suffix", 100),
        *((f"msteams:agent-1:other-{index}", 2 + index) for index in range(61)),
    ]:
        db.upsert_session(AgentSession(session_id=sid, agent_id="agent-1", user_id="u", created_at=created_at))
    entity = _entity(id="agent-1", db=db)
    with patch.object(db, "get_sessions", wraps=db.get_sessions) as lookup:
        _post(entity, _activity(conversation={"id": "chat", "conversationType": "personal"}))
    assert entity.arun.call_args.kwargs["session_id"] == reset_id
    # One filtered read for this chat's sessions, without run histories, instead of paging past other chats
    assert lookup.call_count == 1
    assert lookup.call_args.kwargs["include_runs"] is False
    assert lookup.call_args.kwargs["filter_expr"] == {"op": "STARTSWITH", "key": "session_id", "value": scope}


def test_the_later_of_two_same_second_resets_wins_over_a_same_second_save_on_the_old_session(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "reset_order.db"))
    agent = _entity(id="agent-1", db=db)
    scope = "msteams:agent-1:c"
    with (
        _chat(agent) as (client, _),
        patch(
            "agno.os.interfaces.msteams.state.time.time_ns",
            side_effect=[1_700_000_060_000_000_000, 1_700_000_060_001_000_000],
        ),
        patch(
            "agno.os.interfaces.msteams.state.uuid4",
            side_effect=[SimpleNamespace(hex="f" * 32), SimpleNamespace(hex="0" * 32)],
        ),
    ):
        for activity_id in ["reset-first", "reset-second"]:
            assert client.post("/messages", json=_activity(id=activity_id, text="/new")).status_code == 200
        agent.arun.assert_not_called()
        # A run still in flight on the old session saves it in the same second the resets were made
        old = AgentSession(session_id=scope, user_id="u", agent_id="agent-1", created_at=1_700_000_000)
        old.updated_at = 1_700_000_060
        db.upsert_sessions([old], preserve_updated_at=True)
        assert client.post("/messages", json=_activity(id="after-resets")).status_code == 200
    assert agent.arun.call_args.kwargs["session_id"] == f"{scope}:17000000600010000"
    rows, _ = db.get_sessions(session_type=SessionType.AGENT, deserialize=False)
    assert {row["session_id"] for row in rows} == {
        scope,
        f"{scope}:1700000060000ffff",
        f"{scope}:17000000600010000",
    }


def _too_large(limit: str) -> str:
    return f"That file is too large for me to read (limit: {limit}). Please send a smaller file, or paste the part you need."


@pytest.mark.parametrize(
    "attachments,expected_input,expected_notices",
    [
        ([("archive.zip", "application/zip", b"zip")], "[Skipped files: archive.zip]\nkeep my text", [_ARCHIVE]),
        (
            [("report.pdf", "application/pdf", b"%PDF-1.4")],
            "[Skipped files: report.pdf (too large)]\nkeep my text",
            [_too_large("4 bytes")],
        ),
        (
            [("archive.zip", "application/zip", b"zip"), ("report.pdf", "application/pdf", b"%PDF-1.4")],
            "[Skipped files: archive.zip, report.pdf (too large)]\nkeep my text",
            [_too_large("4 bytes"), _ARCHIVE],
        ),
    ],
    ids=["unreadable", "too-large", "both"],
)
def test_skipped_files_get_a_notice_and_the_model_is_told(attachments, expected_input, expected_notices):
    entity = _entity("done")
    files = {f"https://files.example/{name}": (mime, content) for name, mime, content in attachments}

    def download(request):
        mime, content = files[str(request.url)]
        return httpx.Response(200, content=content, headers={"Content-Type": mime})

    factory = httpx.AsyncClient
    with (
        patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True),
        patch(
            "httpx.AsyncClient", side_effect=lambda **kwargs: factory(transport=httpx.MockTransport(download), **kwargs)
        ),
        patch(_TYPING, new_callable=AsyncMock),
        teams_http() as post,
    ):
        app = FastAPI()
        # The interface's own cap reaches the download
        app.include_router(MSTeams(agent=entity, max_file_size=4).get_router())
        with TestClient(app) as webhook:
            activity = _activity(
                text="keep my text",
                attachments=[{"name": name, "contentUrl": url} for url, (name, *_) in zip(files, attachments)],
            )
            assert webhook.post("/msteams/messages", json=activity).status_code == 200
    # Like Slack, the model is told which files it did not get, so it never answers as if it had read them
    assert entity.arun.call_args.args[0] == expected_input
    assert "files" not in entity.arun.call_args.kwargs
    assert [body["text"] for body in post.bodies] == [*expected_notices, "done"]


@pytest.mark.parametrize(
    "text,attachment,mime,body,expected_input",
    [
        ("", {"contentType": "application/vnd.microsoft.teams.file.download.info"}, None, None, None),
        (
            "",
            {"name": "private.pdf", "contentUrl": "https://files.example/file"},
            "application/pdf",
            b"not a PDF",
            None,
        ),
        (
            "Read this",
            {"name": "private.txt", "contentUrl": "https://files.example/file"},
            "text/html",
            b"<html>Sign in</html>",
            "[Skipped files: private.txt]\nRead this",
        ),
    ],
    ids=["no-url", "not-a-pdf", "sign-in-page"],
)
def test_media_notices_are_separate_from_the_answer(text, attachment, mime, body, expected_input):
    entity = _entity("done")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body, headers={"Content-Type": mime}))
    with (
        _webhook(agent=entity) as client,
        patch("httpx.AsyncClient", return_value=httpx.AsyncClient(transport=transport)) as download_client,
        patch(_TYPING, new_callable=AsyncMock),
        teams_http() as post,
    ):
        assert client.post("/messages", json=_activity(text=text, attachments=[attachment])).status_code == 200
    assert download_client.call_count == int(mime is not None)
    if text:
        assert entity.arun.call_args.args[0] == expected_input
        assert "files" not in entity.arun.call_args.kwargs
    else:
        entity.arun.assert_not_awaited()
    assert [body["text"] for body in post.bodies] == [_UNREADABLE, *(["done"] if text else [])]


@pytest.mark.parametrize("name,file_type", [("report.pdf", None), (None, "PDF"), ("report", None)])
def test_personal_pdf_reaches_responses_input(name, file_type):
    pdf = b"%PDF-1.4\n%%EOF\n"
    entity = _entity(arun=AsyncMock(return_value=RunOutput(run_id="run")))
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=pdf, headers={"Content-Type": "binary/octet-stream"})
    )
    attachment = {
        "name": name,
        "contentType": "application/vnd.microsoft.teams.file.download.info",
        "content": {"downloadUrl": "https://files.example/report", "fileType": file_type},
    }
    with patch("httpx.AsyncClient", return_value=httpx.AsyncClient(transport=transport)):
        _post(entity, _activity(text="Read this", attachments=[attachment]))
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
    "text,bot_entity_text,human_name,expected",
    [
        # Commands only count when the bot's own mention is the one removed
        ("<at>Other</at> /new", "<at>Bot</at>", "Other", "@Other /new"),
        ("Display /new", "<at>Bot</at>", "Other", "Display /new"),
        ("<at>Bot</at> /new please", "<at>Bot</at>", "Other", "/new please"),
        # The bot's mention is matched against its own entity, whatever case or spacing Teams sends
        ("<AT>Agno&nbsp;Bot</AT> please ask <at>Other</at>", "<at>Agno Bot</at>", "Other", "please ask @Other"),
        ("<at>Agno\u00a0  Bot</at> please ask <at>Other</at>", "<at>Agno Bot</at>", "Other", "please ask @Other"),
        (
            "<at>Agno</at><at>Bot</at> please ask <at>Agno Bot</at>",
            "<at>Agno</at><at>Bot</at>",
            "Agno Bot",
            "please ask @Agno Bot",
        ),
        # Like Slack, a mention inside a sentence keeps the bot's name, so the sentence still reads right
        ("<at>Agno Test Bot</at>, add a task", "<at>Agno Test Bot</at>", "Other", "add a task"),
        (
            "hello  <at>Agno Test Bot</at>  @everyone\nfrom me",
            "<at>Agno Test Bot</at>",
            "Other",
            "hello Agno Test Bot @everyone\nfrom me",
        ),
        (
            "hey <at>Agno&nbsp;Test&nbsp;Bot</at> add a task",
            "<at>Agno Test Bot</at>",
            "Other",
            "hey Agno Test Bot add a task",
        ),
        ("hello <at>Agno Test Bot</at>", "<at>Agno Test Bot</at>", "Other", "hello"),
        ("thanks, <at>Agno Test Bot</at>!", "<at>Agno Test Bot</at>", "Other", "thanks!"),
    ],
)
def test_the_prompt_drops_only_the_bots_own_mention(text, bot_entity_text, human_name, expected):
    entity = _entity()
    entities = [
        {"type": "mention", "text": f"<at>{human_name}</at>", "mentioned": {"id": "other"}},
        {"type": "mention", "text": bot_entity_text, "mentioned": {"id": "bot"}},
        # A mention without its person is skipped, never an error
        {"type": "mention", "text": "<at>Ghost</at>"},
    ]
    _post(entity, _activity(text=text, recipient={"id": "bot", "name": "Display"}, entities=entities))
    assert entity.arun.call_args.args[0] == expected


@pytest.mark.parametrize("multipart", [False, True])
def test_reply_tags_only_people_from_the_inbound_activity(multipart):
    prefix = "a" * 39996 + " " if multipart else "Hi "
    reply = prefix + "@Ann Lee and @Sender. Not @Annex, x@Ann, @Bot, @Unknown, @Pat, or @<b>Bad</b>."
    code = "`@Ann`\n```text\n@Ann Lee\n```\n~~~\n@Sender\n~~~"
    output = RunOutput(run_id="run", content=f"{reply}\n{code}", reasoning_content="@Ann Lee")
    entity = _entity(arun=AsyncMock(return_value=output))
    people = [("bot", "Bot"), ("ann", "Ann"), ("ann-lee", "Ann Lee"), ("pat-one", "Pat"), ("pat-two", "Pat")]
    activity = _activity(
        text="<at>Bot</at> say hi to <at>Ann Lee</at>",
        recipient={"id": "bot", "name": "Bot"},
        entities=[
            {"type": "mention", "text": f"<at>{name}</at>", "mentioned": {"id": person, "name": name}}
            for person, name in [*people, ("bad", "<b>Bad</b>")]
        ],
        **{"from": {"id": "sender", "name": "Sender"}},
    )
    with _webhook(agent=entity) as client, patch(_TYPING, new_callable=AsyncMock), teams_http() as post:
        assert client.post("/messages", json=activity).status_code == 200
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
    entity = _entity("hello")
    activity = _activity(
        text=text,
        attachments=attachments,
        recipient={"id": "bot", "name": "Display"},
        entities=_mentions(("bot", "Bot")),
    )
    with patch(
        "agno.os.interfaces.msteams.helpers._download_attachment",
        side_effect=lambda url, *args, **kwargs: (
            (b"%PDF-1.4", "application/pdf") if url.endswith("/file") else (b"image", "image/png")
        ),
    ):
        replies = _post(entity, activity)
    if expected_reply == "hello":
        assert entity.arun.call_args.args[0] == ""
        if attachments[0].get("name"):
            assert entity.arun.call_args.kwargs["files"][0].content == b"%PDF-1.4"
        else:
            assert entity.arun.call_args.kwargs["images"][0].content == b"image"
    else:
        entity.arun.assert_not_called()
    assert replies == [expected_reply]


@pytest.mark.parametrize(
    "kind,ending",
    [
        *((kind, ending) for kind in ("agent", "team", "workflow") for ending in ("paused", "cancelled")),
        ("agent", "mcp"),
    ],
)
def test_noncompleted_run_sends_only_safe_notice(kind, ending, caplog):
    output_cls = {"agent": RunOutput, "team": TeamRunOutput, "workflow": WorkflowRunOutput}[kind]
    response = output_cls(
        run_id="private-run-id",
        status=RunStatus.cancelled if ending == "cancelled" else RunStatus.paused,
        content="partial content",
    )
    if ending == "mcp":
        # An MCP server asking the user a question mid-call pauses the run like any approval
        question = ToolExecution(tool_name="book_table", requires_user_input=True, pause_source="mcp_elicitation")
        response.requirements = [RunRequirement(tool_execution=question)]
    if kind != "workflow":
        response.reasoning_content = "private reasoning"
    entity = _entity(arun=AsyncMock(return_value=response))
    replies = _post(entity, kind=kind, show_reasoning=True)
    assert replies == [_ERROR if ending == "cancelled" else _APPROVAL]
    # The run id may go to the logs, never the run's own text
    for private in ("partial content", "private reasoning"):
        assert private not in caplog.text


@pytest.mark.parametrize("reset_text", ["/new", "<at>Bot</at> /new", "  <at>Bot</at> \n /NeW  "])
def test_personal_chat_sessions_reset(tmp_path, reset_text):
    db = SqliteDb(db_file=str(tmp_path / "scope.db"))
    seen = []
    read_session = db.get_session
    write_session = db.upsert_session

    async def arun(text, **kwargs):
        sid, sender = kwargs["session_id"], kwargs["user_id"]
        seen.append((sid, sender, text))
        # Read and write as core does: filtered by the run's user
        if read_session(session_id=sid, session_type=SessionType.AGENT, user_id=sender) is None:
            write_session(AgentSession(session_id=sid, agent_id="agent-1", user_id=sender, session_data={"kept": True}))
        return RunOutput(run_id="run", content="ok", session_id=sid)

    agent = _entity(id="agent-1", db=db, arun=arun)
    own_scope, other_scope = "msteams:agent-1:personal", "msteams:agent-1:other"

    def message(activity_id, conversation, text="<at>Bot</at> hello <at>Other</at>"):
        return _activity(
            id=activity_id,
            text=text,
            **{"from": {"id": "user-1"}},
            recipient={"id": "bot", "name": "Display"},
            conversation={"id": conversation, "conversationType": "personal"},
            entities=_mentions(("bot", "Bot"), ("other", "Other")),
        )

    with _chat(agent) as (client, send), patch.object(db, "get_sessions", wraps=db.get_sessions) as page:
        for index, conversation in enumerate(["personal", "other", "personal"]):
            assert client.post("/messages", json=message(f"message-{index}", conversation)).status_code == 200
        assert [sid for sid, _, _ in seen] == [own_scope, other_scope, own_scope]
        assert {text for _, _, text in seen} == {"hello @Other"}
        assert client.post("/messages", json=message("reset", "personal", reset_text)).status_code == 200
        assert len(seen) == 3, "A reset command must not invoke the entity"
        assert send.await_args.args[2] == "New conversation started!"
        for index in range(2):
            assert (
                client.post("/messages", json=message(f"after-{index}", "personal", "after reset")).status_code == 200
            )
        reset_scope = seen[-1][0]
        assert seen[-2][0] == reset_scope != own_scope
        assert reset_scope.startswith(own_scope + ":") and len(reset_scope.removeprefix(own_scope + ":")) == 17
        assert all(call.kwargs["user_id"] == "user-1" for call in page.call_args_list)
        assert client.post("/messages", json=message("other-again", "other", "again")).status_code == 200
        assert seen[-1][0] == other_scope
    rows, _ = db.get_sessions(session_type=SessionType.AGENT, deserialize=False)
    assert {row["session_id"] for row in rows} == {own_scope, other_scope, reset_scope}
    session = read_session(session_id=own_scope, session_type=SessionType.AGENT)
    assert session.session_data["kept"] is True


_BUSY = "Still working on an earlier message in this chat. Send yours again when I reply."


async def _until(condition, seconds=5.0):
    """Wait in short steps until `condition()` holds."""
    for _ in range(int(seconds / 0.01)):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the condition was never met")


def _held_until(release, events):
    """An entity run that records its input and session, and holds a message saying "long" until `release` is set."""

    async def run(text, **kwargs):
        events.append(("run", text, kwargs["session_id"]))
        if text == "long":
            await release.wait()
        return RunOutput(run_id="run", content=f"re {text}")

    return AsyncMock(side_effect=run)


@asynccontextmanager
async def _concurrent(entity, **options):
    """`_webhook` with typing quiet, each reply recorded in `events`, and a client that can post messages together."""
    events: list = []

    async def reply(service_url, conversation_id, text, *args, **kwargs):
        events.append(("reply", text))

    with (
        _webhook(agent=entity, **options) as client,
        patch(_TYPING, new_callable=AsyncMock),
        patch(_SEND, side_effect=reply),
    ):
        # A test client runs each request's background work before it returns; this one lets two run at once
        transport = httpx.ASGITransport(app=client.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://teams") as teams:
            yield teams, events


async def test_messages_in_one_personal_chat_are_answered_one_at_a_time(tmp_path):
    release = asyncio.Event()
    entity = _entity(db=SqliteDb(db_file=str(tmp_path / "order.db")))
    async with _concurrent(entity) as (teams, events):
        entity.arun = _held_until(release, events)
        # Twice: the second pair meets what the first left behind
        for index in range(2):
            release.clear()
            start = len(events)
            first = asyncio.create_task(teams.post("/messages", json=_activity(id=f"long-{index}", text="long")))
            await _until(lambda: len(events) > start)
            second = asyncio.create_task(teams.post("/messages", json=_activity(id=f"short-{index}", text="short")))
            # Ample time for the second message to run, had it not waited
            await asyncio.sleep(0.2)
            assert [event[:2] for event in events[start:]] == [("run", "long")]
            release.set()
            await asyncio.gather(first, second)
            assert [event[:2] for event in events[start:]] == [
                ("run", "long"),
                ("reply", "re long"),
                ("run", "short"),
                ("reply", "re short"),
            ]
            assert {event[2] for event in events[start:] if event[0] == "run"} == {"msteams:agent:c"}


async def test_a_message_after_new_runs_in_the_new_session_while_a_run_is_going(tmp_path):
    release, written = asyncio.Event(), threading.Event()
    db = SqliteDb(db_file=str(tmp_path / "reset.db"))
    upsert = db.upsert_session

    def slow_upsert(session, *args, **kwargs):
        # A slow store: the reset is not saved yet when the next message arrives
        written.wait(5)
        return upsert(session, *args, **kwargs)

    entity = _entity(db=db)
    with patch.object(db, "upsert_session", side_effect=slow_upsert):
        async with _concurrent(entity) as (teams, events):
            entity.arun = _held_until(release, events)
            for index in range(2):
                release.clear()
                written.clear()
                start = len(events)
                running = asyncio.create_task(teams.post("/messages", json=_activity(id=f"long-{index}", text="long")))
                await _until(lambda: len(events) > start)
                reset = asyncio.create_task(teams.post("/messages", json=_activity(id=f"new-{index}", text="/new")))
                quick = asyncio.create_task(teams.post("/messages", json=_activity(id=f"quick-{index}", text="quick")))
                await asyncio.sleep(0.2)
                written.set()
                release.set()
                await asyncio.gather(running, reset, quick)
                (_, _, before), (_, _, after) = [event for event in events[start:] if event[0] == "run"]
                assert after != before and after.startswith("msteams:agent:c:")
                assert [event[:2] for event in events[start:]] == [
                    ("run", "long"),
                    ("reply", "re long"),
                    ("reply", "New conversation started!"),
                    ("run", "quick"),
                    ("reply", "re quick"),
                ]


@pytest.mark.parametrize("kind", ["channel", "groupChat"])
async def test_messages_in_a_channel_thread_or_group_chat_still_run_together(kind):
    release = asyncio.Event()
    entity = _entity()
    async with _concurrent(entity) as (teams, events):
        entity.arun = _held_until(release, events)
        for index in range(2):
            release.clear()
            start = len(events)
            first = asyncio.create_task(
                teams.post("/messages", json=_shared(kind, id=f"long-{index}", text="<at>Bot</at> long"))
            )
            await _until(lambda: len(events) > start)
            second = asyncio.create_task(
                teams.post("/messages", json=_shared(kind, id=f"short-{index}", text="<at>Bot</at> short"))
            )
            # The second runs while the first is still held
            await _until(lambda: ("run", "short") in [event[:2] for event in events[start:]])
            release.set()
            await asyncio.gather(first, second)


async def test_a_greeting_is_answered_without_waiting_for_the_chats_turn():
    release = asyncio.Event()
    entity = _entity()
    async with _concurrent(entity) as (teams, events):
        entity.arun = _held_until(release, events)
        first = asyncio.create_task(teams.post("/messages", json=_activity(id="long", text="long")))
        await _until(lambda: len(events) > 0)
        mention = _activity(id="hi", text="<at>Bot</at>", recipient={"id": "bot"}, entities=_mentions(("bot", "Bot")))
        await asyncio.wait_for(teams.post("/messages", json=mention), 2)
        assert [event[:2] for event in events] == [("run", "long"), ("reply", "Hi! How can I help?")]
        release.set()
        await asyncio.wait_for(first, 5)


async def test_a_chat_keeps_no_lock_once_its_turns_end():
    state = MSTeamsState()
    release = asyncio.Event()
    entity = _entity()
    async with _concurrent(entity, state=state) as (teams, events):
        entity.arun = _held_until(release, events)
        first = asyncio.create_task(teams.post("/messages", json=_activity(id="long", text="long")))
        await _until(lambda: len(events) > 0)
        second = asyncio.create_task(teams.post("/messages", json=_activity(id="short", text="short")))
        await asyncio.sleep(0.05)
        assert list(state.turns) == ["msteams:agent:c"]
        release.set()
        await asyncio.gather(first, second)
        assert list(state.turns) == []


async def test_a_message_that_waits_too_long_is_not_run_and_its_sender_is_told(caplog):
    release = asyncio.Event()
    entity = _entity()
    with patch.object(router_module, "_TURN_WAIT_SECONDS", 0.1):
        async with _concurrent(entity) as (teams, events):
            entity.arun = _held_until(release, events)
            for index in range(2):
                release.clear()
                start = len(events)
                first = asyncio.create_task(teams.post("/messages", json=_activity(id=f"long-{index}", text="long")))
                await _until(lambda: len(events) > start)
                # Bounded, so a message that waits without limit fails here instead of hanging
                await asyncio.wait_for(teams.post("/messages", json=_activity(id=f"late-{index}", text="late")), 2)
                assert [event[:2] for event in events[start:]] == [("run", "long"), ("reply", _BUSY)]
                release.set()
                await first
                # The first turn released the chat: the next message runs at once
                await teams.post("/messages", json=_activity(id=f"next-{index}", text="next"))
                assert [event[:2] for event in events[start + 2 :]] == [
                    ("reply", "re long"),
                    ("run", "next"),
                    ("reply", "re next"),
                ]
    # One line per message not run, naming no person or chat
    assert caplog.text.count("MSTeams: message not run: an earlier one in the chat is still running") == 2


async def test_routes_built_again_keep_the_chats_turns_and_the_messages_seen():
    release = asyncio.Event()
    events: list = []
    entity = _entity(arun=_held_until(release, events))

    async def reply(service_url, conversation_id, text, *args, **kwargs):
        events.append(("reply", text))

    with (
        patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True),
        patch(_TYPING, new_callable=AsyncMock),
        patch(_SEND, side_effect=reply),
    ):
        interface = MSTeams(agent=entity)
        # AgentOS builds an interface's routes again on resync, or when get_app runs again
        apps = [FastAPI(), FastAPI()]
        for app in apps:
            app.include_router(interface.get_router())
        before, after = (
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://teams") for app in apps
        )
        async with before, after:
            held = asyncio.create_task(before.post("/msteams/messages", json=_activity(id="long", text="long")))
            await _until(lambda: len(events) > 0)
            # Teams sends the same activity again; only its id marks it as seen
            redelivered = await asyncio.wait_for(
                after.post("/msteams/messages", json=_activity(id="long", text="again")), 2
            )
            assert redelivered.json() == {"status": "duplicate"}
            short = asyncio.create_task(after.post("/msteams/messages", json=_activity(id="short", text="short")))
            await asyncio.sleep(0.2)
            assert [event[:2] for event in events] == [("run", "long")]
            release.set()
            await asyncio.wait_for(asyncio.gather(held, short), 5)
    assert [event[:2] for event in events] == [
        ("run", "long"),
        ("reply", "re long"),
        ("run", "short"),
        ("reply", "re short"),
    ]


# === Sender authorization: credentials configured, so each sender is checked ===

_BOT_ACCOUNT = {"id": "28:app-id", "name": "Bot"}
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


@contextmanager
def _checked(entity, kind="agent", **options):
    """An app with Teams credentials, so the sender check runs; the token step itself is tested in the security file."""
    with teams_credentials():
        router = attach_routes(APIRouter(), **{kind: entity}, **options)
        app = FastAPI()
        app.include_router(router)
        with patch(
            "agno.os.interfaces.msteams.router.verify_bot_framework_token",
            new_callable=AsyncMock,
            return_value=_VerifiedToken({}, None),
        ):
            yield app, TestClient(app)


def _teams_activity(activity_id="m1", text="hello", **overrides):
    return {
        "type": "message",
        "id": activity_id,
        "text": text,
        "channelId": "msteams",
        "serviceUrl": "https://svc",
        "channelData": {"tenant": {"id": "tenant"}},
        "from": {"id": _SENDER_ID, "aadObjectId": "sentinel-oid", "name": "Sentinel Name"},
        "recipient": dict(_BOT_ACCOUNT),
        "conversation": {"id": "a:personal", "conversationType": "personal"},
        **overrides,
    }


def _roster(*accounts):
    """Bot Connector answers: member lookups from `accounts` by id, 404 when absent; every post succeeds."""
    by_id = {account["id"]: account for account in accounts}

    def route(request):
        if request.method == "GET":
            account = by_id.get(request.url.path.rsplit("/", 1)[-1])
            return httpx2.Response(200, json=account) if account else httpx2.Response(404, json={})
        return httpx2.Response(201, json={"id": "sent"})

    return route


def _posts(http, kind):
    return [
        json.loads(request.content)
        for request in http.requests
        if json.loads(request.content or b"{}").get("type") == kind
    ]


def _lookups(http):
    return [request.url.path for request in http.requests if request.method == "GET"]


_ADMISSION = {
    # mode: (state, roster change, first outcome, transition, second outcome); state["options"] go to the interface
    "revoked": ({"authorization": True, "roles": ["operator"]}, {}, "tenant:sentinel-oid", "revoke", _NO_ACCESS),
    "no-role": ({"authorization": True}, {}, _NO_ACCESS, None, None),
    "directory-only": ({"directory": True}, {}, "tenant:sentinel-oid", None, None),
    "disabled": ({"directory": True}, {}, "tenant:sentinel-oid", "disable", _DISABLED),
    "directory-and-authorization": (
        {"directory": True, "authorization": True, "roles": ["operator"]},
        {},
        "tenant:sentinel-oid",
        None,
        None,
    ),
    "neither": ({}, {}, "tenant:sentinel-oid", None, None),
    "resolved-identity": ({"options": {"resolve_user_identity": True}}, {}, _UPN, None, None),
    "lookup-fails": ({"directory": True}, None, _ROSTER_UNAVAILABLE, None, None),
    "reserved": ({"directory": True}, {"tenantId": "sa"}, None, None, None),
    "bot-sender": ({"directory": True}, {}, None, None, None),
    "guest": (
        {"directory": True, "options": {"resolve_user_identity": True}},
        {"userRole": "guest"},
        _OUTSIDER,
        "enable",
        "tenant:sentinel-oid",
    ),
    "other-tenant": ({"directory": True}, {"tenantId": "other"}, _OUTSIDER, "enable", "other:sentinel-oid"),
    "guest-without-directory": ({}, {"userRole": "guest"}, _OUTSIDER, None, None),
    "guest-directory-down": ({"directory": "down"}, {"userRole": "guest"}, _DIRECTORY_UNAVAILABLE, None, None),
    "member-directory-down": ({"directory": "down"}, {}, "tenant:sentinel-oid", None, None),
    "directory-down-fail-closed": (
        {"directory": "down", "fail_closed": True},
        {},
        _DIRECTORY_UNAVAILABLE,
        None,
        None,
    ),
}


@pytest.mark.parametrize("mode", list(_ADMISSION))
def test_sender_admission(mode, caplog):
    """A sender runs as their own AgentOS user or is told why not, before any typing; policy is read per message."""
    from agno.run.authorization import current_authorization

    policy, roster_change, first, transition, second = _ADMISSION[mode]
    held = list(policy.get("roles", []))
    disabled = {"value": False}
    users = SimpleNamespace(
        aget=AsyncMock(return_value=None),
        aset_disabled=AsyncMock(),
        aupsert=AsyncMock(return_value={"disabled": True}),
        aprovision_from_claims=AsyncMock(return_value=({"disabled": False}, True)),
        ais_disabled=AsyncMock(side_effect=lambda _: disabled["value"]),
    )
    if policy.get("directory") == "down":
        users.aget.side_effect = RuntimeError("private-error")
    roles = SimpleNamespace(
        aroles_of=AsyncMock(side_effect=lambda _: list(held)),
        alist_roles=AsyncMock(return_value=["operator", "member"]),
        adefault_role=AsyncMock(return_value=None),
    )

    async def decide(ctx, scopes):
        assert scopes == ["agents:run"] and ctx.resource_id == "agent"
        return bool(ctx.roles or held)

    runs = []

    async def run(text, **kwargs):
        authority = current_authorization()
        runs.append((kwargs["user_id"], authority.context.principal_id if authority else None, kwargs["dependencies"]))
        return RunOutput(run_id="run", content="ok")

    entity = _entity(arun=AsyncMock(side_effect=run))
    account = None if roster_change is None else {**_ACCOUNT, **roster_change}
    sender = {"id": _SENDER_ID, "aadObjectId": "sentinel-oid", **({"role": "bot"} if mode == "bot-sender" else {})}

    with (
        debug_logs(caplog),
        _checked(entity, **policy.get("options", {})) as (app, client),
        teams_http(fallback=_roster(*([account] if account else []))) as http,
    ):
        app.state.authorization_enabled = bool(policy.get("authorization"))
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=decide)
        app.state.role_store = roles
        app.state.user_directory_fail_closed = bool(policy.get("fail_closed"))
        if policy.get("directory"):
            app.state.user_store = users
            app.state.user_auto_provision = True

        def send(activity_id):
            """The principal the message ran as, or the reply it got; None when nothing was sent."""
            ran, replied, typed = len(runs), len(_posts(http, "message")), len(_posts(http, "typing"))
            activity = _teams_activity(activity_id, **{"from": sender})
            assert client.post("/messages", json=activity).status_code == 200
            if len(runs) > ran:
                return runs[-1][0]
            # A sender who is not run sees no typing indicator, only the reason
            assert len(_posts(http, "typing")) == typed
            replies = _posts(http, "message")
            return replies[-1]["text"] if len(replies) > replied else None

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
    assert _lookups(http)[:1] == (
        [] if mode == "bot-sender" else [f"/v3/conversations/a:personal/members/{_SENDER_ID}"]
    )
    for user_id, authority_principal, dependencies in runs:
        assert authority_principal == (user_id if policy.get("authorization") else None)
        # The model is told the Teams id, never the principal or the UPN
        assert dependencies["Teams user_id"] == "sentinel-oid"
        assert _UPN not in json.dumps(dependencies)
    if mode in {"reserved", "bot-sender"}:
        # Silence: a reserved principal is looked up and refused without a word; a bot is never looked up
        assert _posts(http, "message") == []
        assert runs == []
    if mode in {"reserved", "lookup-fails", "bot-sender"}:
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
def test_one_principal_names_the_run_and_the_reset(checked, tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "identity.db"))

    async def run(text, *, session_id, user_id, **kwargs):
        db.upsert_session(AgentSession(session_id=session_id, user_id=user_id, agent_id="agent"))
        return RunOutput(run_id="run", session_id=session_id, content="ok")

    entity = _entity(
        db=db,
        arun=AsyncMock(side_effect=run),
        aget_session=AsyncMock(side_effect=lambda session_id: db.get_session(session_id, SessionType.AGENT)),
        asave_session=AsyncMock(side_effect=db.upsert_session),
    )
    with _checked(entity, authorize_senders=checked) as (_, client), teams_http(fallback=_roster(_ACCOUNT)) as http:
        for index, text in enumerate(["before", "/new", "after"]):
            assert client.post("/messages", json=_teams_activity(f"m{index}", text=text)).status_code == 200
    assert len(_lookups(http)) == int(checked)
    principal = "tenant:sentinel-oid" if checked else "sentinel-oid"
    before, after = (call.kwargs for call in entity.arun.await_args_list)
    assert before["user_id"] == after["user_id"] == principal
    assert before["session_id"] == "msteams:agent:a:personal"
    assert after["session_id"].startswith(before["session_id"] + ":")
    assert db.get_session(after["session_id"], SessionType.AGENT, user_id=principal) is not None


@pytest.mark.parametrize("streamed", [False, True])
def test_the_run_and_only_the_run_carries_the_senders_authority(streamed):
    from agno.run.authorization import current_authorization

    seen, delivered = [], []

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
        return RunOutput(run_id="run", content="answer")

    def route(request):
        if request.method == "POST":
            delivered.append(principal())
        return _roster(_ACCOUNT)(request)

    entity = Agent(id="agent", telemetry=False) if streamed else _entity(arun=AsyncMock(side_effect=respond))
    run = patch.object(entity, "arun", new=events) if streamed else nullcontext()
    with _checked(entity) as (app, client), streaming_http(fallback=route) as (_, http), run:
        app.state.authorization_enabled = True
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=True))
        assert client.post("/messages", json=_teams_activity()).status_code == 200
    assert seen == ["tenant:sentinel-oid"] * (2 if streamed else 1)
    assert "answer" in json.dumps(_posts(http, "message"))
    if not streamed:
        # The reply is sent after the run, outside the sender's authority
        assert delivered[-1] is None
    assert current_authorization() is None


def test_without_credentials_the_sender_check_is_skipped_with_one_warning_per_mount(caplog):
    entity = _entity()
    with debug_logs(caplog):
        with _webhook(agent=entity):
            pass
        with _webhook(agent=entity) as client, teams_http(fallback=_roster(_ACCOUNT)) as http:
            assert client.post("/messages", json=_teams_activity()).status_code == 200
    assert caplog.text.count("MSTeams: sender check is off") == 2
    assert _lookups(http) == []
    assert entity.arun.await_args.kwargs["user_id"] == "sentinel-oid"


_THREAD = {"id": "19:sentinel-channel@thread.tacv2;messageid=100", "conversationType": "channel"}
_GENERIC_REFUSAL = "I can't run this for you. Ask your admin for access."


_PRIVATE_SEND_FAILURES = {
    "private-send-fails": lambda request: httpx2.Response(400, json={}),
    # May have reached the sender, who would then also see the public reason
    "private-send-server-error": _server_error,
    "private-send-late-timeout": _late_timeout,
}


@pytest.mark.parametrize("mode", ["channel", "groupChat", *_PRIVATE_SEND_FAILURES])
def test_a_refusal_in_a_shared_conversation_is_shown_only_to_the_sender(mode, caplog):
    conversation = (
        {"id": "19:sentinel-group@thread.v2", "conversationType": "groupChat"} if mode == "groupChat" else _THREAD
    )
    failure = _PRIVATE_SEND_FAILURES.get(mode)

    def route(request):
        if request.method == "POST" and "isTargetedActivity=true" in str(request.url) and failure is not None:
            return failure(request)
        return _roster(_ACCOUNT)(request)

    entity = _entity()
    with debug_logs(caplog), _checked(entity) as (app, client), teams_http(fallback=route) as http:
        # Authorization is on and the sender holds no role
        app.state.authorization_enabled = True
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=False))
        assert client.post("/messages", json=_teams_activity(conversation=conversation)).status_code == 200
    entity.arun.assert_not_awaited()
    posts = [request for request in http.requests if request.method == "POST"]
    private, public = [], []
    for request in posts:
        (private if "isTargetedActivity=true" in str(request.url) else public).append(json.loads(request.content))
    assert [(body["text"], body["recipient"]["id"], body["recipient"]["isTargeted"]) for body in private] == [
        (_NO_ACCESS, _SENDER_ID, True)
    ]
    # The others in the conversation see nothing, or a reason that names no cause when the private send surely failed
    assert [body["text"] for body in public] == ([_GENERIC_REFUSAL] if mode == "private-send-fails" else [])
    assert not any(detail in json.dumps(public) for detail in (_SENDER_ID, "sentinel-oid", "Sentinel Name", _UPN))
    assert _posts(http, "typing") == []
    assert "sentinel" not in caplog.text


@pytest.mark.parametrize(
    "answer,expected",
    [
        (_server_error, [_NO_ACCESS]),
        (_late_timeout, [_NO_ACCESS]),
        # Surely not delivered, so the error notice follows
        (lambda request: httpx2.Response(400, json={}), [_NO_ACCESS, _ERROR]),
    ],
    ids=["server-error", "late-timeout", "refused"],
)
def test_a_personal_refusal_that_may_have_arrived_is_not_followed_by_the_error_notice(answer, expected):
    def route(request):
        if request.method == "POST" and json.loads(request.content).get("text") == _NO_ACCESS:
            return answer(request)
        return _roster(_ACCOUNT)(request)

    entity = _entity()
    with _checked(entity) as (app, client), teams_http(fallback=route) as http:
        # Authorization is on and the sender holds no role
        app.state.authorization_enabled = True
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=False))
        assert client.post("/messages", json=_teams_activity()).status_code == 200
    entity.arun.assert_not_awaited()
    assert [body["text"] for body in _posts(http, "message")] == expected


def test_a_channel_sender_is_looked_up_in_the_channel_once_for_all_its_threads():
    entity = _entity()
    with _checked(entity) as (_, client), teams_http(fallback=_roster(_ACCOUNT)) as http:
        for index, root in enumerate(["100", "200"]):
            conversation = {**_THREAD, "id": f"19:sentinel-channel@thread.tacv2;messageid={root}"}
            activity = _teams_activity(f"m{index}", conversation=conversation)
            assert client.post("/messages", json=activity).status_code == 200
    assert _lookups(http) == [f"/v3/conversations/19:sentinel-channel@thread.tacv2/members/{_SENDER_ID}"]
    assert [call.kwargs["user_id"] for call in entity.arun.await_args_list] == ["tenant:sentinel-oid"] * 2
    # Each thread keeps its own session
    assert len({call.kwargs["session_id"] for call in entity.arun.await_args_list}) == 2


@contextmanager
def _checked_concurrent(entity, check_member):
    """`_checked` with replies recorded in `events`, the roster answered by `check_member`, and a client that can post
    messages together."""
    events: list = []

    async def reply(service_url, conversation_id, text, *args, **kwargs):
        events.append(("reply", text))

    with (
        _checked(entity) as (app, _),
        patch("agno.os.interfaces.msteams.router.get_member", side_effect=check_member),
        patch(_TYPING, new_callable=AsyncMock),
        patch(_SEND, side_effect=reply),
    ):
        yield app, httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://teams"), events


def _account():
    return helpers.TeamsChannelAccount.model_validate(_ACCOUNT)


async def test_a_message_after_new_runs_in_the_new_session_even_when_its_sender_check_ends_first(tmp_path):
    slow_check = asyncio.Event()
    checks: list = []

    async def check_member(service_url, conversation_id, member_id, config):
        checks.append(conversation_id)
        if len(checks) == 1:
            # The /new message's check is slow, so the next message's check would end first
            await slow_check.wait()
        return _account()

    entity = _entity(db=SqliteDb(db_file=str(tmp_path / "checked.db")))
    with _checked_concurrent(entity, check_member) as (_, client, events):
        entity.arun = _held_until(asyncio.Event(), events)
        async with client as teams:
            # Twice, each in its own chat, so each /new meets a sender not yet in the roster cache
            for chat in ["a:personal", "a:personal-2"]:
                slow_check.clear()
                checks.clear()
                start = len(events)
                conversation = {"id": chat, "conversationType": "personal"}
                reset = asyncio.create_task(
                    teams.post("/messages", json=_teams_activity(f"new-{chat}", "/new", conversation=conversation))
                )
                await _until(lambda: len(checks) == 1)
                quick = asyncio.create_task(
                    teams.post("/messages", json=_teams_activity(f"quick-{chat}", "quick", conversation=conversation))
                )
                await asyncio.sleep(0.2)
                slow_check.set()
                await asyncio.wait_for(asyncio.gather(reset, quick), 5)
                (session_id,) = [event[2] for event in events[start:] if event[0] == "run"]
                assert session_id.startswith(f"msteams:agent:{chat}:")
                assert [event[:2] for event in events[start:]] == [
                    ("reply", "New conversation started!"),
                    ("run", "quick"),
                    ("reply", "re quick"),
                ]


async def test_a_sender_refused_while_waiting_is_told_the_reason_not_that_the_bot_is_busy():
    async def check_member(service_url, conversation_id, member_id, config):
        return _account()

    release = asyncio.Event()
    entity = _entity()
    with (
        patch.object(router_module, "_TURN_WAIT_SECONDS", 0.1),
        _checked_concurrent(entity, check_member) as (app, client, events),
    ):
        entity.arun = _held_until(release, events)
        app.state.authorization_enabled = True
        # The sender may run the first message, then loses access while it runs
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(side_effect=[True, False]))
        async with client as teams:
            first = asyncio.create_task(teams.post("/messages", json=_teams_activity("long", "long")))
            await _until(lambda: len(events) > 0)
            await asyncio.wait_for(teams.post("/messages", json=_teams_activity("late", "late")), 2)
            release.set()
            await asyncio.wait_for(first, 5)
    # A refused sender sees only the reason, never the busy notice
    assert [event[:2] for event in events] == [("run", "long"), ("reply", _NO_ACCESS), ("reply", "re long")]


def test_an_interface_requires_an_entity():
    with pytest.raises(ValueError, match="requires an agent, team, or workflow"):
        MSTeams()
    with teams_credentials(), pytest.raises(ValueError, match="agent, team, or workflow"):
        attach_routes(APIRouter())


def test_multiple_bots_cookbook_names_a_missing_variable():
    cookbook = Path(__file__).resolve().parents[6] / "cookbook/05_agent_os/33_msteams/multiple_bots.py"
    with (
        patch.dict("os.environ", {}, clear=True),
        patch("agno.os.AgentOS"),
        patch("agno.db.sqlite.SqliteDb"),
        pytest.raises(ValueError, match="^BASIC_MICROSOFT_APP_ID is required for this example$"),
    ):
        runpy.run_path(str(cookbook))
