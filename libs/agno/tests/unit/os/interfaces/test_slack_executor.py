import asyncio
import json
from types import SimpleNamespace
from typing import Any, List, Optional, Tuple
from unittest.mock import ANY, AsyncMock, Mock, patch

import httpx
import pytest
from fastapi import HTTPException

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb
from agno.media import Image
from agno.models.base import Model
from agno.models.response import ModelResponse, ToolExecution
from agno.os.interfaces.slack import executor
from agno.os.interfaces.slack import helpers as helpers_module
from agno.os.interfaces.slack import runs as runs_module
from agno.os.interfaces.slack.context import EventContext
from agno.os.interfaces.slack.events import STOPPED_TEXT
from agno.os.interfaces.slack.executor import DecisionRefused, continue_run, run_event, stop_runs
from agno.os.interfaces.slack.handlers import handle_message
from agno.os.interfaces.slack.types import ParsedDecision
from agno.os.job_queue import WORKER_LOST_REPLY
from agno.run import steer as steer_module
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
from agno.run.steering_management import InMemoryRunSteeringManager
from agno.run.workflow import WorkflowPausedEvent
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


@pytest.mark.asyncio
async def test_super_followup_recovers_only_referenced_links_from_the_thread():
    issue = "https://github.com/example/site/issues/52"
    pr = "https://github.com/example/site/pull/84"
    entity = make_streaming_entity([content("Review issue #52 and PR #"), content("84 in a sandbox?")])
    ctx, client = make_ctx(agent=entity, streaming=True), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx, text="Review Example/Site PR #84.")
    event.thread_context = [
        {"speaker": "assistant", "text": f"<{issue}|Issue #52> and <{pr}|PR #84>"},
        {"speaker": "assistant", "text": "See https://github.com/example/site/pull/912"},
    ]
    await run_event(event, client, ctx)
    text = stream_text(client)
    assert f"[example/site#52]({issue})" in text and f"[example/site#84]({pr})" in text
    assert "912" not in text


@pytest.mark.asyncio
async def test_super_followup_avoids_ambiguous_links_and_keeps_visible_links_once():
    issue = "https://github.com/example/site/issues/52"
    pr = "https://github.com/example/site/pull/84"
    entity = make_streaming_entity()
    reply = f"See <{issue}|Issue #52> and PR #84. Also issue #98 and PR #11."
    entity.arun = AsyncMock(return_value=RunOutput(status=RunStatus.completed, content=reply))
    ctx, client = make_ctx(agent=entity, streaming=False), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx, text=f"Review {pr}")
    event.thread_context = [
        {"speaker": "assistant", "text": f"{issue} https://github.com/example/site/issues/98"},
        {
            "speaker": "assistant",
            "text": "https://github.com/other/site/issues/98 https://github.com/other/site/issues/11",
        },
    ]
    await run_event(event, client, ctx)
    assert posted(client) == [reply + "\n\n" + pr]


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", ["Issue #52 in example/other is closed.", "Option #52 is cheaper.", "PR #52 passed."])
async def test_super_followup_skips_unrelated_references(reply):
    ctx, client = make_ctx(agent=make_streaming_entity([content(reply)])), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx)
    event.thread_context = [{"speaker": "assistant", "text": "https://github.com/example/site/issues/52"}]
    await run_event(event, client, ctx)
    assert stream_text(client) == reply


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "detail",
    [
        "fixes a bug in src/main.py",
        "changes libs/agno/agno/os/app.py",
        "passed CI/CD",
        "is on branch ab/slack-github-references",
    ],
)
async def test_super_followup_keeps_links_in_coding_replies(detail):
    link = "https://github.com/example/site/pull/84"
    reply = f"PR #84 {detail}."
    ctx, client = make_ctx(agent=make_streaming_entity([content(reply)])), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx, text=f"Review {link}.")
    await run_event(event, client, ctx)
    assert stream_text(client) == f"{reply}\n\n[example/site#84]({link})"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind, path", [("PR", "pull"), ("pull request", "pull"), ("issue", "issues")])
async def test_super_followup_respects_the_repository_before_a_reference(kind, path):
    reply = f"{kind} #84 is closed."
    ctx, client = make_ctx(agent=make_streaming_entity([content(reply)])), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx, text=f"Review another/site {kind} #84.")
    event.thread_context = [{"speaker": "assistant", "text": f"https://github.com/example/site/{path}/84"}]
    await run_event(event, client, ctx)
    assert stream_text(client) == reply


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "speaker, other",
    [
        ("U123", "another/site#84"),
        ("U123", "https://github.com/another/site/pull/84"),
        ("assistant", "another/site PR #84"),
        ("assistant", "PR #84 in `another/site`"),
        ("U123", "PR #84 (another/site)"),
        ("assistant", "In another/site, PR #84 is open"),
    ],
)
async def test_super_followup_skips_links_after_a_repository_switch(speaker, other):
    reply = "PR #84 passed."
    ctx, client = make_ctx(agent=make_streaming_entity([content(reply)])), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx, text="Did it pass?")
    event.thread_context = [
        {"speaker": "assistant", "text": "https://github.com/example/site/pull/84"},
        {"speaker": speaker, "text": f"Now checking {other}."},
    ]
    await run_event(event, client, ctx)
    assert stream_text(client) == reply


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
async def test_super_followup_scopes_repository_conflicts_to_each_number(streaming):
    reply = "PR #84 and issue #52 are closed."
    issue = "https://github.com/example/site/issues/52"
    entity = make_streaming_entity([content(reply)])
    if not streaming:
        entity.arun = AsyncMock(return_value=RunOutput(status=RunStatus.completed, content=reply))
    ctx, client = make_ctx(agent=entity, streaming=streaming), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx, text="Check `another/site` PR #84 and example/site issue #52.")
    event.thread_context = [
        {"speaker": "assistant", "text": f"https://github.com/example/site/pull/84 and {issue}"},
        {"speaker": "assistant", "text": "Checking upstream/lib PR #17."},
    ]
    await run_event(event, client, ctx)
    if streaming:
        assert stream_text(client) == f"{reply}\n\n[example/site#52]({issue})"
    else:
        assert posted(client) == [f"{reply}\n\n{issue}"]


@pytest.mark.asyncio
@pytest.mark.parametrize("partial", [False, True])
async def test_super_checks_the_whole_reply_including_run_completed(partial):
    link = "https://github.com/example/site/pull/84"
    reply = "PR #84 needs more work on issue #52."
    events: List[Any] = [content(reply)] if partial else []
    events.append(RunCompletedEvent(run_id="run-1", content=f"{reply} {link}" if partial else reply))
    ctx, client = make_ctx(agent=make_streaming_entity(events)), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    ctx.bot_user_id = BOT_USER_ID
    event = make_message_event_context(ctx, text=f"Review {link} and issue #52", type="app_mention", thread_ts="99.0")
    event.queued = partial
    await run_event(event, client, ctx)
    assert stream_text(client) == (f"{reply} {link}" if partial else f"{reply}\n\n[example/site#84]({link})")
    client.conversations_replies.assert_not_called()


def super_context(reply, *posts, **event_fields):
    """A Super Agent reply in a thread where the bot wrote these posts."""
    ctx, client = make_ctx(agent=make_streaming_entity([content(reply)]), streaming=True), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    event = make_message_event_context(ctx, thread_ts="99.0", **event_fields)
    event.thread_context = [{"speaker": "assistant", "text": post[:800]} for post in posts]
    return ctx, client, event


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        "Step #84 is done.",
        "Issue #84 is open.",
        "PR #84 in `example/client` is open.",
        "In example/client, PR #84 is open.",
        "PR #84, PR #85, and PR #86 in example/client are open.",
        "example/client#84 is open.",
        "Ran `gh view PR #84`.",
        "PR #84（example/client）は公開中です。",
    ],
)
async def test_super_reply_gets_no_link_for_a_number_that_is_not_that_pr(reply):
    ctx, client, event = super_context(reply, "https://github.com/example/site/pull/84")
    await run_event(event, client, ctx)
    assert stream_text(client) == reply


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        "PR#84 is open.",
        "The PR (#84) is open.",
        "PRs #83, #84 and #85 are open.",
        "The PR numbers are #83 and #84.",
        "| Type | Number |\n|---|---|\n| PR | #84 |",
        # Japanese and Chinese put no space around it
        "次はPR #84をレビューします。",
        "PR #84 changes src/app.py, and CI/CD shows 11/12 checks green.",
        "example/client#84 is open.",
        "PR #84 in example/client and PR #84 in example/site.",
    ],
)
async def test_super_reply_links_a_number_by_the_repository_it_names(reply):
    site, other = "https://github.com/example/site/pull/84", "https://github.com/example/client/pull/84"
    ctx, client, event = super_context(reply, f"{other} {site}" if "client" in reply else site)
    await run_event(event, client, ctx)
    named = [(name, link) for name, link in (("example/client", other), ("example/site", site)) if name in reply]
    footer = " · ".join(f"[{name}#84]({link})" for name, link in named or [("example/site", site)])
    assert stream_text(client) == f"{reply}\n\n{footer}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply, linked",
    [
        ('PR #84: "Fix login" (example/client)', False),
        ("### example/client\n\n- PR #84 is open", False),
        ("PR #84 fixes the build in IBM/AIX.", False),
        ("| PR | Repository |\n|---|---|\n| PR #84 | example/client |", False),
        # The repository stands beside the other number
        ("PR #84 waits for PR #7 in example/client.", True),
    ],
)
async def test_super_reply_gets_no_link_when_it_names_another_repository(reply, linked):
    pr = "https://github.com/example/site/pull/84"
    ctx, client, event = super_context(reply, pr)
    await run_event(event, client, ctx)
    assert stream_text(client) == reply + (f"\n\n[example/site#84]({pr})" if linked else "")


@pytest.mark.asyncio
@pytest.mark.parametrize("brief, linked", [("PR #84 adds the retry.", False), ("It waits for the login.", True)])
async def test_a_task_of_another_repository_rules_out_the_link_of_its_number(brief, linked):
    pr = "https://github.com/example/site/pull/84"
    tasks = [
        {"title": "Docs", "brief": f"Review PR #84 ({pr})."},
        {"title": "Login", "brief": f"Work in the repository example/client.\n{brief}"},
    ]
    ctx, client, event = super_context("PR #84 is open.", pr)
    tool = ToolExecution(tool_call_id="t1", tool_name="list_company_tasks", result=json.dumps({"data": tasks}))
    ctx.entity.arun = make_streaming_entity(
        [ToolCallCompletedEvent(run_id="run-1", tool=tool), content("PR #84 is open.")]
    ).arun
    await run_event(event, client, ctx)
    assert stream_text(client) == "PR #84 is open." + (f"\n\n[example/site#84]({pr})" if linked else "")


@pytest.mark.asyncio
async def test_super_reply_gets_no_link_for_a_number_two_repositories_have():
    posts = "https://github.com/example/site/pull/84 https://github.com/example/client/pull/84"
    reply = "PR #84 is open, and the team of example/client waits for it."
    ctx, client, event = super_context(reply, posts)
    await run_event(event, client, ctx)
    assert stream_text(client) == reply


@pytest.mark.asyncio
async def test_super_reply_says_how_many_links_it_leaves_out():
    links = [f"https://github.com/example/site/pull/{number}" for number in range(81, 89)]
    reply = "PRs #81, #82, #83, #84, #85, #86, #87 and #88 are open."
    ctx, client, event = super_context(reply, " ".join(links))
    await run_event(event, client, ctx)
    assert stream_text(client).endswith(f"[example/site#85]({links[4]}) · 3 more")


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
async def test_links_of_a_super_view_follow_it(streaming):
    pr = "https://github.com/example/site/pull/84"
    reply = '```slack-view\n{"title": "Reviews", "table": [["Item", "State"], ["PR #84", "open"]]}\n```'
    ctx, client, event = super_context(reply, pr)
    ctx.streaming = streaming
    if not streaming:
        ctx.entity.arun = AsyncMock(return_value=RunOutput(status=RunStatus.completed, content=reply))
    await run_event(event, client, ctx)
    view, links = [call.kwargs for call in client.chat_postMessage.await_args_list]
    assert view["blocks"] and links["text"] == pr


@pytest.mark.asyncio
async def test_super_reply_gets_no_link_from_the_cut_end_of_a_post():
    # The quote holds 800 characters, so the address of PR #8412 ends as the one of PR #84
    link = "https://github.com/example/site/pull/84"
    ctx, client, event = super_context("PR #84 is open.", "x" * (799 - len(link)) + f" {link}12")
    await run_event(event, client, ctx)
    assert stream_text(client) == "PR #84 is open."


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
async def test_super_reply_links_a_pr_whose_address_its_tool_read(streaming):
    pr, reply = "https://github.com/example/site/pull/84", "Review PR #84 first. It waits for PR #77 in example/client."
    tool = ToolExecution(tool_call_id="t1", tool_name="read_task", result=f'{{"brief": "Merge PR #84 ({pr})"}}')
    entity = make_streaming_entity([ToolCallCompletedEvent(run_id="run-1", tool=tool), content(reply)])
    if not streaming:
        entity.arun = AsyncMock(return_value=RunOutput(status=RunStatus.completed, content=reply, tools=[tool]))
    ctx, client = make_ctx(agent=entity, streaming=streaming), make_client()
    ctx.company = SimpleNamespace(report_background_runs=False, agent_os=None)
    await run_event(make_message_event_context(ctx, text="What is left?"), client, ctx)
    posts = stream_text(client) if streaming else posted(client)[-1]
    assert posts == f"{reply}\n\n" + (f"[example/site#84]({pr})" if streaming else pr)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "posts",
    [None, [], [{"speaker": "assistant", "text": "https://github.com/example/site/pull/84"}]],
    ids=["mention_in_a_thread", "thread_lookup_failed", "other_repository_in_the_thread"],
)
async def test_super_reply_gets_no_link_from_a_tool_the_thread_does_not_confirm(posts):
    ctx, client, event = super_context("PR #84 is open.")
    event.thread_context = posts
    tool = ToolExecution(tool_call_id="t1", tool_name="read_task", result="https://github.com/example/client/pull/84")
    ctx.entity.arun = make_streaming_entity(
        [ToolCallCompletedEvent(run_id="run-1", tool=tool), content("PR #84 is open.")]
    ).arun
    await run_event(event, client, ctx)
    assert stream_text(client) == "PR #84 is open."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "footer, linked", [("", False), ("\n\n<https://github.com/example/site/pull/84|example/site#84>", True)]
)
async def test_super_reply_gets_no_link_for_a_number_it_left_without_one_before(footer, linked):
    pr = "https://github.com/example/site/pull/84"
    ctx, client, event = super_context("Review PR #84 first.", f"Open: {pr}", "PR #84 adds the retry." + footer)
    await run_event(event, client, ctx)
    assert stream_text(client) == "Review PR #84 first." + (f"\n\n[example/site#84]({pr})" if linked else "")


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


# -- Steering a running run --

_RESEARCH_CALL = {
    "id": "c1",
    "type": "function",
    "function": {"name": "research", "arguments": json.dumps({"topic": "solar"})},
}


@pytest.fixture
def manager(monkeypatch) -> InMemoryRunSteeringManager:
    fresh = InMemoryRunSteeringManager()
    monkeypatch.setattr(steer_module, "_steering_manager", fresh)
    monkeypatch.setattr(executor, "_STEER_POLL_SECONDS", 0.01)
    return fresh


def _steering_scene(ctx: Any) -> Tuple[EventContext, EventContext]:
    """A started run in a thread, and a second message of the same person in that thread."""
    running = make_message_event_context(ctx, ts="100.1")
    follow_up = make_message_event_context(ctx, text="only the summary", ts="100.2", thread_ts="100.1")
    ctx.runs.register(running)
    ctx.runs.register(follow_up)
    ctx.runs.mark_started(running.run_id)
    return running, follow_up


class TestSteering:
    @pytest.mark.asyncio
    async def test_message_to_a_running_run_stops_its_tool_call_and_is_taken_in(self, manager, tmp_path):
        researching = asyncio.Event()

        async def research(topic: str) -> str:
            """Research a topic."""
            researching.set()
            # Nothing sets this: only the steer ends the call
            await asyncio.Event().wait()
            return "notes on " + topic

        model = FakeModel(_RESEARCH_CALL)
        agent = Agent(id="agent-1", model=model, tools=[research], db=AsyncSqliteDb(db_file=str(tmp_path / "a.db")))
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(researching.wait(), timeout=5)
        steering = asyncio.ensure_future(run_event(follow_up, client, ctx))
        await asyncio.wait_for(asyncio.gather(task, steering), timeout=5)
        # The follow-up joined the running run instead of starting a run of its own
        assert model.calls == 2
        stored = await agent.aget_run_output(run_id=running.run_id, session_id=running.session_id)
        assert "only the summary" in [m.content for m in stored.messages if m.role == "user"]
        assert "was interrupted" in [m.content for m in stored.messages if m.role == "tool"][0]
        assert manager.get_pending_steers(running.run_id) == []

    @pytest.mark.asyncio
    async def test_tool_call_the_message_stopped_closes_its_card_as_stopped(self, manager, tmp_path):
        researching = asyncio.Event()

        async def research(topic: str) -> str:
            """Research a topic."""
            researching.set()
            await asyncio.Event().wait()
            return "notes on " + topic

        agent = Agent(
            id="agent-1",
            model=FakeModel(_RESEARCH_CALL),
            tools=[research],
            db=AsyncSqliteDb(db_file=str(tmp_path / "a.db")),
        )
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(researching.wait(), timeout=5)
        steering = asyncio.ensure_future(run_event(follow_up, client, ctx))
        await asyncio.wait_for(asyncio.gather(task, steering), timeout=5)
        # The call did not fail, and the note the model reads is not shown
        assert final_cards(client) == [("research: stopped", "complete")]
        outputs = [
            chunk.get("output")
            for call in client.chat_appendStream.call_args_list + client.chat_stopStream.call_args_list
            for chunk in call.kwargs.get("chunks") or []
        ]
        assert not any(output and "was interrupted" in output for output in outputs)

    @pytest.mark.asyncio
    async def test_tool_that_cannot_be_interrupted_finishes_before_the_message_is_taken_in(self, manager, tmp_path):
        gate = asyncio.Event()
        researching = asyncio.Event()

        @tool(interruptible=False)
        async def research(topic: str) -> str:
            """Research a topic."""
            researching.set()
            await gate.wait()
            return "notes on " + topic

        model = FakeModel(_RESEARCH_CALL)
        agent = Agent(id="agent-1", model=model, tools=[research], db=AsyncSqliteDb(db_file=str(tmp_path / "a.db")))
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(researching.wait(), timeout=5)
        steering = asyncio.ensure_future(run_event(follow_up, client, ctx))
        await asyncio.sleep(0.05)
        gate.set()
        await asyncio.wait_for(asyncio.gather(task, steering), timeout=5)
        stored = await agent.aget_run_output(run_id=running.run_id, session_id=running.session_id)
        assert [m.content for m in stored.messages if m.role == "tool"] == ["notes on solar"]
        assert "only the summary" in [m.content for m in stored.messages if m.role == "user"]

    @pytest.mark.asyncio
    async def test_without_steer_interrupt_the_message_waits_for_the_tool_call(self, manager, tmp_path):
        gate = asyncio.Event()
        researching = asyncio.Event()

        async def research(topic: str) -> str:
            """Research a topic."""
            researching.set()
            await gate.wait()
            return "notes on " + topic

        model = FakeModel(_RESEARCH_CALL)
        agent = Agent(id="agent-1", model=model, tools=[research], db=AsyncSqliteDb(db_file=str(tmp_path / "a.db")))
        ctx = make_ctx(agent=agent, streaming=True, steer_interrupt=False)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(researching.wait(), timeout=5)
        steering = asyncio.ensure_future(run_event(follow_up, client, ctx))
        await asyncio.sleep(0.05)
        gate.set()
        await asyncio.wait_for(asyncio.gather(task, steering), timeout=5)
        stored = await agent.aget_run_output(run_id=running.run_id, session_id=running.session_id)
        # The tool call ran to its end, and the message joined the run after it
        assert [m.content for m in stored.messages if m.role == "tool"] == ["notes on solar"]
        assert "only the summary" in [m.content for m in stored.messages if m.role == "user"]
        assert model.calls == 2

    @pytest.mark.asyncio
    async def test_checkpointed_run_whose_model_call_was_stopped_took_the_message(self, manager, tmp_path):
        thinking = asyncio.Event()

        async def on_call() -> None:
            # Only the first model call waits, for the steer to stop it
            if not thinking.is_set():
                thinking.set()
                await asyncio.Event().wait()

        model = FakeModel(on_call=on_call)
        agent = Agent(
            id="agent-1",
            model=model,
            checkpoint="tool-batch",
            db=AsyncSqliteDb(db_file=str(tmp_path / "a.db")),
        )
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(thinking.wait(), timeout=5)
        steering = asyncio.ensure_future(run_event(follow_up, client, ctx))
        await asyncio.wait_for(asyncio.gather(task, steering), timeout=5)
        # The run answered the message, which a checkpoint without a tool result leaves pending
        assert model.calls == 1
        stored = await agent.aget_run_output(run_id=running.run_id, session_id=running.session_id)
        assert "only the summary" in [m.content for m in stored.messages if m.role == "user"]
        assert manager.get_pending_steers(running.run_id) == []

    @pytest.mark.asyncio
    async def test_steer_of_a_run_that_ends_first_is_withdrawn(self, manager):
        ctx = make_ctx(agent=Agent(id="agent-1", model=FakeModel()), streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        steering = asyncio.ensure_future(executor._steer_running(follow_up, client, ctx))
        await asyncio.sleep(0.05)
        assert len(manager.get_pending_steers(running.run_id)) == 1
        # The run ends with no tool batch left to take the message in
        ctx.runs.unregister(running.run_id)
        assert await asyncio.wait_for(steering, timeout=5) is False
        assert manager.get_pending_steers(running.run_id) == []
        assert posted(client) == []

    @pytest.mark.asyncio
    async def test_follow_up_is_not_steered_when_steering_is_off(self, manager):
        ctx = make_ctx(agent=Agent(id="agent-1", model=FakeModel()), streaming=True, steer=False)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        assert await asyncio.wait_for(executor._steer_running(follow_up, client, ctx), timeout=5) is False
        assert manager.get_pending_steers(running.run_id) == []
        assert posted(client) == []

    @pytest.mark.asyncio
    async def test_choice_on_a_view_is_not_steered(self, manager):
        ctx = make_ctx(agent=Agent(id="agent-1", model=FakeModel()), streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        # A click on a view's choice is a turn of its own, even while the same person's run is going
        follow_up.choice = 1
        assert await asyncio.wait_for(executor._steer_running(follow_up, client, ctx), timeout=5) is False
        assert manager.get_pending_steers(running.run_id) == []
        assert posted(client) == []

    @pytest.mark.asyncio
    async def test_steer_a_run_drops_as_it_ends_runs_on_its_own(self, manager, tmp_path):
        hooking = asyncio.Event()

        # Work after the answer: a steer sent then is not taken in, and is dropped when the run ends
        async def audit(run_output: Any, agent: Agent) -> None:
            hooking.set()
            await asyncio.sleep(0.2)

        model = FakeModel()
        agent = Agent(id="agent-1", model=model, post_hooks=[audit], db=AsyncSqliteDb(db_file=str(tmp_path / "a.db")))
        ctx = make_ctx(agent=agent, streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(hooking.wait(), timeout=5)
        steering = asyncio.ensure_future(run_event(follow_up, client, ctx))
        await asyncio.wait_for(asyncio.gather(task, steering), timeout=5)
        assert model.calls == 2

    @pytest.mark.asyncio
    async def test_steer_of_a_paused_run_is_withdrawn(self, manager):
        ctx = make_ctx(agent=Agent(id="agent-1", model=FakeModel()), streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        steering = asyncio.ensure_future(executor._steer_running(follow_up, client, ctx))
        await asyncio.sleep(0.05)
        ctx.runs.park_paused(running)
        # The message is left to the path that says the run waits on a decision
        assert await asyncio.wait_for(steering, timeout=5) is False
        assert manager.get_pending_steers(running.run_id) == []
        assert posted(client) == []

    @pytest.mark.asyncio
    async def test_steer_whose_pending_read_fails_is_withdrawn(self, manager):
        ctx = make_ctx(agent=Agent(id="agent-1", model=FakeModel()), streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        with (
            patch.object(manager, "aget_pending_steers", AsyncMock(side_effect=RuntimeError("down"))),
            patch.object(executor, "log_error"),
        ):
            assert await asyncio.wait_for(executor._steer_running(follow_up, client, ctx), timeout=5) is False
        assert manager.get_pending_steers(running.run_id) == []
        assert posted(client) == []

    @pytest.mark.asyncio
    async def test_message_of_another_person_is_not_steered(self, manager):
        ctx = make_ctx(agent=Agent(id="agent-1", model=FakeModel()), streaming=True)
        client = make_client()
        running = make_message_event_context(ctx, ts="100.1")
        other = make_message_event_context(ctx, text="only the summary", ts="100.2", thread_ts="100.1", user="U456")
        ctx.runs.register(running)
        ctx.runs.register(other)
        ctx.runs.mark_started(running.run_id)
        assert await executor._steer_running(other, client, ctx) is False
        assert manager.get_pending_steers(running.run_id) == []

    @pytest.mark.asyncio
    async def test_message_to_a_running_team_run_stops_its_tool_call_and_is_taken_in(self, manager, tmp_path):
        researching = asyncio.Event()

        async def research(topic: str) -> str:
            """Research a topic."""
            researching.set()
            await asyncio.Event().wait()
            return "notes on " + topic

        model = FakeModel(_RESEARCH_CALL)
        team = Team(
            id="team-1",
            model=model,
            members=[Agent(model=FakeModel())],
            tools=[research],
            db=AsyncSqliteDb(db_file=str(tmp_path / "t.db")),
        )
        ctx = make_ctx(agent=None, team=team, streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        task = asyncio.ensure_future(run_event(running, client, ctx))
        await asyncio.wait_for(researching.wait(), timeout=5)
        steering = asyncio.ensure_future(run_event(follow_up, client, ctx))
        await asyncio.wait_for(asyncio.gather(task, steering), timeout=5)
        assert model.calls == 2
        stored = await team.aget_run_output(run_id=running.run_id, session_id=running.session_id)
        assert "only the summary" in [m.content for m in stored.messages if m.role == "user"]
        assert "was interrupted" in [m.content for m in stored.messages if m.role == "tool"][0]
        assert final_cards(client) == [("research: stopped", "complete")]

    @pytest.mark.asyncio
    async def test_entity_that_cannot_be_steered_leaves_the_message_to_run_on_its_own(self, manager):
        ctx = make_ctx(agent=make_streaming_entity(), streaming=True)
        client = make_client()
        running, follow_up = _steering_scene(ctx)
        assert await asyncio.wait_for(executor._steer_running(follow_up, client, ctx), timeout=5) is False
        assert manager.get_pending_steers(running.run_id) == []
        assert posted(client) == []
