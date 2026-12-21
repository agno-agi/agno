import asyncio
import json
from types import SimpleNamespace
from typing import Any, List, Optional
from unittest.mock import ANY, AsyncMock, Mock, patch

import httpx
import pytest
from fastapi import HTTPException

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb
from agno.media import Image
from agno.models.base import Model
from agno.models.message import Citations, MessageReferences, UrlCitation
from agno.models.response import ModelResponse, ToolExecution
from agno.os.interfaces.slack import executor
from agno.os.interfaces.slack import helpers as helpers_module
from agno.os.interfaces.slack import runs as runs_module
from agno.os.interfaces.slack.context import EventContext
from agno.os.interfaces.slack.events import STOPPED_TEXT
from agno.os.interfaces.slack.executor import DecisionRefused, continue_run, run_event, stop_runs
from agno.os.interfaces.slack.handlers import handle_message
from agno.os.interfaces.slack.helpers import Source, add_tool_sources, sources_plans
from agno.os.interfaces.slack.types import ParsedDecision
from agno.os.job_queue import WORKER_LOST_REPLY
from agno.remote.base import RemoteDb
from agno.run.agent import (
    RunCompletedEvent,
    RunContentEvent,
    RunContinuedEvent,
    RunErrorEvent,
    RunOutput,
    RunPausedEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)
from agno.run.base import RunErrorCause, RunStatus
from agno.run.requirement import RunRequirement
from agno.run.team import RunCompletedEvent as TeamRunCompletedEvent
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowCompletedEvent, WorkflowPausedEvent, WorkflowRunOutput
from agno.team import Team
from agno.tools import tool
from agno.workflow import Workflow
from agno.workflow.step import Step
from agno.workflow.types import HumanReview

from .conftest import BOT_USER_ID, make_client, make_ctx, make_event_body, make_message_event_context, slack_error

# -- Helpers --


def make_httpx_mock(responses: List[bytes]) -> Any:
    idx = {"i": 0}

    async def _get(*args, **kwargs):
        data = responses[min(idx["i"], len(responses) - 1)]
        idx["i"] += 1
        resp = Mock(content=data)
        resp.raise_for_status = Mock()
        return resp

    client = AsyncMock()
    client.get = _get
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


def make_streaming_entity(events: Optional[List[Any]] = None, **attrs: Any) -> Mock:
    entity = AsyncMock()
    entity.id = "agent-1"
    entity.name = "Test Agent"
    entity.aget_session = AsyncMock(return_value=None)
    calls: List[Any] = []

    async def arun(*args, **kwargs):
        calls.append((args, kwargs))
        for event in events or []:
            yield event

    entity.arun = Mock(side_effect=arun)
    entity.calls = calls
    # Plain attributes, so AsyncMock does not invent truthy ones
    entity._uses_native_hitl = False
    entity.sandbox = None
    for key, value in attrs.items():
        setattr(entity, key, value)
    return entity


def status_calls(client: Any) -> List[str]:
    return [c.kwargs["status"] for c in client.assistant_threads_setStatus.call_args_list]


def posted(client: Any) -> List[str]:
    return [c.kwargs.get("text", "") for c in client.chat_postMessage.call_args_list]


def stream_text(client: Any) -> str:
    text = ""
    for call in (
        client.chat_startStream.call_args_list
        + client.chat_appendStream.call_args_list
        + client.chat_stopStream.call_args_list
    ):
        for chunk in call.kwargs.get("chunks") or []:
            if chunk.get("type") == "markdown_text":
                text += chunk["text"]
    return text


def content(text: str, run_id: str = "run-1") -> RunContentEvent:
    return RunContentEvent(run_id=run_id, content=text)


def tool_started(call_id: str = "tc1") -> ToolCallStartedEvent:
    return ToolCallStartedEvent(run_id="run-1", tool=ToolExecution(tool_name="search", tool_call_id=call_id))


def final_cards(client: Any) -> List[tuple]:
    """(title, status) of every card in every stream message, as Slack shows them after the stream stops."""
    return [card for msg in client.fake.msgs.values() for card in msg["cards"].values()]


class FakeModel(Model):
    """Calls the given tool once, then answers; counts every model call."""

    def __init__(self, tool_call: Optional[dict] = None, on_call: Any = None):
        super().__init__(id="fake", name="fake", provider="test")
        self.tool_call = tool_call
        self.calls = 0
        # Awaited during each streamed call, e.g. to press Stop while the model is thinking
        self.on_call = on_call

    def __deepcopy__(self, memo):
        return self

    def _respond(self) -> ModelResponse:
        self.calls += 1
        if self.calls == 1 and self.tool_call:
            return ModelResponse(role="assistant", tool_calls=[self.tool_call])
        return ModelResponse(role="assistant", content="final answer")

    def invoke(self, *args, **kwargs):
        return self._respond()

    async def ainvoke(self, *args, **kwargs):
        return self._respond()

    def invoke_stream(self, *args, **kwargs):
        yield self._respond()

    async def ainvoke_stream(self, *args, **kwargs):
        if self.on_call is not None:
            await self.on_call()
        yield self._respond()

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


_SKIP = {"id": "silent", "type": "function", "function": {"name": "skip_reply", "arguments": "{}"}}


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
@pytest.mark.parametrize("mixed", [True, False])
async def test_skip_reply_ends_one_turn_without_slack_activity_or_sibling_tools(streaming, mixed):
    calls = []

    def change_something() -> str:
        calls.append("changed")
        return "done"

    class FollowupModel(FakeModel):
        def _respond(self):
            response = super()._respond()
            if mixed and response.tool_calls:
                response.tool_calls.insert(
                    0, {"id": "write", "type": "function", "function": {"name": "change_something", "arguments": "{}"}}
                )
            return response

    model = FollowupModel(dict(_SKIP))
    agent = Agent(id="assistant", model=model, tools=[change_something])
    ctx, client = make_ctx(agent=agent, streaming=streaming, reply_to_thread_after_mention=True), make_client()
    ctx.bot_user_id = BOT_USER_ID
    client.conversations_replies.return_value = {"messages": [{"ts": "100.0", "user": BOT_USER_ID, "text": "Done."}]}
    await handle_message(
        make_event_body(channel_type="channel", thread_ts="100.0", ts="100.2", text="thanks"), client, ctx
    )
    assert model.calls == 1 and not calls
    assert not status_calls(client) and not posted(client) and not client.fake.msgs
    assert agent.tools == [change_something]


@pytest.mark.asyncio
async def test_followup_instructions_do_not_carry_over_to_a_dm_or_mention():
    prompts = []

    class CaptureModel(FakeModel):
        async def ainvoke(self, messages, tools=None, **kwargs):
            prompts.append(([m.content for m in messages if m.role == "system"], tools))
            return self._respond()

    agent = Agent(id="assistant", model=CaptureModel())
    ctx, client = make_ctx(agent=agent, streaming=False, reply_to_thread_after_mention=True), make_client()
    ctx.bot_user_id = BOT_USER_ID
    client.conversations_replies.return_value = {"messages": [{"ts": "100.0", "user": BOT_USER_ID, "text": "Done."}]}
    await handle_message(make_event_body(channel_type="channel", thread_ts="100.0", ts="100.2"), client, ctx)
    await handle_message(make_event_body(channel="D1", ts="101.0"), client, ctx)
    await handle_message(
        make_event_body(channel_type="channel", event_type="app_mention", text=f"<@{BOT_USER_ID}> hi", ts="102.0"),
        client,
        ctx,
    )
    followup, dm, mention = prompts
    assert "skip_reply" in str(followup[1]) and "untagged Slack" in str(followup)
    for direct in (dm, mention):
        assert "skip_reply" not in str(direct)
        assert "untagged Slack" not in str(direct)


def test_chained_followup_sends_skip_guidance_even_when_the_system_message_is_omitted():
    pytest.importorskip("openai")
    from agno.models.message import Message
    from agno.models.openai import OpenAIResponses
    from agno.os.interfaces.slack.followups import followup_context

    model = OpenAIResponses(id="gpt-5.6-luna")
    messages = [
        Message(role="system", content="You are a helpful assistant in Slack."),
        Message(role="assistant", content="Cedar.", provider_data={"response_id": "resp_previous"}),
        Message(role="user", content="Thanks Alice"),
    ]
    context = followup_context("r2", "thread", "U1")
    params = model.get_request_params(messages=messages, tools=context.client_tools)
    assert params["previous_response_id"] == "resp_previous"
    assert model._format_messages(messages) == [{"role": "user", "content": "Thanks Alice"}]
    (skip,) = params["tools"]
    assert skip["name"] == "skip_reply" and "messages addressed to other people" in skip["description"]


class TextBeforeSkipModel(FakeModel):
    async def ainvoke_stream(self, *args, **kwargs):
        yield ModelResponse(role="assistant", content="I'll leave this to Alice.")
        yield self._respond()


@pytest.mark.asyncio
async def test_streamed_text_before_skip_reply_stays_silent():
    model = TextBeforeSkipModel(dict(_SKIP))
    ctx, client = make_ctx(agent=Agent(id="assistant", model=model), streaming=True, buffer_size=1), make_client()
    event = make_message_event_context(ctx, text="Thanks Alice", channel_type="channel", thread_ts="99.0")
    event.thread_context = [{"speaker": "assistant", "text": "Done."}]
    ctx.runs.register(event)
    await run_event(event, client, ctx)
    assert model.calls == 1
    assert not status_calls(client) and not posted(client) and not client.fake.msgs


@pytest.mark.asyncio
@pytest.mark.parametrize("confirm", [False, True])
async def test_followup_shows_real_work_or_its_approval_card(confirm):
    ran = []

    @tool(requires_confirmation=confirm)
    def lookup() -> str:
        """Check the current status."""
        ran.append(True)
        return "done"

    model = FakeModel({"id": "work", "type": "function", "function": {"name": "lookup", "arguments": "{}"}})
    ctx, client = make_ctx(agent=Agent(id="assistant", model=model, tools=[lookup]), streaming=True), make_client()
    event = make_message_event_context(ctx, text="Any update?", channel_type="channel", thread_ts="99.0")
    event.thread_context = [{"speaker": "assistant", "text": "I can check the status."}]
    ctx.runs.register(event)
    await run_event(event, client, ctx)
    if confirm:
        assert not ran
        assert any(call.kwargs.get("blocks") for call in client.chat_postMessage.call_args_list)
    else:
        assert ran == [True] and model.calls == 2
        assert "final answer" in stream_text(client)
        assert any(status_calls(client))


@pytest.mark.asyncio
async def test_unmarked_text_is_an_answer_even_when_it_says_skip_reply():
    entity = make_streaming_entity([content("skip_reply")])
    ctx, client = make_ctx(agent=entity, streaming=True), make_client()
    event = make_message_event_context(ctx)
    event.thread_context = []
    await run_event(event, client, ctx)
    assert stream_text(client) == "skip_reply"


# -- Status per terminal path --


class TestStatus:
    @pytest.mark.asyncio
    async def test_completed_stream_ends_status_with_stop_stream(self):
        entity = make_streaming_entity([content("hi " * 100), RunCompletedEvent(run_id="r")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        client.chat_stopStream.assert_awaited_once()
        assert status_calls(client) == ["Thinking..."]
        assert "hi hi" in stream_text(client)

    @pytest.mark.asyncio
    async def test_non_streaming_always_clears(self):
        entity = make_streaming_entity()
        entity.arun = AsyncMock(
            return_value=Mock(
                status=RunStatus.completed,
                content="done",
                reasoning_content=None,
                images=None,
                files=None,
                videos=None,
                audio=None,
            )
        )
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        assert status_calls(client)[-1] == ""
        assert posted(client) == ["done"]

    @pytest.mark.asyncio
    async def test_error_without_slack_data_replies_and_ends_status(self):
        # An httpx error has .response but no .data
        request = httpx.Request("GET", "https://remote")
        error = httpx.HTTPStatusError("bad", request=request, response=httpx.Response(500, request=request))

        async def failing(*args, **kwargs):
            yield content("partial " * 50)
            raise error

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=failing)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        client.chat_stopStream.assert_awaited_once()
        assert any("Sorry, there was an error" in text for text in posted(client))

    @pytest.mark.asyncio
    async def test_error_before_stream_opens_clears_status(self):
        async def failing(*args, **kwargs):
            raise RuntimeError("boom")
            yield

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=failing)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        client.chat_stopStream.assert_not_called()
        assert status_calls(client)[-1] == ""

    @pytest.mark.asyncio
    async def test_workflow_pause_notice_ends_status(self):
        entity = make_streaming_entity([WorkflowPausedEvent(run_id="r")])
        ctx = make_ctx(agent=None, workflow=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        assert "Run paused — please resolve it in AgentOS" in stream_text(client)
        assert status_calls(client)[-1] == ""

    @pytest.mark.asyncio
    async def test_shutdown_closes_open_cards_as_stopped_not_failed(self):
        async def cut(*args, **kwargs):
            yield tool_started()
            raise asyncio.CancelledError()

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=cut)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with pytest.raises(asyncio.CancelledError):
            await run_event(make_message_event_context(ctx), client, ctx)
        assert final_cards(client) == [("search: stopped", "complete")]
        assert STOPPED_TEXT in stream_text(client)

    @pytest.mark.asyncio
    async def test_exception_cleanup_resolves_pending_task_cards(self):
        async def crash(*args, **kwargs):
            yield tool_started()
            raise RuntimeError("mid-stream crash after tool start")

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=crash)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        assert final_cards(client) == [("search", "error")]
        assert any("Sorry, there was an error" in text for text in posted(client))

    @pytest.mark.asyncio
    async def test_workflow_that_raises_after_its_error_event_replies_once(self):
        def boom(step_input):
            raise RuntimeError("step blew up")

        # A failing step with on_error="fail" ends the stream with WorkflowError, then raises
        workflow = Workflow(
            name="wf", steps=[Step(name="s1", executor=boom, human_review=HumanReview(on_error="fail"))]
        )
        ctx = make_ctx(agent=None, workflow=workflow, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        assert "_Error: step blew up_" in stream_text(client)
        assert not any("Sorry, there was an error" in text for text in posted(client))

    @pytest.mark.asyncio
    async def test_reply_error_that_cannot_post_logs_instead_of_raising(self):
        ctx = make_ctx(streaming=True)
        client = make_client()
        client.chat_postMessage = AsyncMock(side_effect=slack_error("invalid_thread_ts"))
        with patch.object(executor, "log_error") as log:
            await executor.reply_error(RuntimeError("boom"), make_message_event_context(ctx), client, ctx)
        assert "Failed to post Slack error reply" in log.call_args.args[0]

    @pytest.mark.asyncio
    async def test_session_busy_replies_and_clears(self):
        from agno.exceptions import SessionBusyError

        async def busy(*args, **kwargs):
            raise SessionBusyError("busy")
            yield

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=busy)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        assert any("Still working on an earlier message" in text for text in posted(client))
        assert status_calls(client)[-1] == ""

    @pytest.mark.asyncio
    async def test_session_busy_on_an_expired_native_approval_cancels_it_and_runs_once_more(self):
        from agno.exceptions import SessionBusyError

        attempts = {"n": 0}

        async def arun(*args, **kwargs):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise SessionBusyError("busy", run_id="stale-run")
            yield content("the answer " * 20, run_id=kwargs["run_id"])
            yield RunCompletedEvent(run_id=kwargs["run_id"])

        async def passthrough(events, *args, **kwargs):
            async for event in events:
                yield event

        # Paused after a restart on a native request that expired unanswered
        stale = Mock(
            run_id="stale-run",
            status=RunStatus.paused,
            metadata={"native_hitl": {"pending": ["tc1"], "requests": {"tc1": {"expires_at": 1}}}},
        )
        entity = make_streaming_entity(_uses_native_hitl=True)
        entity.arun = Mock(side_effect=arun)
        entity.aget_run_output = AsyncMock(return_value=stale)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with (
            patch.object(executor, "map_background_stream_to_run_events", side_effect=passthrough),
            patch.object(executor, "cancel_component_run", AsyncMock()) as cancel,
        ):
            await run_event(make_message_event_context(ctx), client, ctx)
        cancel.assert_awaited_once_with(entity, "stale-run")
        assert attempts["n"] == 2
        assert "the answer" in stream_text(client)
        assert not any("Waiting for a decision" in text for text in posted(client))


# -- Run kwargs --


class TestRunKwargs:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("host", "reply"),
        [
            ("example.slack.com", False),
            ("example.slack.com", True),
            ("example.enterprise.slack.com", False),
            ("example.slack-gov.com", False),
        ],
    )
    async def test_same_channel_permalink_reaches_run_as_quoted_text(self, host, reply):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        ts = "1700000000.000005"
        link = f"https://{host}/archives/C123/p1700000000000005"
        if reply:
            link += "?thread_ts=1700000000.000001&cid=C123"
        question = f"Reword <{link}|original message>"
        event = make_message_event_context(ctx, text=question, channel="C123")
        reader = client.conversations_replies if reply else client.conversations_history
        reader.return_value = {
            "messages": [
                {"text": "another post", "ts": "1700000000.000001"},
                {"blocks": [{"type": "markdown", "text": "The build passed."}], "ts": ts},
            ]
        }
        await run_event(event, client, ctx)
        prompt = entity.calls[0][0][0]
        assert prompt.startswith(question)
        assert "The build passed." in prompt
        assert "another post" not in prompt
        assert reader.await_args.kwargs["oldest"] == reader.await_args.kwargs["latest"] == ts
        assert reader.await_args.kwargs["channel"] == "C123"
        if reply:
            assert reader.await_args.kwargs["ts"] == "1700000000.000001"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("suffix", ["", "z"])
    async def test_quotes_mark_truncation_only_above_the_limit(self, suffix):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        ts = "1700000000.000005"
        prefix = "x" * 6000
        client.conversations_history.return_value = {"messages": [{"ts": ts, "text": prefix + suffix}]}
        question = "Reword https://example.slack.com/archives/C123/p1700000000000005"
        await run_event(make_message_event_context(ctx, text=question, channel="C123"), client, ctx)
        quotes = json.loads(entity.calls[0][0][0].splitlines()[-1])
        assert quotes[ts] == (prefix + "\n[truncated]" if suffix else prefix)

    @pytest.mark.asyncio
    async def test_bare_reply_permalink_is_resolved_by_its_own_timestamp(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        ts = "1700000000.000005"
        client.conversations_history.return_value = {"messages": []}
        client.conversations_replies.return_value = {"messages": [{"ts": ts, "text": "Reply from the thread"}]}
        event = make_message_event_context(
            ctx, text="Reword https://example.slack.com/archives/C123/p1700000000000005", channel="C123"
        )
        await run_event(event, client, ctx)
        assert "Reply from the thread" in entity.calls[0][0][0]
        assert client.conversations_replies.await_args.kwargs["ts"] == ts

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "preview_body", [{"text": "Build passed"}, {"blocks": [{"type": "markdown", "text": "Build passed"}]}]
    )
    async def test_forwarded_preview_supplies_text_without_a_history_read(self, preview_body):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        link = "https://example.slack.com/archives/C123/p1700000000000005"
        preview = {"is_msg_unfurl": True, "channel_id": "C123", "ts": "1700000000.000005", **preview_body}
        event = make_message_event_context(ctx, text=f"Reword <{link}|{link}>", channel="C123", attachments=[preview])
        await run_event(event, client, ctx)
        assert entity.calls[0][0][0].count("Build passed") == 1
        client.conversations_history.assert_not_awaited()
        client.conversations_replies.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_share_with_only_a_comment_reads_the_forwarded_message_blocks(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        ts = "1700000000.000005"
        link = "https://example.slack.com/archives/C123/p1700000000000005"
        rich_text = {
            "type": "rich_text",
            "elements": [{"type": "rich_text_section", "elements": [{"type": "text", "text": "Build passed"}]}],
        }
        preview = {
            "is_msg_unfurl": True,
            "is_share": True,
            "channel_id": "C123",
            "ts": ts,
            "from_url": link,
            "message_blocks": [{"channel": "C123", "ts": ts, "message": {"blocks": [rich_text]}}],
        }
        event = make_message_event_context(ctx, text="Reword this", channel="C123", attachments=[preview])
        await run_event(event, client, ctx)
        prompt = entity.calls[0][0][0]
        assert prompt.startswith("Reword this")
        assert link in prompt
        assert prompt.count("Build passed") == 1
        client.conversations_history.assert_not_awaited()
        client.conversations_replies.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("link_in_comment", [False, True])
    async def test_other_channel_forward_keeps_only_the_permalink(self, link_in_comment):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        link = "https://example.slack.com/archives/C999/p1700000000000005"
        question = f"Reword {link}" if link_in_comment else "Reword this"
        preview = {
            "is_msg_unfurl": True,
            "channel_id": "C999",
            "ts": "1700000000.000005",
            "from_url": link,
            "text": "Other channel",
        }
        await run_event(
            make_message_event_context(ctx, text=question, channel="C123", attachments=[preview]), client, ctx
        )
        assert entity.calls[0][0][0] == (question if link_in_comment else f"{question}\n{link}")
        client.conversations_history.assert_not_awaited()
        client.conversations_replies.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [slack_error("missing_scope"), slack_error("ratelimited"), TimeoutError()])
    async def test_failed_lookups_preserve_links_and_count_toward_the_limit(self, error):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.conversations_history.side_effect = error
        links = [f"https://example.slack.com/archives/C123/p170000000000000{i}" for i in (1, 1, 2, 3, 4)]
        question = "Reword " + " ".join(links)
        await run_event(make_message_event_context(ctx, text=question, channel="C123"), client, ctx)
        assert entity.calls[0][0][0] == question
        assert [call.kwargs["oldest"] for call in client.conversations_history.await_args_list] == [
            "1700000000.000001",
            "1700000000.000002",
            "1700000000.000003",
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize("state", [{"hidden": True}, {"subtype": "tombstone"}])
    async def test_explicitly_hidden_or_deleted_message_is_marked_unavailable(self, state):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.conversations_history.return_value = {
            "messages": [{"ts": "1700000000.000005", "text": "old text", **state}]
        }
        question = "Reword https://example.slack.com/archives/C123/p1700000000000005"
        await run_event(make_message_event_context(ctx, text=question, channel="C123"), client, ctx)
        prompt = entity.calls[0][0][0]
        assert prompt.startswith(question)
        assert "[Message unavailable]" in prompt
        assert "old text" not in prompt

    @pytest.mark.asyncio
    async def test_run_id_and_action_token_reach_arun(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx, assistant_thread={"action_token": "tok-1"})
        await run_event(event_context, make_client(), ctx)
        kwargs = entity.calls[0][1]
        assert kwargs["run_id"] == event_context.run_id
        assert kwargs["metadata"]["action_token"] == "tok-1"
        assert kwargs["metadata"]["slack_message_ts"] == event_context.message_ts
        assert kwargs["session_id"] == event_context.session_id

    @pytest.mark.asyncio
    async def test_files_downloaded_and_categorized(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        files = [
            {"id": "F5", "name": "data.csv", "mimetype": "text/csv", "url_private": "https://f/5", "size": 10},
            {"id": "F6", "name": "pic.jpg", "mimetype": "image/jpeg", "url_private": "https://f/6", "size": 10},
            {
                "id": "F7",
                "name": "x.xyz",
                "mimetype": "application/x-mystery",
                "url_private": "https://f/7",
                "size": 10,
            },
        ]
        event_context = make_message_event_context(ctx, files=files)
        mock_httpx = make_httpx_mock([b"csv", b"img", b"mystery"])
        with patch("agno.os.interfaces.slack.helpers.httpx.AsyncClient", return_value=mock_httpx):
            await run_event(event_context, make_client(), ctx)
        kwargs = entity.calls[0][1]
        assert [f.mime_type for f in kwargs["files"]] == ["text/csv", None]
        assert len(kwargs["images"]) == 1

    @pytest.mark.asyncio
    async def test_native_hitl_entity_runs_in_background(self):
        events: List[Any] = [content("ok")]
        entity = make_streaming_entity(events, _uses_native_hitl=True)
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx)
        events.append(RunCompletedEvent(run_id=event_context.run_id))

        async def mapped(events, *args, **kwargs):
            async for event in events:
                yield event

        with patch(
            "agno.os.interfaces.slack.executor.map_background_stream_to_run_events", side_effect=mapped
        ) as mapper:
            await run_event(event_context, make_client(), ctx)
        kwargs = entity.calls[0][1]
        assert kwargs["background"] is True and kwargs["run_id"] == event_context.run_id
        assert mapper.call_args.kwargs == {"run_id": event_context.run_id, "session_id": event_context.session_id}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("sandboxed", [False, True])
    async def test_external_agent_gets_dependencies_kwargs_with_or_without_a_sandbox(self, sandboxed):
        from agno.agents.base import BaseExternalAgent

        entity = make_streaming_entity([content("ok")], sandbox=object() if sandboxed else None)
        entity.__class__ = type("FakeExternal", (BaseExternalAgent,), {})
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx, text="fix it")
        await run_event(event_context, make_client(), ctx)
        args, kwargs = entity.calls[0]
        assert args[0] == "fix it"
        assert kwargs["add_dependencies_to_context"] is True and kwargs["dependencies"]["Slack channel_id"] == "C123"

    @pytest.mark.asyncio
    async def test_sandboxed_external_agent_gets_no_action_token(self):
        from agno.agents.base import BaseExternalAgent

        entity = make_streaming_entity([content("ok")], sandbox=object())
        entity.__class__ = type("FakeExternal", (BaseExternalAgent,), {})
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx, assistant_thread={"action_token": "tok-1"})
        await run_event(event_context, make_client(), ctx)
        metadata = entity.calls[0][1]["metadata"]
        assert "action_token" not in metadata

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "count,size,error",
        [
            (1, 512 * 1024 + 1, "Sandbox attachments exceed 512 KiB total"),
            (17, 10, "Sandbox input accepts at most 16 attachments"),
        ],
    )
    async def test_sandboxed_external_agent_refuses_files_over_the_sandbox_limit(self, count, size, error):
        from agno.agents.base import BaseExternalAgent

        entity = make_streaming_entity([content("ok")], sandbox=object())
        entity.__class__ = type("FakeExternal", (BaseExternalAgent,), {})
        ctx = make_ctx(agent=entity, streaming=True)
        files = [
            {"id": f"F{i}", "name": "pic.png", "mimetype": "image/png", "url_private": f"https://f/{i}", "size": 10}
            for i in range(count)
        ]
        event_context = make_message_event_context(ctx, files=files)
        client = make_client()
        mock_httpx = make_httpx_mock([b"x" * size])
        with patch("agno.os.interfaces.slack.helpers.httpx.AsyncClient", return_value=mock_httpx):
            await run_event(event_context, client, ctx)
        assert entity.calls == []
        assert executor._SANDBOX_FILES_MESSAGE.format(error=error) in posted(client)

    @pytest.mark.asyncio
    async def test_native_agent_keeps_dependencies_kwargs(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        await run_event(make_message_event_context(ctx, text="fix it"), make_client(), ctx)
        args, kwargs = entity.calls[0]
        assert args[0] == "fix it"
        assert kwargs["add_dependencies_to_context"] is True and kwargs["dependencies"]["Slack channel_id"] == "C123"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("display_name", ["Yash", None])
    async def test_dependencies_name_the_sender(self, display_name):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx)
        event_context.display_name = display_name
        await run_event(event_context, make_client(), ctx)
        dependencies = entity.calls[0][1]["dependencies"]
        assert dependencies["Slack user_id"] == "U123"
        assert dependencies.get("Slack user") == display_name

    @pytest.mark.asyncio
    async def test_dependencies_leave_out_a_bot_senders_id(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        # A bot's id cannot be mentioned
        event_context = make_message_event_context(ctx, user="", bot_id="B123")
        await run_event(event_context, make_client(), ctx)
        assert "Slack user_id" not in entity.calls[0][1]["dependencies"]

    @pytest.mark.asyncio
    async def test_remote_run_id_rekeyed_from_first_event(self):
        from agno.agent import RemoteAgent

        entity = make_streaming_entity([content("ok", run_id="remote-run")])
        entity.__class__ = type("FakeRemote", (RemoteAgent,), {})
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx)
        seen = {}

        async def arun(*args, **kwargs):
            seen["kwargs"] = kwargs
            yield content("ok", run_id="remote-run")
            seen["live"] = ctx.runs.find_run("remote-run")

        entity.arun = Mock(side_effect=arun)
        ctx.runs.register(event_context)
        await run_event(event_context, make_client(), ctx)
        assert "run_id" not in seen["kwargs"]
        assert seen["live"] is event_context
        assert ctx.runs.find_run("remote-run") is None


# -- Fences --


class TestFences:
    @pytest.mark.asyncio
    async def test_second_delivery_while_first_streams_runs_once(self):
        gate = asyncio.Event()
        calls = []

        async def slow(*args, **kwargs):
            calls.append(1)
            await gate.wait()
            yield content("done")

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=slow)
        ctx = make_ctx(agent=entity, streaming=True)
        body = make_event_body(ts="100.1")
        task = asyncio.ensure_future(handle_message(body, make_client(), ctx))
        await asyncio.sleep(0.05)
        await handle_message(body, make_client(), ctx)
        gate.set()
        await task
        assert calls == [1]

    @pytest.mark.asyncio
    async def test_retry_of_stored_message_is_not_run_again(self, tmp_path):
        model = FakeModel()
        agent = Agent(model=model, db=AsyncSqliteDb(db_file=str(tmp_path / "a.db")))
        ctx = make_ctx(agent=agent, streaming=True)
        await run_event(make_message_event_context(ctx, ts="100.1"), make_client(), ctx)
        assert model.calls == 1
        # A redelivery of the same message (or one whose run was stopped) names the same stored run
        await run_event(make_message_event_context(ctx, ts="100.1"), make_client(), ctx)
        assert model.calls == 1
        await run_event(make_message_event_context(ctx, ts="100.2"), make_client(), ctx)
        assert model.calls == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status,runs_again", [("ERROR", True), ("PAUSED", True), ("CANCELLED", False)])
    async def test_fence_skips_only_finished_or_running_rows(self, status, runs_again):
        from agno.db.base import AsyncBaseDb

        db = Mock(spec=AsyncBaseDb)
        db.get_run = AsyncMock(return_value={"run_id": "x", "status": status})
        agent = Agent(model=FakeModel(), db=db)
        ctx = make_ctx(agent=agent, streaming=True)
        assert await executor._already_handled(ctx, "x") is (not runs_again)

    @pytest.mark.asyncio
    async def test_twin_of_a_rekeyed_remote_message_is_not_run_again(self):
        from agno.agent import RemoteAgent

        gate = asyncio.Event()
        started = asyncio.Event()

        async def arun(*args, **kwargs):
            yield content("ok " * 50, run_id="remote-run")
            started.set()
            await gate.wait()

        entity = make_streaming_entity()
        entity.__class__ = type("FakeRemote", (RemoteAgent,), {})
        entity.arun = Mock(side_effect=arun)
        ctx = make_ctx(agent=entity, streaming=True)
        body = make_event_body(ts="100.1")
        task = asyncio.ensure_future(handle_message(body, make_client(), ctx))
        await asyncio.wait_for(started.wait(), timeout=5)
        await handle_message(body, make_client(), ctx)
        gate.set()
        await task
        assert entity.arun.call_count == 1


# -- Rendering --


class TestRendering:
    @pytest.mark.asyncio
    async def test_title_set_only_on_first_message(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx, ts="100.1"), client, ctx)
        await run_event(make_message_event_context(ctx, ts="100.2", thread_ts="100.1"), client, ctx)
        assert client.assistant_threads_setTitle.await_count == 1

    @pytest.mark.asyncio
    async def test_assistant_thread_first_message_after_11_minutes_is_titled(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        fake_time = Mock()
        fake_time.monotonic.return_value = 1000.0
        with patch.object(runs_module, "time", fake_time), patch.object(helpers_module, "time", fake_time):
            # Assistant view: Slack creates the root, so the first user message is a reply
            ctx.runs.mark_thread_started("C123", "100.1")
            fake_time.monotonic.return_value = 1000.0 + 11 * 60
            first = make_message_event_context(ctx, text="Assistant question", ts="100.2", thread_ts="100.1")
            await run_event(first, client, ctx)
            await run_event(make_message_event_context(ctx, ts="100.3", thread_ts="100.1"), client, ctx)
        assert client.assistant_threads_setTitle.await_count == 1
        assert client.assistant_threads_setTitle.call_args.kwargs["title"] == "Assistant question"

    @pytest.mark.asyncio
    async def test_title_only_in_direct_messages_and_without_the_bot_mention(self):
        entity = make_streaming_entity([content("ok")])
        ctx = make_ctx(agent=entity, streaming=True)
        ctx.bot_user_id = BOT_USER_ID
        client = make_client()
        await run_event(make_message_event_context(ctx, text="channel question", channel_type="channel"), client, ctx)
        client.assistant_threads_setTitle.assert_not_called()
        dm = make_message_event_context(ctx, text=f"<@{BOT_USER_ID}> plan the launch", ts="200.1", channel="D1")
        dm.text = "Test Agent plan the launch"
        await run_event(dm, client, ctx)
        assert client.assistant_threads_setTitle.call_args.kwargs["title"] == "plan the launch"

    @pytest.mark.asyncio
    async def test_user_token_post_with_a_bot_id_in_channel_streams(self):
        entity = make_streaming_entity([content("ok " * 60)])
        ctx = make_ctx(agent=entity, streaming=True, respond_to_other_apps=True)
        client = make_client()
        event_context = make_message_event_context(ctx, user="U_DRIVER", bot_id="B_DRIVER", channel_type="channel")
        await run_event(event_context, client, ctx)
        client.chat_startStream.assert_awaited()
        assert "ok ok" in stream_text(client)

    @pytest.mark.asyncio
    async def test_bot_sender_in_channel_uses_non_streaming(self):
        entity = make_streaming_entity()
        entity.arun = AsyncMock(
            return_value=Mock(
                status=RunStatus.completed,
                content="ok",
                reasoning_content=None,
                images=None,
                files=None,
                videos=None,
                audio=None,
            )
        )
        ctx = make_ctx(agent=entity, streaming=True, respond_to_other_apps=True)
        client = make_client()
        event_context = make_message_event_context(ctx, user="", bot_id="B_OTHER", channel_type="channel")
        await run_event(event_context, client, ctx)
        client.chat_startStream.assert_not_called()
        assert posted(client) == ["ok"]

    @pytest.mark.asyncio
    async def test_stream_recipient_is_the_human_sender(self):
        entity = make_streaming_entity([content("ok " * 60)])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx, user="U_HUMAN"), client, ctx)
        assert client.chat_startStream.call_args.kwargs["recipient_user_id"] == "U_HUMAN"
        assert client.chat_startStream.call_args.kwargs["recipient_team_id"] == "T123"

    @pytest.mark.asyncio
    async def test_media_fetch_failure_keeps_the_answer(self):
        broken = Image(url="https://broken.example/x.png")
        entity = make_streaming_entity([content("the answer " * 20), RunCompletedEvent(run_id="r", images=[broken])])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with (
            patch.object(Image, "get_content_bytes", side_effect=RuntimeError("fetch failed")),
            patch("agno.os.interfaces.slack.helpers.log_error"),
        ):
            await run_event(make_message_event_context(ctx), client, ctx)
        assert "the answer" in stream_text(client)
        assert not any("error" in text.lower() for text in posted(client))

    @pytest.mark.asyncio
    async def test_non_streaming_reply_honors_delivery_flags(self):
        entity = make_streaming_entity()
        entity.arun = AsyncMock(
            return_value=Mock(
                status=RunStatus.completed,
                content="ok",
                reasoning_content="because",
                images=None,
                files=None,
                videos=None,
                audio=None,
            )
        )
        ctx = make_ctx(agent=entity, streaming=False, unfurl_links=False, unfurl_media=False, markdown=False)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        for call in client.chat_postMessage.call_args_list:
            assert call.kwargs["unfurl_links"] is False and call.kwargs["mrkdwn"] is False
        assert posted(client)[0].startswith("*Reasoning:*")

    @pytest.mark.asyncio
    async def test_streamed_answer_links_its_web_sources_on_the_last_message(self):
        first = Citations(urls=[UrlCitation(url="https://a.example/x?p=1&q=2", title="A <!channel> story")])
        second = Citations(urls=[UrlCitation(url="https://b.example/y", title=None)])
        entity = make_streaming_entity(
            [
                RunContentEvent(run_id="run-1", content="the answer", citations=first),
                RunContentEvent(run_id="run-1", content=" in full", citations=second),
                RunCompletedEvent(run_id="run-1", content="the answer in full", citations=second),
            ]
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (stop,) = client.chat_stopStream.call_args_list
        assert stop.kwargs["blocks"] == sources_plans(
            {"https://a.example/x?p=1&q=2": Source("A <!channel> story"), "https://b.example/y": Source()}
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("entity_type", [Agent, Team])
    async def test_streamed_answer_does_not_list_the_pages_of_a_failed_attempt(self, entity_type):
        class RetriedModel(FakeModel):
            async def ainvoke_stream(self, *args, **kwargs):
                self.calls += 1
                page = f"https://news.example/{self.calls}"
                cited = Citations(urls=[UrlCitation(url=page, title=f"Attempt {self.calls}")])
                yield ModelResponse(role="assistant", content="the answer ", citations=cited)
                if self.calls == 1:
                    raise RuntimeError("the model broke")

        members = {"members": []} if entity_type is Team else {}
        entity = entity_type(
            id="retried", model=RetriedModel(), retries=1, delay_between_retries=0, telemetry=False, **members
        )
        ctx = make_ctx(**{"agent": None, entity_type.__name__.lower(): entity}, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (stop,) = client.chat_stopStream.call_args_list
        assert stop.kwargs["blocks"] == sources_plans({"https://news.example/2": Source("Attempt 2")})

    @pytest.mark.asyncio
    @pytest.mark.parametrize("written", ["", "the answer "])
    async def test_failed_run_lists_its_sources_only_under_text_it_wrote(self, written):
        class BrokenModel(FakeModel):
            async def ainvoke_stream(self, *args, **kwargs):
                cited = Citations(urls=[UrlCitation(url="https://news.example/1", title="One")])
                yield ModelResponse(role="assistant", content=written or None, citations=cited)
                raise RuntimeError("the model broke")

        entity = Agent(id="broken", model=BrokenModel(), telemetry=False)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (stop,) = client.chat_stopStream.call_args_list
        assert bool(stop.kwargs.get("blocks")) is bool(written)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("written", ["", "the answer "])
    async def test_run_that_fails_after_a_tool_lists_its_sources_only_under_text_it_wrote(self, written):
        def search() -> str:
            """Search."""
            return "found"

        class BrokenModel(FakeModel):
            async def ainvoke_stream(self, *args, **kwargs):
                if self.calls:
                    raise RuntimeError("the model broke")
                response = self._respond()
                response.content = written or None
                response.citations = Citations(urls=[UrlCitation(url="https://news.example/1", title="One")])
                yield response

        call = {"id": "s", "type": "function", "function": {"name": "search", "arguments": "{}"}}
        entity = Agent(id="broken", model=BrokenModel(call), tools=[search], telemetry=False)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (stop,) = client.chat_stopStream.call_args_list
        assert bool(stop.kwargs.get("blocks")) is bool(written)

    @pytest.mark.asyncio
    async def test_streamed_team_links_the_sources_its_completion_carries_from_members(self):
        member = RunOutput(
            run_id="member-run",
            citations=Citations(urls=[UrlCitation(url="https://news.example/today", title="Today's news")]),
        )
        entity = make_streaming_entity(
            [
                RunContentEvent(run_id="run-1", content="the answer"),
                TeamRunCompletedEvent(run_id="run-1", content="the answer", member_responses=[member]),
            ]
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (stop,) = client.chat_stopStream.call_args_list
        assert stop.kwargs["blocks"] == sources_plans({"https://news.example/today": Source("Today's news")})

    @pytest.mark.asyncio
    async def test_streamed_workflow_links_the_sources_its_completion_carries_from_steps(self):
        step_run = RunOutput(
            run_id="step-run",
            citations=Citations(urls=[UrlCitation(url="https://news.example/today", title="Today's news")]),
        )
        entity = make_streaming_entity(
            [WorkflowCompletedEvent(run_id="run-1", content="the answer", step_executor_runs=[step_run])]
        )
        ctx = make_ctx(agent=None, workflow=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (stop,) = client.chat_stopStream.call_args_list
        assert stop.kwargs["blocks"] == sources_plans({"https://news.example/today": Source("Today's news")})

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "method, code",
        [
            ("chat_stopStream", "ratelimited"),
            ("chat_stopStream", "message_not_in_streaming_state"),
            ("chat_startStream", "user_not_found"),
        ],
        ids=["blocks_refused", "stream_already_ended", "recipient_cannot_be_streamed_to"],
    )
    async def test_sources_are_added_to_a_streamed_answer_that_could_not_carry_them(self, method, code):
        cited = Citations(urls=[UrlCitation(url="https://news.example/today", title="Today's news")])
        entity = make_streaming_entity([RunContentEvent(run_id="run-1", content="the answer", citations=cited)])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        stored = {"ts": "900.1", "text": "the answer", "blocks": [{"type": "rich_text", "elements": []}]}
        getattr(client, method).side_effect = [slack_error(code), {"ts": "900.1", "message": stored}]
        client.chat_postMessage.return_value = {"ts": "900.1", "message": stored}
        client.conversations_replies.return_value = {"messages": [stored]}
        await run_event(make_message_event_context(ctx), client, ctx)
        plans = sources_plans({"https://news.example/today": Source("Today's news")})
        assert client.chat_update.await_args.kwargs["blocks"] == [*stored["blocks"], *plans]
        assert [call.kwargs["text"] for call in client.chat_postMessage.await_args_list] == (
            ["the answer"] if method == "chat_startStream" else []
        )

    @pytest.mark.asyncio
    async def test_answer_with_tool_cards_lists_all_its_sources_when_its_stop_has_no_room(self):
        cited = Citations(urls=[UrlCitation(url=f"https://a.example/{n}", title=f"Page {n}") for n in range(60)])
        entity = make_streaming_entity(
            [tool_started(), RunContentEvent(run_id="run-1", content="the answer", citations=cited)]
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        stored = {"ts": "900.1", "text": "the answer", "blocks": [{"type": "rich_text", "elements": []}]}

        async def stop(**kwargs):
            # Room for 20 rows beside the tool calls, as Slack has under some answers
            if len(kwargs.get("blocks", [{"tasks": []}])[0]["tasks"]) > 20:
                raise slack_error("msg_too_long")
            return {"message": stored}

        client.chat_startStream.return_value = {"ts": "900.1"}
        client.chat_stopStream.side_effect = stop
        await run_event(make_message_event_context(ctx), client, ctx)
        (update,) = client.chat_update.await_args_list
        listed = update.kwargs["blocks"][-1]
        assert (listed["title"], len(listed["tasks"])) == ("30 of 60 sources", 30)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("streaming", [True, False])
    @pytest.mark.parametrize(
        "answer, shown",
        [("view", "table"), ("view and text", "markdown"), ("text", "markdown")],
    )
    @pytest.mark.parametrize(
        "pages, refused",
        [(51, None), (2, slack_error("invalid_blocks")), (2, TimeoutError("no answer"))],
        ids=["shown", "refused", "connection_lost"],
    )
    async def test_sources_are_added_to_the_replys_last_message(self, streaming, answer, shown, pages, refused):
        view = '```slack-view\n{"title": "Cities", "table": [["City", "Rank"], ["Lima", "1"]]}\n```'
        content = {"view": view, "view and text": f"{view}\nMore.", "text": "More. " * 900}[answer]
        found = {f"https://a.example/{n}": Source(f"Page {n}") for n in range(pages)}
        cited = Citations(urls=[UrlCitation(url=url, title=source.title) for url, source in found.items()])
        entity = make_streaming_entity([RunContentEvent(run_id="run-1", content=content, citations=cited)])
        if not streaming:
            run = RunOutput(run_id="run-1", status=RunStatus.completed, content=content, citations=cited)
            entity.arun = AsyncMock(return_value=run)
        ctx = make_ctx(agent=entity, streaming=streaming)
        client = make_client()
        stored: dict = {}

        async def post(**kwargs):
            ts = f"{len(stored) + 1}.1"
            stored[ts] = {"ts": ts, "text": kwargs.get("text"), "blocks": kwargs.get("blocks")}
            return {"ts": ts, "message": stored[ts]}

        async def stop(**kwargs):
            if kwargs.get("blocks"):
                raise slack_error("msg_too_long")
            stored["s.1"] = {"text": content, "blocks": [{"type": "markdown", "text": content}]}
            return {"message": stored["s.1"]}

        client.chat_postMessage.side_effect = post
        client.chat_stopStream.side_effect = stop
        client.chat_update.side_effect = refused
        await run_event(make_message_event_context(ctx), client, ctx)
        listed = [m["blocks"] for m in stored.values() if m["blocks"] and m["blocks"][0]["type"] == "plan"]
        assert not listed
        if not refused:
            (update,) = client.chat_update.await_args_list
            *blocks, plan = update.kwargs["blocks"]
            assert [plan] == sources_plans(found) and blocks[-1]["type"] == shown
            # Slack refuses an update with a text over 4,000 characters
            assert 0 < len(update.kwargs["text"]) <= 4_000

    @pytest.mark.asyncio
    async def test_long_answer_that_is_not_streamed_has_its_sources_under_its_last_part(self):
        text = "A line of the answer.\n" * 1_200
        cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
        entity = make_streaming_entity()
        run = RunOutput(run_id="run-1", status=RunStatus.completed, content=text, citations=cited)
        entity.arun = AsyncMock(return_value=run)
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        client.chat_postMessage.side_effect = lambda **kw: {
            "ts": "2.0",
            "message": {"ts": "2.0", "blocks": kw["blocks"]},
        }
        await run_event(make_message_event_context(ctx), client, ctx)
        parts = [call.kwargs["blocks"][0]["text"] for call in client.chat_postMessage.await_args_list]
        assert len(parts) == 3 and "".join(parts) == text and all(part.endswith(".\n") for part in parts)
        (update,) = client.chat_update.await_args_list
        assert update.kwargs["blocks"] == [
            {"type": "markdown", "text": parts[-1]},
            *sources_plans({"https://a.example": Source("A")}),
        ]

    @pytest.mark.asyncio
    async def test_code_block_cut_by_a_long_answer_that_is_not_streamed_reopens_in_the_next_part(self):
        text = "The code:\n```python\n" + "value = 1\n" * 1_500 + "```\nThe end."
        cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
        entity = make_streaming_entity()
        run = RunOutput(run_id="run-1", status=RunStatus.completed, content=text, citations=cited)
        entity.arun = AsyncMock(return_value=run)
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        posts = [call.kwargs["blocks"][0] for call in client.chat_postMessage.await_args_list]
        first, last = [block["text"] for block in posts if block["type"] == "markdown"]
        assert len(first) <= 12_000 and first.endswith("\n```")
        assert last.startswith("```\n") and last.endswith("\n```\nThe end.")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("refusals, shown", [(1, "markdown"), (2, None)], ids=["in_bold", "as_text"])
    async def test_answer_with_too_many_headings_that_is_not_streamed_is_tried_with_them_in_bold(self, refusals, shown):
        code = "```\n## code\n---\n```\n1. Run\n   ```bash\n   # install\n   ```\n~~~\n# c\n```\n# d\n~~~"
        text = f"## Part **one** ##\n---\nC# and #1\n{code}\n# End"
        bold = f"**Part one**\n———\nC# and #1\n{code}\n**End**"
        cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
        entity = make_streaming_entity()
        run = RunOutput(run_id="run-1", status=RunStatus.completed, content=text, citations=cited)
        entity.arun = AsyncMock(return_value=run)
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        posted = {"ts": "2.0", "message": {"ts": "2.0", "blocks": []}}
        client.chat_postMessage.side_effect = [*[slack_error("invalid_blocks")] * refusals, posted]
        await run_event(make_message_event_context(ctx), client, ctx)
        first, *_, last = [call.kwargs for call in client.chat_postMessage.await_args_list]
        assert first["blocks"] == [{"type": "markdown", "text": text}] and last["text"] == bold
        assert client.chat_postMessage.await_count == refusals + 1
        assert (last["blocks"][0]["type"] if "blocks" in last else None) == shown

    @pytest.mark.asyncio
    @pytest.mark.parametrize("streaming", [True, False])
    async def test_long_result_of_an_agent_super_agent_ran_still_gives_its_sources(self, streaming):
        result = {"agent_id": "a", "run_id": "child", "session_id": "s", "status": "COMPLETED", "content": "x" * 20_000}
        # A result too long for the model is stored, and its start stands in for it
        preview = f'<result id="r1" tool="run_agent" lines="1" size="20 KB">\n{json.dumps(result)[:2_000]}\n</result>'
        tool = ToolExecution(tool_name="run_agent", toolkit="studio_runners", result=preview)
        entity = make_streaming_entity(
            [ToolCallCompletedEvent(run_id="run-1", tool=tool), RunContentEvent(run_id="run-1", content="the answer")]
        )
        if not streaming:
            run = RunOutput(run_id="run-1", status=RunStatus.completed, content="the answer", tools=[tool])
            entity.arun = AsyncMock(return_value=run)
        cited = {"urls": [{"url": "https://a.example", "title": "A"}]}
        database = SimpleNamespace(get_run=lambda run_id, deserialize: {"run_data": {"citations": cited}})
        ctx = make_ctx(agent=entity, streaming=streaming)
        # A remote agent of the AgentOS names a database that cannot be read from here
        dbs = {"remote": [RemoteDb(id="remote", client=SimpleNamespace())], "os": [database]}
        ctx.company = SimpleNamespace(agent_os=SimpleNamespace(dbs=dbs), report_background_runs=False)
        client = make_client()
        client.chat_postMessage.return_value = {"ts": "2.0", "message": {"ts": "2.0", "blocks": []}}
        await run_event(make_message_event_context(ctx), client, ctx)
        calls = client.chat_stopStream.await_args_list if streaming else client.chat_update.await_args_list
        assert calls[-1].kwargs["blocks"] == sources_plans({"https://a.example": Source("A")})

    @pytest.mark.asyncio
    @pytest.mark.parametrize("streaming", [True, False])
    @pytest.mark.parametrize(
        "name, args, result, expected",
        [
            ("read_company_file", {"path": "wiki/a.md"}, {"path": "wiki/a.md", "content": "x"}, "wiki/a.md"),
            ("read_company_wiki", {"path": "a.md"}, {"content": "x"}, "wiki/a.md"),
            ("read_company_wiki", {"path": "a.md", "goal_id": "g"}, {"content": "x"}, "goals/a.md"),
            ("read_company_file", {"path": "tasks/t/a.md"}, {"path": "tasks/t/a.md", "content": "x"}, "tasks/a.md"),
            # The name of goals/ in pages written before
            ("read_company_file", {"path": "products/g/a.md"}, {"path": "goals/g/a.md", "content": "x"}, "goals/a.md"),
            # Super Agent opens its own rules when they are long
            ("read_company_file", {"path": "wiki/rules.md"}, {"path": "wiki/rules.md", "content": "x"}, None),
            ("read_company_file", {"path": "/wiki/rules.md"}, {"path": "wiki/rules.md", "content": "x"}, None),
            ("read_company_file", {"path": "wiki/a.md"}, {"path": "wiki/a.md", "exists": False}, None),
            ("read_goal_source", {}, {"link": "https://a.example", "path": "a", "content": "x"}, "https://a.example"),
            ("read_goal_source", {}, {"link": "file:///srv/a.md", "path": "a.md", "content": "x"}, "a.md"),
            ("read_goal_source", {}, {"data": [{"link": "https://a.example", "path": "a"}]}, None),
            ("list_goal_findings", {}, {"data": [{"evidence": [{"link": "https://a.example"}]}]}, "https://a.example"),
            ("list_goal_findings", {}, {"data": [{"evidence": [{"link": None}]}]}, None),
        ],
    )
    async def test_documents_a_company_tool_read_are_sources(self, streaming, name, args, result, expected):
        tool = ToolExecution(tool_name=name, tool_args=args, result=json.dumps(result))
        entity = make_streaming_entity(
            [ToolCallCompletedEvent(run_id="run-1", tool=tool), RunContentEvent(run_id="run-1", content="the answer")]
        )
        if not streaming:
            # A team's answer rests on what its members read
            member = RunOutput(run_id="m", tools=[tool])
            run = TeamRunOutput(
                run_id="run-1", status=RunStatus.completed, content="the answer", member_responses=[member]
            )
            entity.arun = AsyncMock(return_value=run)
        ctx = make_ctx(agent=entity, streaming=streaming)
        client = make_client()
        client.chat_postMessage.return_value = {"ts": "2.0", "message": {"ts": "2.0", "blocks": []}}
        await run_event(make_message_event_context(ctx), client, ctx)
        calls = client.chat_stopStream.await_args_list if streaming else client.chat_update.await_args_list
        shown = calls[-1].kwargs.get("blocks") if calls else None
        assert shown == (sources_plans({expected: Source(knowledge=True)}) if expected else None)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("super_agent", [True, False])
    async def test_page_of_a_goal_or_task_names_the_one_it_belongs_to(self, super_agent):
        pages = ["goals/g1/status.md", "goals/g2/status.md", "tasks/t1/handoff.md", "goals/gone/status.md"]
        database = SimpleNamespace(
            get_goal=lambda goal_id: {"g1": {"name": "Launch plan"}, "g2": {"name": "Hiring"}}.get(goal_id),
            get_task=lambda task_id: {"title": "Compare prices"},
        )
        tools = [
            ToolExecution(
                tool_name="read_company_file",
                tool_args={"path": page},
                result=json.dumps({"path": page, "content": "x"}),
            )
            for page in pages
        ]
        ctx = make_ctx()
        ctx.entity.db = None if super_agent else database
        ctx.company = SimpleNamespace(agent_os=None, db=database) if super_agent else None
        sources = {}
        await add_tool_sources(ctx, tools, sources)
        titles = ["status.md (Launch plan)", "status.md (Hiring)", "handoff.md (Compare prices)", "goals/status.md"]
        assert sources == {page: Source(title, knowledge=True) for page, title in zip(pages, titles)}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "name, result, expected",
        [
            (
                "search_docs",
                json.dumps({"results": [{"url": "https://docs.agno.com/a", "title": "A", "content": "x"}]}),
                {"https://docs.agno.com/a": Source("A")},
            ),
            (
                "query_docs_filesystem",
                "==> /a/b.md <==\n# B (c) (/a/b)\n\nx\n\n==> /index.md <==\nlast line",
                {"https://docs.agno.com/a/b": Source("B (c)"), "https://docs.agno.com": Source()},
            ),
            ("query_docs_filesystem", "[2 matching lines in 1 files]\n/a/b.md:1:# B (/a/b)", {}),
        ],
    )
    async def test_pages_found_in_the_agno_docs_are_sources(self, name, result, expected):
        tool = ToolExecution(tool_name=name, toolkit="mcp_docs_agno_com", result=result)
        entity = make_streaming_entity(
            [ToolCallCompletedEvent(run_id="run-1", tool=tool), RunContentEvent(run_id="run-1", content="the answer")]
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        assert (client.chat_stopStream.await_args.kwargs.get("blocks") or []) == sources_plans(expected)

    @pytest.mark.asyncio
    async def test_findings_stored_elsewhere_still_give_their_sources(self):
        findings = {"data": [{"finding": "x" * 20_000, "evidence": [{"link": "https://a.example"}]}]}
        tool = ToolExecution(tool_name="list_goal_findings", result='<result id="r1" tool="list_goal_findings">\n{"da')
        entity = make_streaming_entity(
            [ToolCallCompletedEvent(run_id="run-1", tool=tool), RunContentEvent(run_id="run-1", content="the answer")]
        )
        entity.result_store = SimpleNamespace(apayload=AsyncMock(return_value=json.dumps(findings)))
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        entity.result_store.apayload.assert_awaited_once_with("r1")
        shown = client.chat_stopStream.await_args.kwargs["blocks"]
        assert shown == sources_plans({"https://a.example": Source(knowledge=True)})

    @pytest.mark.asyncio
    async def test_paused_workflow_lists_the_sources_so_far(self):
        step = RunOutput(run_id="s", citations=Citations(urls=[UrlCitation(url="https://a.example", title="A")]))
        entity = make_streaming_entity()
        run = WorkflowRunOutput(run_id="run-1", status=RunStatus.paused, content="So far", step_executor_runs=[step])
        entity.arun = AsyncMock(return_value=run)
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        assert client.chat_update.await_args.kwargs["blocks"] == sources_plans({"https://a.example": Source("A")})

    @pytest.mark.asyncio
    async def test_non_streamed_team_answer_lists_its_members_web_sources(self):
        member = RunOutput(
            run_id="member-run",
            citations=Citations(urls=[UrlCitation(url="https://news.example/today", title="Today's news")]),
        )
        entity = make_streaming_entity()
        entity.arun = AsyncMock(
            return_value=TeamRunOutput(
                run_id="run-1", status=RunStatus.completed, content="the answer", member_responses=[member]
            )
        )
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (answer,) = client.chat_postMessage.call_args_list
        assert answer.kwargs["text"] == "the answer"
        sources = client.chat_update.await_args.kwargs["blocks"]
        assert sources == sources_plans({"https://news.example/today": Source("Today's news")})

    @pytest.mark.asyncio
    async def test_non_streamed_answer_names_the_knowledge_documents_it_used(self):
        references = MessageReferences(
            query="refund policy",
            references=[
                {"name": "_hand_book.pdf", "content": "..."},
                {"name": "_hand_book.pdf", "content": "..."},
                {"name": "<!here>", "content": "..."},
                {"name": "https://wiki.example/x", "content": "..."},
                {"content": "no name"},
            ],
        )
        entity = make_streaming_entity()
        entity.arun = AsyncMock(
            return_value=RunOutput(
                run_id="run-1", status=RunStatus.completed, content="30 days", references=[references]
            )
        )
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        # Each document is named once
        names = ["_hand_book.pdf", "<!here>", "https://wiki.example/x"]
        sources = client.chat_update.await_args.kwargs["blocks"]
        assert sources == sources_plans({name: Source(knowledge=True) for name in names})

    @pytest.mark.asyncio
    async def test_non_streamed_workflow_answer_lists_its_steps_web_sources(self):
        step_run = RunOutput(
            run_id="step-run",
            citations=Citations(urls=[UrlCitation(url="https://news.example/today", title="Today's news")]),
        )
        entity = make_streaming_entity()
        entity.arun = AsyncMock(
            return_value=WorkflowRunOutput(
                run_id="run-1", status=RunStatus.completed, content="the answer", step_executor_runs=[step_run]
            )
        )
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        await run_event(make_message_event_context(ctx), client, ctx)
        (answer,) = client.chat_postMessage.call_args_list
        assert answer.kwargs["text"] == "the answer"
        sources = client.chat_update.await_args.kwargs["blocks"]
        assert sources == sources_plans({"https://news.example/today": Source("Today's news")})


# -- Pause --


class TestPause:
    @pytest.mark.asyncio
    async def test_pause_posts_card_with_owner_and_parks(self):
        requirement = Mock(pause_type="confirmation", id="req-1", needs_confirmation=True)
        requirement.tool_execution = Mock(tool_name="danger", tool_args={"x": "1"}, approval_type=None)
        paused = RunPausedEvent(run_id="placeholder")
        entity = make_streaming_entity()
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx, user="U_OWNER")
        paused.run_id = event_context.run_id
        paused.requirements = [requirement]

        async def arun(*args, **kwargs):
            yield paused

        entity.arun = Mock(side_effect=arun)
        client = make_client()
        with patch("agno.os.interfaces.slack.executor.post_pause_card", AsyncMock(return_value="card.1")) as card:
            with patch.object(RunPausedEvent, "active_requirements", [requirement]):
                await run_event(event_context, client, ctx)
        assert card.call_args.kwargs["owner"] == "U_OWNER"
        assert ctx.runs.is_parked(event_context.run_id)
        assert client.chat_stopStream.call_args.kwargs["session_status"] == "suspended"

    @pytest.mark.asyncio
    async def test_pause_posts_honor_delivery_flags(self):
        from agno.os.interfaces.slack.pause import finalize_pause, post_pause_card

        requirement = RunRequirement(
            tool_execution=ToolExecution(tool_name="danger", tool_args={"x": "1"}, requires_confirmation=True)
        )
        flags = {"unfurl_links": False, "unfurl_media": False, "mrkdwn": False}
        client = make_client()
        client.chat_postMessage = AsyncMock(return_value={"ts": "123.456"})
        state = executor.StreamState()
        await finalize_pause(
            client=client,
            stream=None,
            state=state,
            run_id="run-1",
            channel="C1",
            thread_ts="100.1",
            requirements=[requirement],
            **flags,
        )
        await post_pause_card(client, Mock(run_id="run-1", active_requirements=[requirement]), "C1", "100.1", **flags)
        # A non-streamed pause: its content, its awaiting labels and its card
        response = Mock(status=RunStatus.paused, content="pausing", active_requirements=[requirement], run_id="run-1")
        ctx = make_ctx(streaming=False, unfurl_links=False, unfurl_media=False, markdown=False)
        await executor.post_response(make_message_event_context(ctx), client, ctx, response)
        assert client.chat_postMessage.call_count == 5
        for call in client.chat_postMessage.call_args_list:
            assert (call.kwargs["unfurl_links"], call.kwargs["unfurl_media"], call.kwargs["mrkdwn"]) == (
                False,
                False,
                False,
            )
            assert call.kwargs["parse"] == "none" and call.kwargs["link_names"] is False

    @pytest.mark.asyncio
    async def test_unbuildable_card_posts_fallback_message(self):
        from agno.os.interfaces.slack import pause
        from agno.run.requirement import UserFeedbackQuestion
        from agno.tools.function import UserFeedbackOption

        # Slack caps an option value at 150 chars, so this card cannot be serialized
        requirement = RunRequirement(
            tool_execution=ToolExecution(
                tool_name="ask",
                user_feedback_schema=[
                    UserFeedbackQuestion(question="Pick", options=[UserFeedbackOption(label="L" * 200)])
                ],
            )
        )
        client = make_client()
        await pause.post_pause_card(client, Mock(run_id="run-1", active_requirements=[requirement]), "C1", "100.1")
        assert client.chat_postMessage.call_args.kwargs["text"] == pause._CARD_FAILED_MESSAGE


# -- Stop --


class TestStop:
    @pytest.mark.asyncio
    async def test_stop_without_ts_cancels_running_and_queued_runs(self):
        gate = asyncio.Event()
        streaming = asyncio.Event()

        async def slow(*args, **kwargs):
            yield content("working " * 30)
            streaming.set()
            await gate.wait()
            yield content("more")

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=slow)
        entity.acancel_run = AsyncMock()
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        running = make_message_event_context(ctx, ts="100.1")
        queued = make_message_event_context(ctx, ts="100.2", thread_ts="100.1")
        ctx.runs.register(running)
        ctx.runs.register(queued)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(streaming.wait(), timeout=5)
        with patch("agno.os.interfaces.slack.executor.cancel_component_run", AsyncMock()) as cancel:
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            gate.set()
            await task
            await run_event(queued, client, ctx)
        assert [c.args[1] for c in cancel.call_args_list] == [running.run_id]
        # The queued run never ran
        assert entity.arun.call_count == 1
        assert running.stopped and queued.stopped

    @pytest.mark.asyncio
    async def test_thread_stop_closes_open_cards_as_stopped_and_starts_its_notice_on_a_new_line(self):
        gate = asyncio.Event()
        streaming = asyncio.Event()

        async def slow(*args, **kwargs):
            yield tool_started()
            yield content("working " * 30)
            streaming.set()
            await gate.wait()

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=slow)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        task = asyncio.ensure_future(run_event(event_context, client, ctx))
        await asyncio.wait_for(streaming.wait(), timeout=5)
        with patch.object(executor, "cancel_component_run", AsyncMock()):
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            gate.set()
            await task
        assert final_cards(client) == [("search: stopped", "complete")]
        assert stream_text(client).endswith(f"working \n{STOPPED_TEXT}")

    @pytest.mark.asyncio
    async def test_stopped_answer_lists_the_sources_so_far_in_its_stop(self):
        gate = asyncio.Event()
        streaming = asyncio.Event()

        async def slow(*args, **kwargs):
            yield tool_started()
            cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
            yield RunContentEvent(run_id="run-1", content="working " * 30, citations=cited)
            streaming.set()
            await gate.wait()

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=slow)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        task = asyncio.ensure_future(run_event(event_context, client, ctx))
        await asyncio.wait_for(streaming.wait(), timeout=5)
        with patch.object(executor, "cancel_component_run", AsyncMock()):
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            # Not listed again by a second Stop or the end of the run
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            gate.set()
            await task
        (stop,) = client.chat_stopStream.call_args_list
        assert stop.kwargs["blocks"] == sources_plans({"https://a.example": Source("A")})
        # The tool calls stay a card, which an update would make a line of text
        assert final_cards(client) == [("search: stopped", "complete")]
        client.chat_update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_answer_slack_stopped_lists_the_sources_so_far(self):
        gate = asyncio.Event()
        streaming = asyncio.Event()

        async def slow(*args, **kwargs):
            cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
            yield RunContentEvent(run_id="run-1", content="working " * 30, citations=cited)
            streaming.set()
            await gate.wait()

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=slow)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.chat_startStream.return_value = {"ts": "900.1"}
        stored = {"ts": "900.1", "text": "working", "blocks": [{"type": "rich_text", "elements": []}]}
        client.conversations_replies.return_value = {"messages": [stored]}
        # Slack ends a message whose own Stop is pressed
        client.chat_stopStream.side_effect = slack_error("stopped_by_user")
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        task = asyncio.ensure_future(run_event(event_context, client, ctx))
        await asyncio.wait_for(streaming.wait(), timeout=5)
        with patch.object(executor, "cancel_component_run", AsyncMock()):
            await stop_runs(ctx, client, "U123", "C123", "100.1", ["900.1"])
            # Listed while the run still waits for its tool, and not again by a second Stop or the end of the run
            client.chat_update.assert_awaited_once()
            await stop_runs(ctx, client, "U123", "C123", "100.1", ["900.1"])
            gate.set()
            await task
        client.chat_update.assert_awaited_once()
        assert client.chat_update.await_args.kwargs["blocks"] == [
            *stored["blocks"],
            *sources_plans({"https://a.example": Source("A")}),
        ]

    @pytest.mark.asyncio
    async def test_stop_while_the_answer_ends_lists_its_sources_once(self):
        ending, gate = asyncio.Event(), asyncio.Event()

        async def end(**kwargs):
            ending.set()
            await gate.wait()
            return {"message": {"ts": "900.1", "text": "working", "blocks": kwargs["blocks"]}}

        cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
        entity = make_streaming_entity([RunContentEvent(run_id="run-1", content="working " * 30, citations=cited)])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.chat_stopStream.side_effect = end
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        task = asyncio.ensure_future(run_event(event_context, client, ctx))
        await asyncio.wait_for(ending.wait(), timeout=5)
        with patch.object(executor, "cancel_component_run", AsyncMock()):
            stop = asyncio.ensure_future(stop_runs(ctx, client, "U123", "C123", "100.1", []))
            await asyncio.sleep(0)
            gate.set()
            await asyncio.gather(stop, task)
        assert client.chat_stopStream.await_args.kwargs["blocks"] == sources_plans({"https://a.example": Source("A")})
        client.chat_update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_answer_ended_by_a_stop_just_before_its_last_call_lists_its_sources(self):
        cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
        entity = make_streaming_entity([RunContentEvent(run_id="run-1", content="working " * 30, citations=cited)])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.chat_startStream.return_value = {"ts": "900.1"}
        client.chat_stopStream.side_effect = slack_error("stopped_by_user")
        stored = {"ts": "900.1", "text": "working", "blocks": [{"type": "rich_text", "elements": []}]}
        client.conversations_replies.return_value = {"messages": [stored]}
        await run_event(make_message_event_context(ctx), client, ctx)
        client.chat_update.assert_awaited_once()
        assert client.chat_update.await_args.kwargs["blocks"] == [
            *stored["blocks"],
            *sources_plans({"https://a.example": Source("A")}),
        ]

    @pytest.mark.asyncio
    async def test_stop_before_the_first_word_keeps_the_cards_and_lists_no_sources(self):
        async def stopped(*args, **kwargs):
            yield tool_started()
            cited = Citations(urls=[UrlCitation(url="https://a.example", title="A")])
            yield RunContentEvent(run_id="member-1", citations=cited)
            event_context.stopped = True

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=stopped)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.conversations_replies.return_value = {"messages": [{"ts": "900.1", "blocks": []}]}
        event_context = make_message_event_context(ctx)
        await run_event(event_context, client, ctx)
        client.chat_stopStream.assert_awaited()
        client.chat_update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_stop_after_the_run_returned_cancels_nothing(self):
        gate = asyncio.Event()
        uploading = asyncio.Event()

        async def slow_upload(*args, **kwargs):
            uploading.set()
            await gate.wait()

        entity = make_streaming_entity()
        entity.arun = AsyncMock(
            return_value=Mock(
                status=RunStatus.completed,
                content="done",
                reasoning_content=None,
                images=[Image(content=b"png", id="i1")],
                files=None,
                videos=None,
                audio=None,
            )
        )
        ctx = make_ctx(agent=entity, streaming=False)
        client = make_client()
        with (
            patch("agno.os.interfaces.slack.executor.upload_response_media_async", side_effect=slow_upload),
            patch("agno.os.interfaces.slack.executor.cancel_component_run", AsyncMock()) as cancel,
        ):
            task = asyncio.ensure_future(run_event(make_message_event_context(ctx), client, ctx))
            await asyncio.wait_for(uploading.wait(), timeout=5)
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            gate.set()
            await task
        assert cancel.call_count == 0

    @pytest.mark.asyncio
    async def test_stop_by_exact_ts_stops_only_that_run(self):
        ctx = make_ctx(agent=make_streaming_entity(), streaming=True)
        a, b = (
            make_message_event_context(ctx, ts="100.1"),
            make_message_event_context(ctx, ts="100.2", thread_ts="100.1"),
        )
        ctx.runs.register(a)
        ctx.runs.register(b)
        ctx.runs.attach_ts(b.run_id, "900.9")
        await stop_runs(ctx, make_client(), "U123", "C123", "100.1", ["900.9"])
        assert b.stopped and not a.stopped

    @pytest.mark.asyncio
    async def test_non_owner_stopping_that_message_gets_ephemeral(self):
        ctx = make_ctx(agent=make_streaming_entity(), streaming=True)
        event_context = make_message_event_context(ctx, user="U0OWNER")
        ctx.runs.register(event_context)
        ctx.runs.attach_ts(event_context.run_id, "900.1")
        client = make_client()
        await stop_runs(ctx, client, "U_OTHER", "C123", "100.1", ["900.1"])
        assert not event_context.stopped
        assert "Only <@U0OWNER> can stop this." in client.chat_postEphemeral.call_args.kwargs["text"]
        # The note shows the owner's name, not <@U0OWNER>
        section = client.chat_postEphemeral.call_args.kwargs["blocks"][0]["elements"][0]
        assert {"type": "user", "user_id": "U0OWNER"} in section["elements"]

    @pytest.mark.asyncio
    async def test_a_stop_on_a_run_is_recorded_as_its_cancel(self):
        ctx = make_ctx(agent=make_streaming_entity(), streaming=True)
        event_context = make_message_event_context(ctx, user="U_OWNER")
        ctx.runs.register(event_context)
        ctx.runs.attach_ts(event_context.run_id, "900.1")
        record = AsyncMock()
        with patch.object(executor, "arecord_click", new=record):
            await stop_runs(ctx, make_client(), "U_OTHER", "C123", "100.1", ["900.1"])
            await stop_runs(ctx, make_client(), "U_OWNER", "C123", "100.1", ["900.1"])
        assert [(c.args[2], c.kwargs) for c in record.await_args_list] == [
            ("U_OTHER", {"allowed": False, "action": "cancel", "client": ANY}),
            ("U_OWNER", {"allowed": True, "action": "cancel", "client": ANY}),
        ]

    @pytest.mark.asyncio
    async def test_thread_stop_skips_other_users_runs_silently(self):
        ctx = make_ctx(agent=make_streaming_entity(), streaming=True)
        mine = make_message_event_context(ctx, ts="100.1", user="U_ME")
        theirs = make_message_event_context(ctx, ts="100.2", thread_ts="100.1", user="U_OTHER")
        ctx.runs.register(mine)
        ctx.runs.register(theirs)
        client = make_client()
        await stop_runs(ctx, client, "U_ME", "C123", "100.1", [])
        assert mine.stopped and not theirs.stopped
        client.chat_postEphemeral.assert_not_called()

    @pytest.mark.asyncio
    async def test_thread_stop_continues_past_a_stream_that_fails_to_stop(self):
        ctx = make_ctx(agent=make_streaming_entity(), streaming=True)
        first = make_message_event_context(ctx, ts="100.1")
        second = make_message_event_context(ctx, ts="100.2", thread_ts="100.1")
        for event_context in (first, second):
            ctx.runs.register(event_context)
            ctx.runs.mark_started(event_context.run_id)
        ctx.runs.set_stream(first.run_id, Mock(ended=True, stop=AsyncMock(side_effect=slack_error("ratelimited"))))
        with (
            patch.object(executor, "cancel_component_run", AsyncMock()) as cancel,
            patch.object(executor, "log_error"),
        ):
            await stop_runs(ctx, make_client(), "U123", "C123", "100.1", [])
        assert first.stopped and second.stopped
        assert [c.args[1] for c in cancel.call_args_list] == [first.run_id, second.run_id]

    @pytest.mark.asyncio
    async def test_paused_run_with_a_decision_in_flight_is_stopped_live(self):
        entity = make_streaming_entity()
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        ctx.runs.attach_ts(event_context.run_id, "900.1")
        ctx.runs.park_paused(event_context)
        assert ctx.runs.claim_run(event_context.run_id)
        with (
            patch("agno.os.interfaces.slack.executor.cancel_component_run", AsyncMock()) as cancel,
            patch.object(executor, "cancel_paused", AsyncMock()) as paused_cancel,
        ):
            await stop_runs(ctx, make_client(), "U123", "C123", "100.1", ["900.1"])
        paused_cancel.assert_not_called()
        cancel.assert_awaited_once()
        assert event_context.stopped

    @pytest.mark.asyncio
    async def test_stop_while_the_model_calls_a_confirmation_tool_cancels_the_run(self, tmp_path):
        ran: list = []
        db = AsyncSqliteDb(db_file=str(tmp_path / "a.db"))
        holder: dict = {}

        async def press_stop():
            await stop_runs(holder["ctx"], holder["client"], "U123", "C123", "100.1", [])

        model = FakeModel(_DANGER_CALL, on_call=press_stop)
        agent = Agent(id="agent-1", model=model, tools=[_danger_tool("confirmation", ran)], db=db)
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        holder.update(ctx=ctx, client=client)
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        with patch.object(executor, "post_pause_card", AsyncMock()) as card:
            await run_event(event_context, client, ctx)
        stored = await agent.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        assert stored.status == RunStatus.cancelled
        assert model.calls == 1
        assert ran == []
        card.assert_not_called()
        assert ctx.runs.find_run(event_context.run_id) is None

    @pytest.mark.asyncio
    async def test_thread_stop_before_the_first_token_says_stopped(self):
        thinking = asyncio.Event()
        release = asyncio.Event()

        async def slow(*args, **kwargs):
            thinking.set()
            await release.wait()
            yield content("late answer")

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=slow)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        task = asyncio.ensure_future(run_event(event_context, client, ctx))
        await asyncio.wait_for(thinking.wait(), timeout=5)
        with patch.object(executor, "cancel_component_run", AsyncMock()):
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            release.set()
            await task
        assert STOPPED_TEXT in stream_text(client)
        assert "late answer" not in stream_text(client)

    @pytest.mark.asyncio
    async def test_stop_before_a_remote_run_names_its_id_cancels_it_there(self):
        from agno.agent import RemoteAgent

        entity = make_streaming_entity()
        entity.__class__ = type("FakeRemote", (RemoteAgent,), {})
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx)

        async def arun(*args, **kwargs):
            # The Stop lands before the remote run's first event
            event_context.stopped = True
            yield content("ok", run_id="remote-run")

        entity.arun = Mock(side_effect=arun)
        with patch.object(executor, "cancel_component_run", AsyncMock()) as cancel:
            await run_event(event_context, make_client(), ctx)
        assert [c.args[1] for c in cancel.call_args_list] == ["remote-run"]

    @pytest.mark.asyncio
    async def test_stop_during_a_refused_decision_wins(self):
        entity = make_streaming_entity()
        entity.aget_run_output = AsyncMock(return_value=Mock(content="", metadata=None, status=RunStatus.paused))
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        ctx.runs.attach_ts(event_context.run_id, "900.1")
        ctx.runs.park_paused(event_context, card_ts="card.1")
        # A decision is being submitted: it holds the claim, so Stop takes the live way
        assert ctx.runs.claim_run(event_context.run_id)
        with patch.object(executor, "cancel_component_run", AsyncMock()):
            await stop_runs(ctx, client, "U123", "C123", "100.1", ["900.1"])
        refusal = HTTPException(status_code=409, detail="already queued or executing")
        with patch.object(executor, "araise_if_ticket_owns_continue", AsyncMock(side_effect=refusal)):
            with pytest.raises(DecisionRefused):
                await continue_run(event_context, client, ctx, [])
        stopped_card = client.chat_update.call_args.kwargs
        assert (stopped_card["ts"], stopped_card["text"]) == ("card.1", "Stopped")
        assert ctx.runs.find_run(event_context.run_id) is None

    @pytest.mark.asyncio
    async def test_entity_without_cancel_gets_ephemeral(self):
        entity = Mock(spec=["id", "name", "arun", "aget_session"])
        entity.id, entity.name = "agent-1", "A"
        ctx = make_ctx(agent=entity, streaming=True)
        event_context = make_message_event_context(ctx)
        ctx.runs.register(event_context)
        client = make_client()
        await stop_runs(ctx, client, "U123", "C123", "100.1", [])
        assert client.chat_postEphemeral.call_args.kwargs["text"] == "This agent cannot be stopped."
        assert not event_context.stopped

    @pytest.mark.asyncio
    async def test_stop_after_completion_does_not_cancel_rerun_of_same_run_id(self):
        entity = make_streaming_entity([content("done")])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with patch("agno.os.interfaces.slack.executor.cancel_component_run", AsyncMock()) as cancel:
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            await run_event(make_message_event_context(ctx), client, ctx)
            await stop_runs(ctx, client, "U123", "C123", "100.1", [])
            await run_event(make_message_event_context(ctx), client, ctx)
        cancel.assert_not_called()
        assert len(entity.calls) == 2

    @pytest.mark.asyncio
    async def test_slack_side_stop_cancels_run_and_clears_status(self):
        gate = asyncio.Event()

        async def run(*args, **kwargs):
            yield content("a" * 200)
            await gate.wait()
            yield content("b" * 200)
            yield content("c" * 200)

        entity = make_streaming_entity()
        entity.arun = Mock(side_effect=run)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        client.chat_appendStream.side_effect = slack_error("stopped_by_user")
        with patch("agno.os.interfaces.slack.executor.cancel_component_run", AsyncMock()) as cancel:
            task = asyncio.ensure_future(run_event(event_context, client, ctx))
            await asyncio.sleep(0.05)
            gate.set()
            await task
        cancel.assert_awaited_once()
        client.chat_stopStream.assert_not_called()
        assert status_calls(client)[-1] == ""
        assert not any("error" in text.lower() for text in posted(client))


# -- Paused Stop through core's continue --

KINDS = ["confirmation", "audit", "required", "user_input", "external_execution"]


def _danger_tool(kind: str, ran: list):
    from agno.approval import approval

    def body(x: str) -> str:
        """Do a dangerous thing."""
        ran.append(x)
        return "done " + x

    if kind == "confirmation":
        return tool(requires_confirmation=True, name="danger")(body)
    if kind == "audit":
        return tool(requires_confirmation=True, name="danger")(approval(type="audit")(body))
    if kind == "required":
        return tool(name="danger")(approval(body))
    if kind == "user_input":
        return tool(requires_user_input=True, user_input_fields=["x"], name="danger")(body)
    return tool(external_execution=True, name="danger")(body)


_DANGER_CALL = {"id": "c1", "type": "function", "function": {"name": "danger", "arguments": json.dumps({"x": "boom"})}}


async def _approval_rows(db: Any) -> list:
    rows = await db.get_approvals()
    return list(rows[0] if isinstance(rows, tuple) else rows)


class TestPausedStop:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("entity_kind", ["agent", "team"])
    @pytest.mark.parametrize("kind", KINDS)
    async def test_stop_on_paused_run_persists_cancelled(self, entity_kind, kind, tmp_path):
        ran: list = []
        model = FakeModel(_DANGER_CALL)
        db = AsyncSqliteDb(db_file=str(tmp_path / "a.db"))
        danger = _danger_tool(kind, ran)
        if entity_kind == "agent":
            entity: Any = Agent(id="agent-1", model=model, tools=[danger], db=db)
            ctx = make_ctx(agent=entity, streaming=True)
        else:
            entity = Team(id="team-1", model=model, members=[Agent(model=FakeModel())], tools=[danger], db=db)
            ctx = make_ctx(agent=None, team=entity, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        await run_event(event_context, client, ctx)
        assert ctx.runs.is_parked(event_context.run_id)
        approvals_before = len(await _approval_rows(db))
        card_ts = ctx.runs.parked_cards(event_context.run_id)[0]

        await stop_runs(ctx, client, "U123", "C123", "100.1", list(event_context.streaming_message_ts))

        stored = await entity.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        assert model.calls == 1
        assert ran == []
        rows = await _approval_rows(db)
        if kind == "audit":
            new_rows = rows[approvals_before:]
            assert all((r.get("status") if isinstance(r, dict) else r.status) == "rejected" for r in new_rows)
        else:
            assert len(rows) == approvals_before
        if entity_kind == "team" and kind in ("required", "user_input"):
            # Core's Team continue refuses a pending admin approval and re-pauses on user input
            assert stored.status == RunStatus.paused
        else:
            assert stored.status == RunStatus.cancelled
        assert any(
            c.kwargs.get("ts") == card_ts and c.kwargs["text"] == "Stopped" for c in client.chat_update.call_args_list
        )
        assert status_calls(client)[-1] == ""
        assert ctx.runs.find_run(event_context.run_id) is None

    @pytest.mark.asyncio
    async def test_stop_without_ts_leaves_paused_run(self, tmp_path):
        model = FakeModel(_DANGER_CALL)
        db = AsyncSqliteDb(db_file=str(tmp_path / "a.db"))
        agent = Agent(id="agent-1", model=model, tools=[_danger_tool("confirmation", [])], db=db)
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        await run_event(event_context, client, ctx)
        await stop_runs(ctx, client, "U123", "C123", "100.1", [])
        stored = await agent.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        assert stored.status == RunStatus.paused
        assert ctx.runs.is_parked(event_context.run_id)

    @pytest.mark.asyncio
    async def test_stop_on_run_decided_elsewhere_starts_nothing(self, tmp_path):
        model = FakeModel(_DANGER_CALL)
        db = AsyncSqliteDb(db_file=str(tmp_path / "a.db"))
        agent = Agent(id="agent-1", model=model, tools=[_danger_tool("confirmation", [])], db=db)
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        await run_event(event_context, client, ctx)
        card_ts = ctx.runs.parked_cards(event_context.run_id)[0]
        # Decided through the AgentOS continue route: the tool runs and the run completes
        paused = await agent.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        for requirement in paused.active_requirements:
            requirement.confirm()
        await agent.acontinue_run(
            run_id=event_context.run_id,
            requirements=paused.active_requirements,
            session_id=event_context.session_id,
            user_id=event_context.user_id,
        )
        calls_before = model.calls

        with patch.object(agent, "acontinue_run", Mock()) as continue_again:
            await stop_runs(ctx, client, "U123", "C123", "100.1", list(event_context.streaming_message_ts))

        continue_again.assert_not_called()
        assert model.calls == calls_before
        stored = await agent.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        assert stored.status == RunStatus.completed
        frozen = client.chat_update.call_args.kwargs
        assert (frozen["ts"], frozen["text"]) == (card_ts, executor.NO_LONGER_ACTIVE_MESSAGE)


# -- Continuations --


def _parked_event_context(ctx: Any) -> EventContext:
    event_context = make_message_event_context(ctx)
    ctx.runs.register(event_context)
    ctx.runs.park_paused(event_context)
    return event_context


class TestContinue:
    @pytest.mark.asyncio
    async def test_continuation_streams_past_3900_chars_and_uploads_media(self):
        long_text = "x" * 5000
        image = Image(content=b"png", id="i1")
        entity = make_streaming_entity()
        entity.aget_run_output = AsyncMock(return_value=Mock(content="", metadata=None, status=RunStatus.paused))

        async def acontinue(**kwargs):
            yield content(long_text)
            yield RunCompletedEvent(run_id="r", images=[image])

        entity.acontinue_run = Mock(side_effect=acontinue)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.files_upload_v2 = AsyncMock()
        event_context = _parked_event_context(ctx)
        on_accepted = AsyncMock()
        with patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock()) as gate:
            ok = await continue_run(event_context, client, ctx, [], on_accepted=on_accepted)
        assert ok is True
        gate.assert_awaited_once()
        on_accepted.assert_awaited_once()
        assert long_text in stream_text(client)
        client.files_upload_v2.assert_awaited_once()
        assert status_calls(client)[0] == "Thinking..."
        assert ctx.runs.find_run(event_context.run_id) is None

    @pytest.mark.asyncio
    async def test_continuation_links_the_sources_cited_before_the_pause(self):
        before = Citations(urls=[UrlCitation(url="https://before.example/", title="Before")])
        after = Citations(urls=[UrlCitation(url="https://after.example/", title="After")])
        entity = make_streaming_entity()
        entity.aget_run_output = AsyncMock(
            return_value=RunOutput(run_id="r", status=RunStatus.paused, citations=before)
        )

        async def acontinue(**kwargs):
            yield RunContentEvent(run_id="r", content="the answer", citations=after)

        entity.acontinue_run = Mock(side_effect=acontinue)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock()):
            await continue_run(_parked_event_context(ctx), client, ctx, [])
        (stop,) = client.chat_stopStream.call_args_list
        assert stop.kwargs["blocks"] == sources_plans(
            {"https://before.example/": Source("Before"), "https://after.example/": Source("After")}
        )

    @pytest.mark.asyncio
    async def test_every_page_found_before_the_approval_is_listed_after_it(self, tmp_path):
        class CitingModel(FakeModel):
            async def ainvoke_stream(self, *args, **kwargs):
                response = self._respond()
                # OpenAI streams one page at a time, and the stored run keeps the last
                for name in "abc" if response.tool_calls else "":
                    page = UrlCitation(url=f"https://{name}.example", title=name)
                    yield ModelResponse(role="assistant", content=name, citations=Citations(urls=[page]))
                yield response

        db = AsyncSqliteDb(db_file=str(tmp_path / "a.db"))
        tools = [_danger_tool("confirmation", [])]
        agent = Agent(id="cites", model=CitingModel(_DANGER_CALL), tools=tools, db=db)
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        event_context = make_message_event_context(ctx)
        await run_event(event_context, client, ctx)
        paused = await agent.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        for requirement in paused.active_requirements:
            requirement.confirm()
        await continue_run(event_context, client, ctx, paused.active_requirements)
        listed = client.chat_stopStream.call_args_list[-1].kwargs["blocks"]
        assert listed == sources_plans({f"https://{name}.example": Source(name) for name in "abc"})

    @pytest.mark.asyncio
    @pytest.mark.parametrize("streaming", [True, False])
    @pytest.mark.parametrize(
        "end,text,listed",
        [
            ("waiting", "Found it.", False),
            ("card_stopped", "Found it.", True),
            ("stopped", "Found it.", True),
            ("cancelled", "Found it.", True),
            ("failed", "Found it.", True),
            ("raised", "Found it.", True),
            ("silent", "Found it.", True),
            ("answered", "Found it.", False),
            ("stopped", "", False),
            ("failed", "", False),
        ],
    )
    async def test_part_before_a_pause_lists_its_sources_when_no_word_follows(
        self, end, text, listed, streaming, tmp_path
    ):
        page = Citations(urls=[UrlCitation(url="https://a.example", title="A")])

        class CitingModel(FakeModel):
            async def ainvoke(self, *args, **kwargs):
                response = self._respond()
                response.content, response.citations = text, page
                return response

            async def ainvoke_stream(self, *args, **kwargs):
                response = self._respond()
                if response.tool_calls:
                    yield ModelResponse(role="assistant", content=text, citations=page)
                elif end == "stopped":
                    await stop_runs(ctx, client, "U123", "C123", "100.1", [])
                elif end == "cancelled":
                    await agent.acancel_run(event_context.run_id)
                elif end in ("failed", "raised"):
                    raise (RuntimeError if end == "failed" else ValueError)("the model broke")
                elif end == "silent":
                    response.content = ""
                yield response

        db = AsyncSqliteDb(db_file=str(tmp_path / "a.db"))
        agent = Agent(id="cites", model=CitingModel(_DANGER_CALL), tools=[_danger_tool("confirmation", [])], db=db)
        ctx = make_ctx(agent=agent, streaming=streaming)
        client = make_client()
        stored = {"ts": "900.1", "text": text, "blocks": [{"type": "rich_text"}]}
        client.chat_stopStream.side_effect = None
        client.chat_stopStream.return_value = {"message": stored}
        client.chat_postMessage.side_effect = None
        client.chat_postMessage.return_value = {"ts": "900.1", "message": stored}
        event_context = make_message_event_context(ctx)
        await run_event(event_context, client, ctx)
        if end == "card_stopped":
            event_context.streaming_message_ts = ["900.1"]
            await stop_runs(ctx, client, "U123", "C123", "100.1", ["900.1"])
        elif end != "waiting":
            run = await agent.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
            for requirement in run.active_requirements:
                requirement.confirm()
            await continue_run(event_context, client, ctx, run.active_requirements)
        (plan,) = sources_plans({"https://a.example": Source("A")})
        updates = [call.kwargs for call in client.chat_update.await_args_list]
        assert [update["ts"] for update in updates if plan in update.get("blocks", [])] == ["900.1"] * listed

    @pytest.mark.asyncio
    async def test_restarted_channel_run_streams_to_the_clicker(self):
        from agno.os.interfaces.slack.context import event_context_from_run

        entity = make_streaming_entity()
        stored = Mock(
            run_id="run-9",
            session_id="agent-1:C777:100.1",
            user_id="owner@example.com",
            content="",
            metadata=None,
            status=RunStatus.paused,
        )
        entity.aget_run_output = AsyncMock(return_value=stored)

        async def acontinue(**kwargs):
            yield content("resumed " * 40)

        entity.acontinue_run = Mock(side_effect=acontinue)
        ctx = make_ctx(agent=entity, streaming=True, approvers=["U_APPROVER"])
        client = make_client()
        client.users_lookupByEmail = AsyncMock(side_effect=Exception("users:read.email missing"))
        with patch("agno.os.interfaces.slack.context.log_warning"):
            event_context = await event_context_from_run(ctx, stored, client=client, channel="C777", team_id="T777")
        with patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock()):
            ok = await continue_run(event_context, client, ctx, [], clicker="U_APPROVER")
        assert ok is True
        assert client.chat_startStream.call_args.kwargs["recipient_user_id"] == "U_APPROVER"
        assert client.chat_startStream.call_args.kwargs["recipient_team_id"] == "T777"

    @pytest.mark.asyncio
    async def test_ticket_refusal_raises_before_accepting(self):
        from fastapi import HTTPException

        entity = make_streaming_entity()
        entity.aget_run_output = AsyncMock(return_value=Mock(content="", metadata=None, status=RunStatus.paused))
        entity.acontinue_run = Mock()
        ctx = make_ctx(agent=entity, streaming=True)
        on_accepted = AsyncMock()
        refusal = HTTPException(status_code=409, detail="already queued or executing")
        with patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock(side_effect=refusal)):
            with pytest.raises(DecisionRefused):
                await continue_run(_parked_event_context(ctx), make_client(), ctx, [], on_accepted=on_accepted)
        on_accepted.assert_not_called()
        entity.acontinue_run.assert_not_called()

    @pytest.mark.asyncio
    async def test_shutdown_during_continuation_ends_stream_and_status(self):
        entity = make_streaming_entity()
        entity.aget_run_output = AsyncMock(return_value=Mock(content="", metadata=None, status=RunStatus.paused))

        async def acontinue(**kwargs):
            yield content("partial " * 40)
            raise asyncio.CancelledError()

        entity.acontinue_run = Mock(side_effect=acontinue)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        event_context = _parked_event_context(ctx)
        with patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock()):
            with pytest.raises(asyncio.CancelledError):
                await continue_run(event_context, client, ctx, [])
        # The stopStream ends the status, so it is not cleared a second time
        client.chat_stopStream.assert_awaited_once()
        assert "" not in status_calls(client)
        assert ctx.runs.find_run(event_context.run_id) is None

    @pytest.mark.asyncio
    async def test_continue_failure_before_anything_shown_returns_false(self):
        entity = make_streaming_entity()
        entity.aget_run_output = AsyncMock(return_value=Mock(content="", metadata=None, status=RunStatus.paused))

        async def refuse(**kwargs):
            raise ValueError("Approval is still pending")
            yield

        entity.acontinue_run = Mock(side_effect=refuse)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock()):
            ok = await continue_run(_parked_event_context(ctx), client, ctx, [])
        assert ok is False
        assert status_calls(client)[-1] == ""

    @pytest.mark.asyncio
    async def test_native_refusal_raises_without_accepting(self):
        entity = make_streaming_entity(_uses_native_hitl=True)
        entity.aget_run_output = AsyncMock(
            return_value=Mock(content="", metadata={"native_hitl": {"pending": ["q1"]}}, status=RunStatus.paused)
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        on_accepted = AsyncMock()
        with patch(
            "agno.os.interfaces.slack.executor.adeliver_native_decisions", AsyncMock(side_effect=ValueError("expired"))
        ):
            with pytest.raises(DecisionRefused):
                await continue_run(_parked_event_context(ctx), client, ctx, [], on_accepted=on_accepted)
        on_accepted.assert_not_called()
        client.chat_postMessage.assert_not_called()

    @pytest.mark.asyncio
    async def test_native_tail_skips_first_leg_pause_but_passes_error(self):
        entity = make_streaming_entity(_uses_native_hitl=True)
        entity.aget_run_output = AsyncMock(
            return_value=Mock(content="", metadata={"native_hitl": {"pending": ["q1"]}}, status=RunStatus.paused)
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        submitted = Mock(metadata={"native_hitl": {"decisions": {"q1": {}}}}, events=[])

        async def stored(*args, **kwargs):
            yield content("first leg text " * 20)
            yield RunPausedEvent(run_id="r")
            yield RunErrorEvent(run_id="r", content="native process failed")

        on_accepted = AsyncMock()
        with (
            patch(
                "agno.os.interfaces.slack.executor.adeliver_native_decisions", AsyncMock(return_value=(submitted, None))
            ),
            patch("agno.os.interfaces.slack.executor.tail_stored", side_effect=stored),
            patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock()) as gate,
            patch("agno.os.interfaces.slack.executor.post_pause_card", AsyncMock()) as card,
        ):
            ok = await continue_run(_parked_event_context(ctx), client, ctx, [], on_accepted=on_accepted)
        assert ok is True
        on_accepted.assert_awaited_once()
        gate.assert_not_called()
        card.assert_not_called()
        text = stream_text(client)
        assert "first leg text" not in text
        assert "native process failed" in text

    @pytest.mark.asyncio
    async def test_second_native_approval_skips_the_earlier_legs(self):
        entity = make_streaming_entity(_uses_native_hitl=True)
        # The run's history holds the first decision; this click answers q2
        entity.aget_run_output = AsyncMock(
            return_value=Mock(
                content="",
                metadata={"native_hitl": {"pending": ["q2"], "decisions": {"q1": {}}}},
                status=RunStatus.paused,
            )
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        submitted = Mock(metadata={"native_hitl": {"decisions": {"q1": {}, "q2": {}}}}, events=[])

        async def stored(*args, **kwargs):
            yield content("Leg one. " * 20)
            yield RunContinuedEvent(run_id="r", external_agent_request_id="q1")
            yield content("Leg two. " * 20)
            yield RunPausedEvent(run_id="r")
            yield RunContinuedEvent(run_id="r", external_agent_request_id="q2")
            yield content("Leg three. " * 20)
            yield RunCompletedEvent(run_id="r")

        with (
            patch(
                "agno.os.interfaces.slack.executor.adeliver_native_decisions", AsyncMock(return_value=(submitted, None))
            ),
            patch("agno.os.interfaces.slack.executor.tail_stored", side_effect=stored),
            patch("agno.os.interfaces.slack.executor.post_pause_card", AsyncMock()) as card,
        ):
            await continue_run(_parked_event_context(ctx), client, ctx, [])
        text = stream_text(client)
        assert "Leg one." not in text and "Leg two." not in text
        assert "Leg three." in text
        card.assert_not_called()

    @pytest.mark.asyncio
    async def test_native_tail_renders_after_its_continuation(self):
        entity = make_streaming_entity(_uses_native_hitl=True)
        entity.aget_run_output = AsyncMock(
            return_value=Mock(content="", metadata={"native_hitl": {"pending": ["q1"]}}, status=RunStatus.paused)
        )
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        submitted = Mock(metadata={"native_hitl": {"decisions": {"q1": {}}}}, events=[])

        async def stored(*args, **kwargs):
            yield content("old " * 40)
            yield RunContinuedEvent(run_id="r", external_agent_request_id="q1")
            yield content("new answer " * 20)
            yield RunCompletedEvent(run_id="r")

        with (
            patch(
                "agno.os.interfaces.slack.executor.adeliver_native_decisions", AsyncMock(return_value=(submitted, None))
            ),
            patch("agno.os.interfaces.slack.executor.tail_stored", side_effect=stored),
        ):
            await continue_run(_parked_event_context(ctx), client, ctx, [])
        text = stream_text(client)
        assert "old old" not in text and "new answer" in text


class TestDenial:
    @pytest.mark.asyncio
    async def test_denied_call_reported_failed_closes_as_denied(self):
        requirement = RunRequirement(
            tool_execution=ToolExecution(tool_name="Bash", tool_call_id="tc1", requires_confirmation=True)
        )
        entity = make_streaming_entity()
        entity.aget_run_output = AsyncMock(return_value=Mock(content="", metadata=None, status=RunStatus.paused))

        async def acontinue(**kwargs):
            # A native harness reports the denied call as a failed one
            yield ToolCallCompletedEvent(
                run_id="r", tool=ToolExecution(tool_name="Bash", tool_call_id="tc1", tool_call_error=True)
            )
            yield content("I could not run it. " * 10)
            yield RunCompletedEvent(run_id="r")

        entity.acontinue_run = Mock(side_effect=acontinue)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        decision = ParsedDecision(requirement_id=requirement.id, pause_type="confirmation", approved=False)
        with patch.object(executor, "araise_if_ticket_owns_continue", AsyncMock()):
            await continue_run(_parked_event_context(ctx), client, ctx, [requirement], decisions=[decision])
        assert all(status == "complete" for _, status in final_cards(client))
        assert ("Bash: denied", "complete") in final_cards(client)


class TestStoredOutcome:
    """A native run's stream cut short by stream_expired or error: the stored run says how it ended."""

    def _entity(self, statuses: List[RunStatus]) -> Mock:
        entity = make_streaming_entity(_uses_native_hitl=True, db=None, hitl_timeout=0.05)
        reads = iter(statuses)

        async def aget_run_output(run_id, session_id=None, user_id=None):
            status = next(reads, statuses[-1])
            return RunOutput(
                run_id=run_id,
                session_id=session_id,
                user_id=user_id,
                agent_id="agent-1",
                content="the answer",
                status=status,
            )

        entity.aget_run_output = AsyncMock(side_effect=aget_run_output)
        return entity

    @staticmethod
    async def _expired(*args, **kwargs):
        # The mapper ends at a stream_expired frame with no terminal event
        async for _ in args[0]:
            pass
        return
        yield

    @pytest.mark.asyncio
    async def test_expired_stream_then_completed_run_renders_the_answer(self):
        entity = self._entity([RunStatus.running, RunStatus.completed])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with patch.object(executor, "map_background_stream_to_run_events", side_effect=self._expired):
            await run_event(make_message_event_context(ctx), client, ctx)
        assert "the answer" in stream_text(client)
        assert not any("error" in text.lower() for text in posted(client))

    @pytest.mark.asyncio
    async def test_run_that_never_ends_gets_the_error_reply_after_the_deadline(self):
        entity = self._entity([RunStatus.running])
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with (
            patch.object(executor, "map_background_stream_to_run_events", side_effect=self._expired),
            patch.object(executor, "log_error"),
        ):
            await run_event(make_message_event_context(ctx), client, ctx)
        assert any("Sorry, there was an error" in text for text in posted(client))
        assert entity.aget_run_output.await_count > 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("sandbox,answered", [(SimpleNamespace(execution_timeout=60), True), (None, False)])
    async def test_run_its_queue_ticket_still_owns_is_read_for_the_sandbox_execution_timeout(self, sandbox, answered):
        # hitl_timeout is 0.05 s; the work outlasts it while its queue ticket is still running, which only
        # the sandbox's execution_timeout covers: without a sandbox the ticket gets hitl_timeout again
        entity = self._entity([RunStatus.running] * 30 + [RunStatus.completed])
        entity.sandbox = sandbox
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        with (
            patch.object(executor, "map_background_stream_to_run_events", side_effect=self._expired),
            patch.object(executor, "log_error"),
            patch("agno.os.utils.run_ticket_active", AsyncMock(return_value=True)),
            patch("agno.os.utils._STORED_RUN_TICKET_RECHECK_SECONDS", 0.0),
        ):
            await run_event(make_message_event_context(ctx), client, ctx)
        assert ("the answer" in stream_text(client)) is answered
        assert any("Sorry, there was an error" in text for text in posted(client)) is (not answered)

    @pytest.mark.asyncio
    async def test_run_a_stopped_server_cut_says_it_was_not_answered(self):
        ctx = make_ctx(streaming=False)
        client = make_client()
        # The queue failed the run when its server stopped; its content is the draft it was cut in
        response = Mock(status=RunStatus.error, content="Half an answer", error_cause=RunErrorCause.worker_lost)
        with patch.object(executor, "log_error"):
            await executor.post_response(make_message_event_context(ctx), client, ctx, response)
        assert posted(client) == [WORKER_LOST_REPLY]


# -- A decision that could not be recorded --


class TestDecisionNotRecorded:
    @pytest.mark.asyncio
    async def test_failed_read_on_approve_keeps_the_card_live_and_a_retry_continues(self):
        from agno.os.interfaces.slack import hitl

        from .test_slack_hitl import _approved_blocks, _make_requirement, _paused_run, _submit_payload

        stored = _paused_run([_make_requirement()])
        reads = {"n": 0, "fail_at": None}

        async def aget_run_output(**kwargs):
            reads["n"] += 1
            if reads["n"] == reads["fail_at"]:
                raise RuntimeError("database pool timeout")
            # Each read is a fresh copy of the stored run, as the database returns it
            return _paused_run([_make_requirement()])

        async def acontinue(**kwargs):
            yield content("resumed " * 40)

        entity = make_streaming_entity()
        entity.db = None
        entity.aget_run_output = AsyncMock(side_effect=aget_run_output)
        entity.acontinue_run = Mock(side_effect=acontinue)
        ctx = make_ctx(agent=entity, streaming=True)
        client = make_client()
        client.chat_update = AsyncMock()
        client.chat_delete = AsyncMock()

        # The run read inside continue_run is the last read of a click; fail exactly that one
        with patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", AsyncMock()):
            probe_ctx = make_ctx(agent=entity, streaming=True)
            with patch.object(hitl, "continue_run", AsyncMock(return_value=True)):
                await hitl.handle_submit(_submit_payload(_approved_blocks()), make_client(), probe_ctx)
            reads_before_continue = reads["n"]
            reads["n"] = 0
            reads["fail_at"] = reads_before_continue + 1
            with patch.object(executor, "log_error"):
                await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

            texts = [c.kwargs.get("text") for c in client.chat_update.call_args_list]
            assert "Could not resume" not in texts
            assert [c.kwargs["text"] for c in client.chat_postEphemeral.call_args_list] == [
                "Could not record the decision. Please try again."
            ]
            entity.acontinue_run.assert_not_called()
            assert ctx.runs.claim_run(stored.run_id) is True
            ctx.runs.release_run(stored.run_id)

            reads["fail_at"] = None
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)
        entity.acontinue_run.assert_called_once()
        assert "resumed" in stream_text(client)
