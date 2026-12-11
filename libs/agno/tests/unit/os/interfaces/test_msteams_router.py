import asyncio
import base64
import json
import logging
import os
import re
import runpy
import threading
from contextlib import ExitStack, contextmanager, nullcontext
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
from agno.os.interfaces.msteams.formatting import _format_reasoning
from agno.os.interfaces.msteams.router import attach_routes
from agno.os.interfaces.msteams.security import _VerifiedToken
from agno.os.interfaces.msteams.state import _resolve_session_config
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

from .test_msteams_helpers import data_uri, debug_logs, png, sent, teams_credentials, teams_http
from .test_msteams_helpers import streaming as streaming_http

_TYPING = "agno.os.interfaces.msteams.router.typing_indicator_async"
_SEND = "agno.os.interfaces.msteams.router.send_teams_message_async"
_ERROR = "Sorry, there was an error processing your message. Please try again later."
_APPROVAL = "This request needs an approval step, which isn't available in Microsoft Teams yet."
_UNREADABLE = "I couldn't read that file. Please attach a fresh copy from your device in this chat."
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
    names = {"sleep": asyncio.sleep, "create_task": asyncio.create_task, "CancelledError": asyncio.CancelledError}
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


def test_a_streamed_workflow_saves_its_session_and_alert_reference(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "teams.db"))
    step = Step(name="Reply", executor=lambda step_input: StepOutput(content="Done"))
    workflow = Workflow(id="workflow", db=db, steps=[step], telemetry=False)
    with _webhook(workflow=workflow) as client, patch(_TYPING, new_callable=AsyncMock), streaming_http() as (_, http):
        assert client.post("/messages", json=_activity()).status_code == 200
    assert sent(http)[-1] == ("final", "Done")
    (session,) = db.get_sessions(session_type=SessionType.WORKFLOW, deserialize=False)[0]
    assert [run["status"] for run in session["runs"]] == [RunStatus.completed.value]
    assert session["session_data"]["msteams_conversation_ref"]["conversation_id"] == "c"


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
    assert _run_streamed(team, events) == [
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


def test_a_run_that_writes_nothing_after_a_tool_never_ends_with_the_status():
    events = [
        ToolCallStartedEvent(tool=ToolExecution(tool_name="search_web")),
        RunOutput(run_id="run", content=None),
    ]
    assert _run_streamed(Agent(id="agent", telemetry=False), events) == [
        ("informative", "Running search_web"),
        ("streaming", _ERROR),
        ("final", _ERROR),
    ]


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
        "Teams user id": "user-1",
        "Teams conversation id": "c",
    }
    assert kwargs["add_dependencies_to_context"] is True


@pytest.mark.parametrize("kind", ["groupChat", "channel", "meeting"])
@pytest.mark.parametrize("text", ["hello", "/new"])
def test_group_chats_and_channels_get_a_personal_chat_only_reply(kind, text):
    # Agno sessions belong to one user, so a shared conversation would lose or mix people's history
    db = MagicMock(spec=BaseDb)
    entity = _entity(db=db)
    with (
        _webhook(agent=entity) as client,
        patch(_TYPING, new_callable=AsyncMock) as typing,
        patch(_SEND, new_callable=AsyncMock) as send,
    ):
        activity = _activity(text=text, conversation={"id": "c", "conversationType": kind})
        assert client.post("/messages", json=activity).status_code == 200
    entity.arun.assert_not_called()
    typing.assert_not_called()
    assert db.mock_calls == []
    assert [call.args[2] for call in send.call_args_list] == [
        "I only work in personal chats for now. Please message me directly."
    ]


@pytest.mark.parametrize("configured", [True, False])
def test_a_conversation_without_a_type_runs_only_in_the_credential_free_mode(configured):
    # Teams always names the type; a local emulator, which the credential-free mode is for, does not
    entity = _entity()
    activity = _activity(conversation={"id": "c"}, channelId="msteams", channelData={"tenant": {"id": "tenant"}})
    environment = (
        teams_credentials()
        if configured
        else patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True)
    )
    with environment:
        router = APIRouter()
        attach_routes(router, agent=entity)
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
            assert TestClient(app).post("/messages", json=activity).status_code == 200
    assert entity.arun.await_count == (0 if configured else 1)
    assert [call.args[2] for call in send.call_args_list] == [
        "I only work in personal chats for now. Please message me directly." if configured else "ok"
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
def test_session_storage_failures_fall_back_to_the_base_session_or_an_error_notice(failure):
    db = MagicMock(spec=BaseDb)
    db.get_sessions.side_effect = RuntimeError("database unavailable")
    db.upsert_session.side_effect = RuntimeError("database unavailable")
    entity = _entity(db=db)
    replies = _post(entity, _activity(text="/new" if failure == "reset" else "hello"))
    if failure == "lookup":
        assert entity.arun.call_args.kwargs["session_id"] == "msteams:agent:c"
        assert replies == ["ok"]
    else:
        entity.arun.assert_not_called()
        assert replies == [_ERROR]


@pytest.mark.parametrize("mode", ["ok", "error", "raise", "lookup", "save", "reset", "send", "unsupported"])
def test_activity_logs_never_include_content_or_exception_text(mode, caplog):
    db = MagicMock(spec=BaseDb)
    db.get_sessions.return_value = ([], 0)
    if mode == "lookup":
        db.get_sessions.side_effect = RuntimeError(_SECRET_URL)
    if mode == "reset":
        db.upsert_session.side_effect = RuntimeError(_SECRET_URL)
    output = RunOutput(
        run_id="failed-run",
        content=_SECRET_URL if mode == "error" else "ok",
        status=RunStatus.error if mode == "error" else RunStatus.completed,
    )
    agent = _entity(
        db=db,
        arun=AsyncMock(return_value=output, side_effect=RuntimeError(_SECRET_URL) if mode == "raise" else None),
        aget_session=AsyncMock(return_value=SimpleNamespace(session_data={})),
        asave_session=AsyncMock(side_effect=RuntimeError(_SECRET_URL) if mode == "save" else None),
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
            assert first.post("/messages", json=activity).json() == {"status": "processing"}
            assert first.post("/messages", json=activity).json() == {"status": "duplicate"}
        assert second.post("/messages", json=activity).json() == {"status": "processing"}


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


def test_failed_reference_save_still_replies_and_next_personal_message_repairs_it(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "repair.db"))
    scope = "msteams:agent:c"
    saves = []

    async def arun(text, **kwargs):
        if db.get_session(session_id=kwargs["session_id"], session_type=SessionType.AGENT) is None:
            db.upsert_session(
                AgentSession(
                    session_id=kwargs["session_id"], user_id="u", agent_id="agent", session_data={"keep": "value"}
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

    entity = _entity(db=db, arun=arun, aget_session=get_session, asave_session=save_session)
    with _chat(entity) as (client, send):
        assert client.post("/messages", json=_activity(id="first")).status_code == 200
        stored = db.get_session(session_id=scope, session_type=SessionType.AGENT)
        assert stored.session_data == {"keep": "value"}
        assert client.post("/messages", json=_activity(id="second")).status_code == 200
    stored = db.get_session(session_id=scope, session_type=SessionType.AGENT)
    assert stored.session_data["keep"] == "value"
    assert stored.session_data["msteams_conversation_ref"]["conversation_id"] == "c"
    assert [call.args[2] for call in send.call_args_list] == ["reply", "reply"]
    assert saves == [scope, scope]


def test_remote_entity_replies_without_local_session_features(caplog):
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
        # The reader cannot add storage, so the reply is neutral and the cause goes to the log
        assert send.call_args.args[2] == "Starting a new conversation isn't available for this bot."
        assert "MSTeams: /new needs a local session store on the entity" in caplog.text
        assert asyncio.run(MSTeams(agent=entity).asend_alert("u", "alert")) is False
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
    cfg = _resolve_session_config(SimpleNamespace(id="entity-1", name="Stub", db=db), kind)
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
    assert _format_reasoning(raw) == expected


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
    assert "Caching removes the repeated work." in reasoning and reasoning.startswith("**Compare**")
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


@pytest.mark.parametrize("name", ["", 7, None])
def test_alerts_look_up_the_session_scope_the_router_writes(tmp_path, name):
    db = SqliteDb(db_file=str(tmp_path / "scope.db"))
    entity = _entity(id=None, name=name, db=db)
    _post(entity)
    chat_scope = entity.arun.call_args.kwargs["session_id"]
    with teams_credentials(), patch.object(db, "get_sessions", wraps=db.get_sessions) as lookup:
        assert asyncio.run(MSTeams(agent=entity).asend_alert("u", "hello")) is False
    assert chat_scope.startswith(lookup.call_args.kwargs["filter_expr"]["value"])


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
            "agno.os.interfaces.msteams.state.time_ns",
            create=True,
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


@pytest.mark.parametrize("has_session_methods", [True, False])
@pytest.mark.parametrize("unchanged", [True, False])
def test_conversation_ref_is_written_to_the_run_session_not_the_newest(has_session_methods, unchanged):
    """A concurrent message from the same user can make a newer session exist by
    the time this run finishes, so the two are not the same row."""
    session_data = {"existing": "kept"}
    if unchanged:
        session_data["msteams_conversation_ref"] = {
            "service_url": "https://svc/",
            "conversation_id": "conv-1",
            "bot_identity": {"id": "28:bot"},
        }
    run_session = AgentSession(session_id="msteams:agent-1:conv-1:OLD", user_id="user-1", session_data=session_data)
    newer_session = SimpleNamespace(session_id="msteams:agent-1:conv-1:NEW", session_data={})
    seen = {}

    async def get_session(session_id=None):
        seen["requested"] = session_id
        return run_session if session_id == run_session.session_id else newer_session

    async def save_session(session):
        seen["saved"] = session

    db = MagicMock(spec=BaseDb)
    # Only OLD exists when the run starts; NEW is created while it is in flight.
    db.get_sessions.return_value = ([{"session_id": run_session.session_id, "created_at": 1}], 1)
    db.get_session.side_effect = lambda session_id, **_: (
        run_session if session_id == run_session.session_id else newer_session
    )
    output = RunOutput(run_id="run", content="ok", session_id=run_session.session_id)
    agent = _entity(id="agent-1", db=db, arun=AsyncMock(return_value=output))
    if has_session_methods:
        agent.aget_session = get_session
        agent.asave_session = save_session
    _post(
        agent,
        _activity(
            serviceUrl="https://svc/",
            channelId="msteams",
            recipient={"id": "28:bot"},
            conversation={"id": "conv-1", "conversationType": "personal"},
            **{"from": {"id": "29:u", "aadObjectId": "user-1"}},
        ),
    )
    # The ref belongs on the run's session and nowhere else; a latest-by-user re-read would put it on the newer one
    assert run_session.session_data["msteams_conversation_ref"]["conversation_id"] == "conv-1"
    assert newer_session.session_data == {}
    assert run_session.session_data["existing"] == "kept"
    if has_session_methods:
        assert seen["requested"] == run_session.session_id
        assert seen.get("saved") is (None if unchanged else run_session)
        db.upsert_session.assert_not_called()
    else:
        db.get_session.assert_called_once_with(
            session_id=run_session.session_id, session_type=SessionType.AGENT, user_id="user-1"
        )
        if unchanged:
            db.upsert_session.assert_not_called()
        else:
            db.upsert_session.assert_called_once_with(run_session)


def _too_large(limit: str) -> str:
    return f"That file is too large for me to read (limit: {limit}). Please send a smaller file, or paste the part you need."


@pytest.mark.parametrize(
    "attachments,expected_input,expected_notices",
    [
        ([("archive.zip", "application/zip", b"zip")], "[Skipped files: archive.zip]\nkeep my text", [_UNREADABLE]),
        (
            [("report.pdf", "application/pdf", b"%PDF-1.4")],
            "[Skipped files: report.pdf (too large)]\nkeep my text",
            [_too_large("4 bytes")],
        ),
        (
            [("archive.zip", "application/zip", b"zip"), ("report.pdf", "application/pdf", b"%PDF-1.4")],
            "[Skipped files: archive.zip, report.pdf (too large)]\nkeep my text",
            [_too_large("4 bytes"), _UNREADABLE],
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
def test_personal_chat_sessions_reset_and_keep_the_alert_reference(tmp_path, reset_text):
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

    async def get_session(session_id):
        return db.get_session(session_id=session_id, session_type=SessionType.AGENT)

    agent = _entity(
        id="agent-1", db=db, arun=arun, aget_session=get_session, asave_session=AsyncMock(side_effect=write_session)
    )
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
    assert session.session_data["msteams_conversation_ref"]["conversation_id"] == "personal"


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
    "bot-sender": ({}, {"directory": True}, {}, None, None, None),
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
    """A sender runs as their own AgentOS user or is told why not, before any typing; policy is read per message."""
    from agno.run.authorization import current_authorization

    options, policy, roster_change, first, transition, second = _ADMISSION[mode]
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
        _checked(entity, **options) as (app, client),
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
        # The model is told the Teams id, never the principal (a UPN or a chosen name)
        assert dependencies["Teams user id"] == "sentinel-oid"
        assert _UPN not in json.dumps(dependencies) and "sentinel-owner" not in json.dumps(dependencies)
    if mode in {"reserved", "bot-sender"}:
        # Silence: a reserved principal is looked up and refused without a word; a bot is never looked up
        assert _posts(http, "message") == []
        assert runs == []
    if mode in {"mapped", "reserved", "lookup-fails", "bot-sender"}:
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
def test_one_principal_names_the_run_the_reset_and_the_saved_chat(checked, tmp_path):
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
    stored = db.get_session(after["session_id"], SessionType.AGENT, user_id=principal)
    assert stored.session_data["msteams_conversation_ref"]["conversation_id"] == "a:personal"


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


@pytest.mark.parametrize(
    "option,via_interface", [({"users": {"tenant:oid": "owner"}}, False), ({"default_role": "member"}, True)]
)
def test_users_and_default_role_need_the_sender_check(option, via_interface):
    with teams_credentials(), pytest.raises(ValueError, match="authorize_senders"):
        if via_interface:
            MSTeams(agent=_entity(), authorize_senders=False, **option).get_router()
        else:
            attach_routes(APIRouter(), agent=_entity(), authorize_senders=False, **option)


@pytest.mark.parametrize("mode", ["workflow", "remote", "workflow-file", "streamed", "streamed-workflow"])
def test_image_reply(mode, tmp_path):
    """Images the run produced reach Teams within its limits; inputs, unsendable images and file paths not
    produced by a local Agent do not."""
    from agno.media import Image

    path = tmp_path / "chart.png"
    path.write_bytes(png())
    linked = Image(url="https://example.com/generated.png")

    async def workflow_run(text, **kwargs):
        # A workflow's output also lists the images it was given
        inbound = kwargs["images"][0]
        webp = Image(content=b"RIFF\x04\x00\x00\x00WEBPVP8 " + b"\x00" * 20)
        return WorkflowRunOutput(content="Here you go", images=[inbound, Image(content=png(4, 4)), webp])

    async def events(*args, **kwargs):
        yield RunContentEvent(content="answer")
        yield RunOutput(content="answer", images=[Image(filepath=str(path)), linked])

    async def workflow_events(*args, **kwargs):
        output = WorkflowRunOutput(run_id="run", content="flow answer", images=[Image(content=png(4, 4))])
        yield StepStartedEvent(run_id="run", step_name="draw")
        yield WorkflowCompletedEvent(run_id="run", content="flow answer", run_output=output)

    activity = _teams_activity()
    patches = [patch.object(helpers, "_read_image_file", wraps=helpers._read_image_file)]
    kind = "workflow" if "workflow" in mode else "agent"
    if mode == "workflow":
        entity = _entity(arun=AsyncMock(side_effect=workflow_run))
        activity["attachments"] = [{"contentType": "image/png", "contentUrl": "https://svc/inbound"}]
        patches.append(patch.object(helpers, "_download_attachment", AsyncMock(return_value=(png(), "image/png"))))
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
        entity = _entity(arun=AsyncMock(return_value=output))
    elif mode == "streamed":
        entity = Agent(id="agent", telemetry=False)
        patches.append(patch.object(entity, "arun", new=events))
    else:
        entity = Workflow(id="flow", steps=[Step(name="draw", agent=Agent(telemetry=False))], telemetry=False)
        patches.append(patch.object(entity, "arun", new=workflow_events))

    with ExitStack() as stack:
        for active in patches:
            stack.enter_context(active)
        _, client = stack.enter_context(_checked(entity, kind=kind))
        _, http = stack.enter_context(streaming_http(fallback=_roster(_ACCOUNT)))
        assert client.post("/messages", json=activity).status_code == 200
        reads = helpers._read_image_file.call_count
    messages = _posts(http, "message")
    with_images = [body for body in messages if body.get("attachments")]
    if mode == "workflow":
        assert [body.get("text") for body in messages] == ["Here you go\n\n[Some images could not be shown]"]
        assert with_images[0]["attachments"] == [
            {"contentType": "image/png", "contentUrl": data_uri("image/png", png(4, 4)), "name": "image"}
        ]
    elif mode in {"remote", "workflow-file"}:
        # Only a local Agent's file paths are opened here
        assert reads == 0
        text = "remote" if mode == "remote" else "local"
        assert [body.get("text") for body in messages] == [f"{text}\n\n[Some images could not be shown]"]
        assert with_images == []
    else:
        # The streamed reply ends first; its images follow as one message in the same thread
        assert reads == int(mode == "streamed")
        assert messages[-1] is with_images[0] and len(with_images) == 1
        assert messages[-1]["attachments"] == (
            [
                {"contentType": "image/png", "contentUrl": data_uri("image/png", png()), "name": "image"},
                {"contentType": "image/png", "contentUrl": linked.url, "name": "image"},
            ]
            if mode == "streamed"
            else [{"contentType": "image/png", "contentUrl": data_uri("image/png", png(4, 4)), "name": "image"}]
        )
        assert messages[-1]["replyToId"] == "m1" and not messages[-1].get("text")
        answer = "answer" if mode == "streamed" else "flow answer"
        assert any(body.get("text") == answer for body in messages[:-1])
