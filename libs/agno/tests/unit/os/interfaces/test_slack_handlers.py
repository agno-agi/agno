import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

pytest.importorskip("slack_sdk", reason="slack_sdk not installed")

from agno.os.interfaces.slack import Slack, helpers
from agno.os.interfaces.slack.context import event_context_from_run, new_event_context
from agno.os.interfaces.slack.handlers import (
    _NOT_LINKED_MESSAGE,
    handle_app_home_opened,
    handle_assistant_thread_started,
    handle_dismiss,
    handle_message,
    handle_session_stopped,
    should_process,
)
from agno.os.interfaces.slack.helpers import DEFAULT_SUGGESTED_PROMPTS, LookupCache, slack_run_id
from agno.os.interfaces.slack.ids import ACTION_DISMISS
from agno.os.interfaces.slack.security import _PERMISSIONS_UNAVAILABLE_MESSAGE, _SLACK_UNAVAILABLE_MESSAGE

from .conftest import (
    BOT_ID,
    BOT_USER_ID,
    SIGNING_SECRET,
    TOKEN,
    make_action_body,
    make_agent_mock,
    make_async_client_mock,
    make_ctx,
    make_event_body,
    make_stop_body,
    slack_error,
)

_EXECUTOR = "agno.os.interfaces.slack.handlers.executor"
JWT_KEY = "slack-handlers-jwt-verification-key-at-least-32-chars"


# -- should_process --


@pytest.mark.parametrize(
    "event, expected",
    [
        ({"type": "message", "user": "U1", "text": "hi"}, True),
        # "Also send to channel" replies are answered
        ({"type": "message", "subtype": "thread_broadcast", "user": "U1", "text": "hi"}, True),
        ({"type": "message", "subtype": "message_changed", "user": "U1"}, False),
        ({"type": "message", "subtype": "channel_name", "user": "U1", "text": "renamed the channel"}, False),
        ({"type": "message", "subtype": "pinned_item", "user": "U1", "text": "pinned a message"}, False),
        ({"type": "message", "subtype": "bot_add", "user": "U1", "text": "added an integration"}, False),
        ({"type": "message", "subtype": "me_message", "user": "U1", "text": "is stuck"}, True),
        ({"type": "message", "bot_id": BOT_ID, "text": "own"}, False),
        ({"type": "message", "user": BOT_USER_ID, "text": "own"}, False),
        ({"type": "message", "bot_id": "B_OTHER", "text": "other app"}, False),
        ({"type": "message", "subtype": "bot_message", "text": "legacy bot"}, False),
        ({"type": "message", "subtype": "file_share", "user": "U1", "text": "a file"}, True),
    ],
)
def test_should_process(event, expected):
    ctx = make_ctx()
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    assert should_process(event, ctx) is expected


def test_should_process_logs_why_an_event_is_skipped():
    ctx = make_ctx()
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    with patch("agno.os.interfaces.slack.handlers.log_debug") as debug:
        assert should_process({"type": "message", "bot_id": "B_OTHER", "text": "other app"}, ctx) is False
    debug.assert_called_once()
    assert debug.call_args.args[0].startswith("Slack event skipped: another app's message")


def test_should_process_other_apps_when_opted_in():
    ctx = make_ctx(respond_to_other_apps=True)
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    assert should_process({"type": "message", "bot_id": "B_OTHER", "text": "hi"}, ctx) is True


def test_should_process_skips_bot_messages_while_own_ids_are_unknown():
    # auth.test failed, so the bot's own reply cannot be told apart from another app's
    ctx = make_ctx(respond_to_other_apps=True)
    assert should_process({"type": "message", "bot_id": "B_SELF_UNKNOWN", "text": "my own reply"}, ctx) is False
    assert should_process({"type": "message", "user": "U1", "text": "a person"}, ctx) is True


# -- slack_run_id --


def test_slack_run_id_is_one_id_per_message_and_instance():
    first = slack_run_id("T1", "agent-1", "C1", "1.0")
    assert first == slack_run_id("T1", "agent-1", "C1", "1.0")
    assert first != slack_run_id("T1", "agent-1", "C1", "2.0")
    assert first != slack_run_id("T1", "agent-1", "C2", "1.0")
    assert first != slack_run_id("T1", "agent-2", "C1", "1.0")
    # Each choice on a view is its own run
    assert first != slack_run_id("T1", "agent-1", "C1", "1.0", 0)
    assert slack_run_id("T1", "agent-1", "C1", "1.0", 0) != slack_run_id("T1", "agent-1", "C1", "1.0", 1)


def test_app_mention_and_message_for_one_message_share_a_run_id():
    ctx = make_ctx()
    mention = new_event_context(make_event_body(event_type="app_mention", event_id="Ev1"), ctx)
    message = new_event_context(make_event_body(event_type="message", event_id="Ev2"), ctx)
    assert mention.run_id == message.run_id


# -- handle_message --


def _thread_ctx(**settings):
    ctx = make_ctx(reply_to_thread_after_mention=True, **settings)
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    return ctx


def _thread_reply(ts: str = "100.9", **event):
    return make_event_body(
        **{"channel_type": "channel", "thread_ts": "100.0", "ts": ts, "event_id": f"Ev{ts}", **event}
    )


def test_thread_followups_require_a_boolean():
    with pytest.raises(TypeError, match="reply_to_thread_after_mention"):
        make_ctx(reply_to_thread_after_mention="yes")


def test_relevant_only_requires_a_boolean():
    with pytest.raises(TypeError, match="reply_to_relevant_only"):
        make_ctx(reply_to_relevant_only="yes")


@pytest.mark.parametrize(
    "kind", ["mentions only", "workflow", "remote agent", "remote team", "remote workflow", "external agent"]
)
def test_relevant_only_has_no_effect_where_it_cannot_apply(kind):
    from agno.agent import RemoteAgent
    from agno.agents.base import BaseExternalAgent
    from agno.team import RemoteTeam
    from agno.workflow import RemoteWorkflow, Workflow

    external = make_agent_mock()
    external.__class__ = type("FakeExternal", (BaseExternalAgent,), {})
    entity = {
        "mentions only": {"agent": make_agent_mock()},
        "workflow": {"workflow": Workflow(name="wf")},
        "remote agent": {"agent": RemoteAgent(base_url="http://localhost:7777", agent_id="agent-1")},
        "remote team": {"team": RemoteTeam(base_url="http://localhost:7777", team_id="team-1")},
        "remote workflow": {"workflow": RemoteWorkflow(base_url="http://localhost:7777", workflow_id="wf-1")},
        "external agent": {"agent": external},
    }[kind]
    # Under mentions only no unmentioned channel message arrives, and only a local Agent or Team gets skip_reply
    with (
        patch.object(RemoteAgent, "name", None),
        patch.object(RemoteTeam, "name", None),
        patch.object(RemoteWorkflow, "name", None),
        patch("agno.os.interfaces.slack.slack.log_warning") as warning,
    ):
        slack = Slack(
            **entity,
            token=TOKEN,
            signing_secret=SIGNING_SECRET,
            reply_to_mentions_only=kind == "mentions only",
            reply_to_relevant_only=True,
        )
    assert slack.ctx.reply_to_relevant_only is False
    warning.assert_called_once()
    assert "reply_to_relevant_only has no effect" in warning.call_args.args[0]


@pytest.mark.asyncio
async def test_channel_message_to_a_workflow_with_relevant_only_is_answered_as_without_it():
    from agno.workflow import Workflow

    ctx = make_ctx(agent=None, workflow=Workflow(name="wf"), reply_to_mentions_only=False, reply_to_relevant_only=True)
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(make_event_body(channel_type="channel", ts="100.1", text="lunch at 1?"), client, ctx)
    event_context = run.await_args.args[0]
    assert (event_context.thread_context, event_context.channel_message) == (None, False)


@pytest.mark.parametrize(
    "kind, settings, warns",
    [
        ("agent", {}, True),
        ("agent", {"reply_to_thread_after_mention": True, "reply_to_mentions_only": False}, True),
        ("workflow", {"reply_to_thread_after_mention": True}, True),
        ("agent", {"reply_to_thread_after_mention": True}, False),
        ("agent", {"reply_to_relevant_only": True, "reply_to_mentions_only": False}, False),
    ],
)
def test_relevant_instructions_without_a_skip_decision_warn(kind, settings, warns):
    from agno.agent import Agent
    from agno.workflow import Workflow

    entity = {"agent": {"agent": Agent(id="assistant")}, "workflow": {"workflow": Workflow(name="wf")}}[kind]
    with patch("agno.os.interfaces.slack.slack.log_warning") as warning:
        Slack(
            **entity,
            **settings,
            token=TOKEN,
            signing_secret=SIGNING_SECRET,
            relevant_instructions="Only answer VPN questions.",
        )
    assert warning.called is warns


@pytest.mark.asyncio
async def test_untagged_turn_gets_fresh_context_without_a_classifier():
    from agno.agent import Agent

    from .test_slack_executor import FakeModel

    model = FakeModel()
    ctx = _thread_ctx(agent=Agent(id="assistant", model=model))
    client = make_async_client_mock()
    messages = [
        {"user": "U456", "text": "Can the cards fill the row?", "ts": "100.0"},
        {"user": BOT_USER_ID, "text": "May I open the PR?", "ts": "100.1"},
    ]
    client.conversations_replies.return_value = {"messages": messages}
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_thread_reply(ts="100.2", text="yes"), client, ctx)
        followup = run.await_args.args[0]
        assert followup.text == "yes"
        assert followup.thread_context[-1] == {"speaker": "assistant", "text": "May I open the PR?"}
        messages.extend({"user": "U123", "text": str(i)} for i in range(12))
        await handle_message(_thread_reply(ts="100.3", text="thanks"), client, ctx)
        recent = run.await_args.args[0].thread_context
        assert len(recent) == 9 and recent[0]["text"] == messages[0]["text"] and recent[-1]["text"] == "11"
        await handle_message(
            _thread_reply(ts="101.1", event_type="app_mention", text=f"<@{BOT_USER_ID}> status?"), client, ctx
        )
        assert run.await_args.args[0].thread_context is None
        await handle_message(make_event_body(text="hi"), client, ctx)
        assert run.await_args.args[0].thread_context is None
        assert run.await_count == 4 and model.calls == 0
        assert client.conversations_replies.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("relevant_only", [True, False])
async def test_channel_message_can_be_skipped_only_with_relevant_only(relevant_only):
    from agno.agent import Agent

    from .test_slack_executor import FakeModel

    agent = Agent(id="assistant", model=FakeModel())
    ctx = make_ctx(agent=agent, reply_to_mentions_only=False, reply_to_relevant_only=relevant_only)
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(make_event_body(channel_type="channel", ts="100.1", text="lunch at 1?"), client, ctx)
        assert run.await_args.args[0].thread_context == ([] if relevant_only else None)
        mention = make_event_body(channel_type="channel", ts="100.2", text=f"<@{BOT_USER_ID}> status?")
        await handle_message(mention, client, ctx)
        assert run.await_args.args[0].thread_context is None
        await handle_message(make_event_body(channel="D1", ts="100.4", text="hi"), client, ctx)
        assert run.await_args.args[0].thread_context is None
        assert run.await_count == 3
    client.conversations_replies.assert_not_awaited()


@pytest.mark.asyncio
async def test_thread_the_agent_answered_in_since_the_last_reply_is_shown_to_it():
    from agno.agent import Agent

    from .test_slack_executor import FakeModel

    agent = Agent(id="assistant", model=FakeModel())
    ctx = make_ctx(agent=agent, reply_to_mentions_only=False, reply_to_relevant_only=True)
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    thread = [{"ts": "100.0", "user": "U123", "text": "who can plan my release day?"}]
    client = make_async_client_mock()
    client.conversations_replies = AsyncMock(side_effect=lambda **_: {"messages": list(thread)})
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        # Sent while the agent still works on its answer
        remark = make_event_body(channel_type="channel", thread_ts="100.0", ts="100.1", text="it is on Friday")
        await handle_message(remark, client, ctx)
        assert run.await_args.args[0].thread_context == []
        thread.append({"ts": "100.2", "user": BOT_USER_ID, "text": "Do you want to start at 9?"})
        answer = make_event_body(channel_type="channel", thread_ts="100.0", ts="100.3", text="no, 10")
        await handle_message(answer, client, ctx)
        assert [quoted["speaker"] for quoted in run.await_args.args[0].thread_context] == ["U123", "assistant"]


@pytest.mark.asyncio
@pytest.mark.parametrize("channel_type", ["channel", "group", "mpim"])
async def test_untagged_followup_uses_same_thread_and_reply_senders_permissions(channel_type):
    ctx = Slack(
        agent=make_agent_mock(),
        token=TOKEN,
        signing_secret=SIGNING_SECRET,
        users={"U123": "alice", "U456": "bob"},
        reply_to_thread_after_mention=True,
    ).ctx
    ctx.bot_user_id = BOT_USER_ID
    client = make_async_client_mock()
    root = make_event_body(event_type="app_mention", channel_type=channel_type, text=f"<@{BOT_USER_ID}> what's open?")
    root_ts = root["event"]["ts"]
    reply = make_event_body(
        channel_type=channel_type, text="Tell me more", thread_ts=root_ts, ts="1700000001.1", user="U456"
    )
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(root, client, ctx)
        await handle_message(reply, client, ctx)
        reply["event"].update(user="U789", ts="1700000002.1")
        await handle_message(reply, client, ctx)
    first, second = [call.args[0] for call in run.await_args_list]
    assert first.session_id == second.session_id
    assert (first.user_id, second.user_id, second.text) == ("alice", "bob", "Tell me more")
    client.chat_postEphemeral.assert_awaited_once()
    # The mention opened the thread, so no reply asks Slack for it
    client.conversations_replies.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "messages",
    [
        [{"ts": "100.0", "user": "U1", "text": f"<@{BOT_USER_ID}> what's open?"}],
        [{"ts": "100.0", "user": "U1", "text": "anyone?"}, {"ts": "100.1", "user": "U2", "text": f"<@{BOT_USER_ID}>"}],
        [{"ts": "100.0", "user": BOT_USER_ID, "text": "Weekly summary is ready."}],
        [{"ts": "100.0", "user": "U1", "text": "anyone?"}, {"ts": "100.1", "bot_id": BOT_ID, "text": "On it."}],
    ],
    ids=["opener-mention", "mid-thread-mention", "own-opener", "own-reply"],
)
async def test_untagged_reply_runs_in_a_thread_that_engages_the_bot(messages):
    ctx, client = _thread_ctx(), make_async_client_mock()
    client.conversations_replies.return_value = {"messages": messages}
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_thread_reply(), client, ctx)
    run.assert_awaited_once()
    client.conversations_replies.assert_awaited_once_with(channel="C123", ts="100.0", limit=200)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "messages",
    [
        [],
        [{"ts": "100.0", "user": "U1", "text": "<@U_OTHER>"}],
        [{"ts": "100.0", "user": "U1", "text": "lunch?"}, {"ts": "100.1", "bot_id": "B_OTHER", "text": "Sure."}],
        None,
    ],
)
async def test_untagged_reply_is_skipped_in_a_thread_that_does_not_engage_the_bot(messages):
    ctx, client = _thread_ctx(), make_async_client_mock()
    if messages is None:
        client.conversations_replies.side_effect = slack_error("missing_scope")
    else:
        client.conversations_replies.return_value = {"messages": messages}
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_thread_reply(), client, ctx)
    run.assert_not_awaited()
    client.conversations_replies.assert_awaited_once_with(channel="C123", ts="100.0", limit=200)
    assert ctx.runs.find("C123", "100.0") == []


@pytest.mark.asyncio
async def test_thread_lookup_reads_on_until_a_page_engages_the_bot():
    ctx, client = _thread_ctx(), make_async_client_mock()
    client.conversations_replies.side_effect = [
        {"messages": [{"ts": "100.0", "user": "U1", "text": "anyone?"}], "response_metadata": {"next_cursor": "c1"}},
        {"messages": [{"ts": "100.5", "user": "U2", "text": f"<@{BOT_USER_ID}> help"}]},
    ]
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_thread_reply(), client, ctx)
    run.assert_awaited_once()
    assert [call.kwargs.get("cursor") for call in client.conversations_replies.await_args_list] == [None, "c1"]


@pytest.mark.asyncio
@pytest.mark.parametrize("engaged", [True, False])
async def test_thread_lookup_is_asked_once_per_thread(engaged):
    ctx, client = _thread_ctx(), make_async_client_mock()
    text = f"<@{BOT_USER_ID}> hi" if engaged else "lunch?"
    client.conversations_replies.return_value = {"messages": [{"ts": "100.0", "user": "U1", "text": text}]}
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        for ts in ("100.1", "100.2", "100.3"):
            await handle_message(_thread_reply(ts), client, ctx)
    assert run.await_count == (3 if engaged else 0)
    client.conversations_replies.assert_awaited_once()


@pytest.mark.asyncio
async def test_thread_found_closed_is_asked_again_once_that_answer_ends():
    ctx, client = _thread_ctx(), make_async_client_mock()
    opener = {"ts": "100.0", "user": "U1", "text": "anyone?"}
    client.conversations_replies.side_effect = [
        {"messages": [opener]},
        # The bot posted in the thread by a route no event reports, such as an agent's Slack tool
        {"messages": [opener, {"ts": "100.2", "user": BOT_USER_ID, "text": "Posting the numbers here."}]},
    ]
    with (
        patch("agno.os.interfaces.slack.handlers._THREAD_CLOSED_SECONDS", 0.0),
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run,
    ):
        await handle_message(_thread_reply("100.1"), client, ctx)
        await handle_message(_thread_reply("100.3"), client, ctx)
        await handle_message(_thread_reply("100.4"), client, ctx)
    assert [call.args[0].message_ts for call in run.await_args_list] == ["100.3", "100.4"]
    assert client.conversations_replies.await_count == 2


@pytest.mark.asyncio
async def test_known_thread_still_offers_skip_when_slack_cannot_refresh_it():
    from agno.agent import Agent

    ctx, client = _thread_ctx(agent=Agent(id="assistant")), make_async_client_mock()
    client.conversations_replies.side_effect = [
        slack_error("ratelimited"),
        {"messages": [{"ts": "100.0", "user": "U1", "text": "Project Cedar"}]},
    ]
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(
            _thread_reply("100.1", event_type="app_mention", text=f"<@{BOT_USER_ID}> help"), client, ctx
        )
        await handle_message(_thread_reply("100.2", text="And Friday?"), client, ctx)
        await handle_message(_thread_reply("100.3", text="And Monday?"), client, ctx)
    mention, unavailable, refreshed = [call.args[0] for call in run.await_args_list]
    assert mention.thread_context is None
    assert unavailable.thread_context == []
    assert refreshed.thread_context == [{"speaker": "U1", "text": "Project Cedar"}]


@pytest.mark.asyncio
async def test_failed_thread_lookup_is_asked_again():
    ctx, client = _thread_ctx(), make_async_client_mock()
    client.conversations_replies.side_effect = [
        slack_error("ratelimited"),
        {"messages": [{"ts": "100.0", "user": "U1", "text": f"<@{BOT_USER_ID}> hi"}]},
    ]
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_thread_reply("100.1"), client, ctx)
        await handle_message(_thread_reply("100.2"), client, ctx)
    run.assert_awaited_once()
    assert client.conversations_replies.await_count == 2


@pytest.mark.asyncio
async def test_failed_thread_lookup_warns_once_not_per_reply():
    ctx, client = _thread_ctx(), make_async_client_mock()
    client.conversations_replies.side_effect = slack_error("missing_scope")
    with (
        patch("agno.os.interfaces.slack.handlers.log_warning") as warning,
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run,
    ):
        for ts in ("100.1", "100.2", "100.3"):
            await handle_message(_thread_reply(ts), client, ctx)
    run.assert_not_awaited()
    assert warning.call_count == 1


@pytest.mark.asyncio
async def test_mention_opens_a_thread_an_earlier_lookup_found_closed():
    ctx, client = _thread_ctx(), make_async_client_mock()
    client.conversations_replies.return_value = {"messages": [{"ts": "100.0", "user": "U1", "text": "anyone?"}]}
    mention = _thread_reply("100.2", event_type="app_mention", text=f"<@{BOT_USER_ID}> help")
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_thread_reply("100.1"), client, ctx)
        assert run.await_count == 0
        await handle_message(mention, client, ctx)
        await handle_message(_thread_reply("100.3", text="and Q4?"), client, ctx)
    assert [call.args[0].message_ts for call in run.await_args_list] == ["100.2", "100.3"]
    client.conversations_replies.assert_awaited_once()


@pytest.mark.asyncio
async def test_mention_during_a_thread_lookup_keeps_the_thread_open():
    ctx, client = _thread_ctx(), make_async_client_mock()
    mention = _thread_reply("100.2", event_type="app_mention", text=f"<@{BOT_USER_ID}> help")

    async def replies(**kwargs):
        # Slack answered before the mention was posted
        await handle_message(mention, client, ctx)
        return {"messages": [{"ts": "100.0", "user": "U1", "text": "anyone?"}]}

    client.conversations_replies.side_effect = replies
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_thread_reply("100.1"), client, ctx)
        await handle_message(_thread_reply("100.3", text="and Q4?"), client, ctx)
    assert [call.args[0].message_ts for call in run.await_args_list] == ["100.2", "100.3"]
    client.conversations_replies.assert_awaited_once()


@pytest.mark.asyncio
async def test_stop_during_thread_lookup_prevents_the_followup_run():
    ctx, client = _thread_ctx(), make_async_client_mock()
    body = make_event_body(channel_type="channel", thread_ts="100.0")

    async def replies(**kwargs):
        await handle_session_stopped(make_stop_body(thread_ts="100.0"), client, ctx)
        return {"messages": [{"ts": "100.0", "user": "U1", "text": f"<@{BOT_USER_ID}> help"}]}

    client.conversations_replies.side_effect = replies
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(body, client, ctx)
        await handle_message(body, client, ctx)

    run.assert_not_awaited()
    client.conversations_replies.assert_awaited_once()
    assert ctx.runs.find("C123", "100.0") == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings,bot_user_id,event",
    [
        ({}, BOT_USER_ID, {}),
        ({"reply_to_thread_after_mention": True}, None, {}),
        ({"reply_to_thread_after_mention": True}, BOT_USER_ID, {"thread_ts": None}),
        ({"reply_to_thread_after_mention": True}, BOT_USER_ID, {"ts": "100.0"}),
        ({"reply_to_thread_after_mention": True}, BOT_USER_ID, {"text": f"<@{BOT_USER_ID}> help"}),
        ({"reply_to_thread_after_mention": True}, BOT_USER_ID, {"bot_id": "B_OTHER"}),
        ({"reply_to_thread_after_mention": True}, BOT_USER_ID, {"subtype": "bot_message"}),
        ({"reply_to_thread_after_mention": True}, BOT_USER_ID, {"subtype": "message_changed"}),
    ],
)
async def test_other_channel_messages_skip_thread_lookup(settings, bot_user_id, event):
    ctx = make_ctx(respond_to_other_apps=True, **settings)
    ctx.bot_user_id = bot_user_id
    client = make_async_client_mock()
    body = make_event_body(**{"channel_type": "channel", "thread_ts": "100.0", **event})
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(body, client, ctx)
    run.assert_not_awaited()
    client.conversations_replies.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_message_registers_resolves_and_runs():
    ctx = make_ctx()
    client = make_async_client_mock()
    body = make_event_body(
        text="hi <@U_SELF> &amp; bye", thread_ts="1699999999.000100", event_type="app_mention", channel_type="channel"
    )
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(body, client, ctx)
    event_context, run_client, run_ctx = run_event.call_args.args
    assert (run_client, run_ctx) == (client, ctx)
    assert event_context.text == "hi Test User & bye"
    assert event_context.session_id == "agent-1:C123:1699999999.000100"
    assert event_context.user_id == event_context.owner == "U123"
    assert event_context.channel_name == "general"
    assert event_context.event is body["event"]
    assert ctx.runs.find_run(event_context.run_id) is event_context


@pytest.mark.asyncio
async def test_handle_message_resolves_user_identity_with_cache():
    ctx = make_ctx(resolve_user_identity=True)
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(event_id="Ev1"), client, ctx)
        await handle_message(make_event_body(event_id="Ev2", ts="1700000000.000200"), client, ctx)
    assert run_event.call_args.args[0].user_id == "test@example.com"
    assert run_event.call_args.args[0].display_name == "Test User"
    # The sender is looked up once; the other users.info call names the bot
    assert [call.kwargs["user"] for call in client.users_info.await_args_list] == [BOT_USER_ID, "U123"]


@pytest.mark.asyncio
async def test_handle_message_names_sender_without_changing_user_id():
    ctx = make_ctx()
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(event_id="Ev1"), client, ctx)
        await handle_message(make_event_body(event_id="Ev2", ts="1700000000.000200"), client, ctx)
    event_context = run_event.call_args.args[0]
    assert event_context.display_name == "Test User"
    assert event_context.user_id == event_context.owner == "U123"
    # The sender is looked up once; the other users.info call names the bot
    assert [call.kwargs["user"] for call in client.users_info.await_args_list] == [BOT_USER_ID, "U123"]


@pytest.mark.asyncio
async def test_handle_message_user_token_post_resolves_the_human():
    # A user-token post carries both the human's user id and the app's bot id
    ctx = make_ctx(resolve_user_identity=True, respond_to_other_apps=True)
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(bot_id="B_OTHER"), client, ctx)
    event_context = run_event.call_args.args[0]
    assert (event_context.user_id, event_context.display_name) == ("test@example.com", "Test User")
    assert event_context.owner == "U123"
    client.bots_info.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("code,name,calls", [("missing_scope", None, 1), ("ratelimited", "Test User", 2)])
async def test_handle_message_unknown_sender_name_is_retried_only_after_a_transient_error(code, name, calls):
    ctx = make_ctx()
    client = make_async_client_mock()
    names = client.users_info.return_value
    failures = [slack_error(code)]

    async def users_info(user):
        if user == "U123" and failures:
            raise failures.pop()
        return names

    client.users_info = AsyncMock(side_effect=users_info)
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(event_id="Ev1"), client, ctx)
        await handle_message(make_event_body(event_id="Ev2", ts="1700000000.000200"), client, ctx)
    # A missing scope is kept for the TTL; a rate limit is looked up again on the next message
    assert run_event.call_args.args[0].display_name == name
    assert [call.kwargs["user"] for call in client.users_info.await_args_list].count("U123") == calls


@pytest.mark.asyncio
async def test_handle_message_legacy_session_probe_is_cached():
    agent = make_agent_mock()
    agent.aget_session = AsyncMock(return_value={"session_id": "agent-1:1699999999.000100"})
    ctx = make_ctx(agent=agent)
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        for i, ts in enumerate(["1700000000.000100", "1700000000.000200"]):
            body = make_event_body(event_id=f"Ev{i}", ts=ts, thread_ts="1699999999.000100")
            await handle_message(body, make_async_client_mock(), ctx)
    # Legacy key without channel_id, probed once per thread
    assert run_event.call_args.args[0].session_id == "agent-1:1699999999.000100"
    assert agent.aget_session.await_count == 1


@pytest.mark.asyncio
async def test_handle_message_remote_entity_skips_the_legacy_probe():
    remote = make_agent_mock()
    del remote.aget_session
    ctx = make_ctx(agent=remote)
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(thread_ts="1.0"), make_async_client_mock(), ctx)
    assert run_event.call_args.args[0].session_id == "agent-1:C123:1.0"


@pytest.mark.asyncio
async def test_handle_message_unmapped_user_gets_ephemeral_and_no_run():
    ctx = make_ctx(users={"U_OTHER": "alice"})
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(), client, ctx)
    assert not run_event.called
    assert client.chat_postEphemeral.call_args.kwargs["text"] == _NOT_LINKED_MESSAGE
    run_id = new_event_context(make_event_body(), ctx).run_id
    assert ctx.runs.find_run(run_id) is None


@pytest.mark.asyncio
async def test_handle_message_refusal_shows_under_a_channel_message_and_in_a_thread():
    ctx = make_ctx(users={"U_OTHER": "alice"})
    client = make_async_client_mock()
    channel_message = make_event_body(event_type="app_mention", channel_type="channel", event_id="Ev1")
    thread_reply = make_event_body(
        event_type="app_mention", channel_type="channel", ts="1700000000.000200", thread_ts="1.0", event_id="Ev2"
    )
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
        await handle_message(channel_message, client, ctx)
        await handle_message(thread_reply, client, ctx)
    assert [call.kwargs["thread_ts"] for call in client.chat_postEphemeral.call_args_list] == [None, "1.0"]
    # Each refusal carries a Dismiss button its reader can press to close it
    for call in client.chat_postEphemeral.call_args_list:
        assert call.kwargs["blocks"][-1]["elements"][0]["action_id"] == ACTION_DISMISS


@pytest.mark.asyncio
async def test_handle_message_refusal_of_plain_channel_messages_is_shown_once():
    ctx = make_ctx(users={"U_OTHER": "alice"}, reply_to_mentions_only=False)
    ctx.bot_user_id = BOT_USER_ID
    client = make_async_client_mock()
    plain = [make_event_body(channel_type="channel", ts=f"1700000000.00010{i}", event_id=f"Ev{i}") for i in range(3)]
    mention = make_event_body(
        text=f"<@{BOT_USER_ID}> hello", channel_type="channel", ts="1700000000.000200", event_id="Ev3"
    )
    other_user = make_event_body(user="U456", channel_type="channel", ts="1700000000.000300", event_id="Ev4")
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
        for body in [*plain, mention, other_user]:
            await handle_message(body, client, ctx)
    assert [call.kwargs["user"] for call in client.chat_postEphemeral.call_args_list] == ["U123", "U123", "U456"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message, opener, told",
    [
        ({"channel_type": "channel"}, None, False),
        ({"channel_type": "channel", "text": f"<@{BOT_USER_ID}> lunch at 1?"}, None, True),
        ({"channel_type": "channel", "thread_ts": "1.0"}, "U777", False),
        ({"channel_type": "channel", "thread_ts": "1.0"}, BOT_USER_ID, True),
        # The thread could not be read
        ({"channel_type": "channel", "thread_ts": "1.0"}, None, False),
        ({"channel": "D123"}, None, True),
    ],
)
@pytest.mark.parametrize("settings", [{"users": {"U_OTHER": "alice"}}, {"authorize_senders": True}])
async def test_handle_message_refusal_of_a_channel_message_the_agent_may_skip_is_not_shown(
    message, opener, told, settings
):
    from agno.agent import Agent

    from .test_slack_executor import FakeModel

    agent = Agent(id="assistant", model=FakeModel())
    ctx = make_ctx(agent=agent, reply_to_mentions_only=False, reply_to_relevant_only=True, **settings)
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    client = make_async_client_mock()
    client.conversations_replies = AsyncMock(
        return_value={"messages": [{"ts": "1.0", "user": opener, "text": "Shall I start?"}]},
        side_effect=None if opener else RuntimeError("Slack unavailable"),
    )
    # Under authorize_senders, a member Slack cannot name is refused
    client.users_info = AsyncMock(side_effect=RuntimeError("Slack unavailable"))
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(**{"text": "lunch at 1?", **message}), client, ctx)
        assert client.chat_postEphemeral.called == told
        # No window was started, so the same sender's mention is told
        mention = make_event_body(channel_type="channel", ts="1700000000.000200", text=f"<@{BOT_USER_ID}> hello")
        await handle_message(mention, client, ctx)
    assert not run_event.called
    assert client.chat_postEphemeral.call_args.kwargs["text"] == (
        _NOT_LINKED_MESSAGE if "users" in settings else _SLACK_UNAVAILABLE_MESSAGE
    )


@pytest.mark.asyncio
async def test_handle_message_refusal_in_a_dm_is_shown_every_time():
    ctx = make_ctx(users={"U_OTHER": "alice"})
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
        for i in range(2):
            await handle_message(make_event_body(channel="D123", ts=f"1.{i}", event_id=f"Ev{i}"), client, ctx)
    assert client.chat_postEphemeral.await_count == 2


@pytest.mark.asyncio
async def test_refusal_note_waits_before_it_posts(monkeypatch):
    monkeypatch.setattr("agno.os.interfaces.slack.security._REFUSAL_NOTE_SECONDS", 1.0)
    ctx = make_ctx(users={"U_OTHER": "alice"})
    client = make_async_client_mock()
    sleep = AsyncMock()
    with (
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock),
        patch("agno.os.interfaces.slack.security.asyncio", SimpleNamespace(sleep=sleep)),
    ):
        await handle_message(make_event_body(), client, ctx)
        sleep.assert_awaited_once_with(1.0)
        # A view's choice is a click: its refusal is posted at once
        await handle_message(make_event_body(ts="2.0", thread_ts="1.0", event_id="Ev2"), client, ctx, choice=0)
    assert sleep.await_count == 1
    assert client.chat_postEphemeral.await_count == 2


@pytest.mark.asyncio
async def test_handle_message_refusal_of_plain_messages_is_shown_once_per_conversation():
    ctx = make_ctx(users={"U_OTHER": "alice"}, reply_to_mentions_only=False)
    client = make_async_client_mock()
    bodies = [
        make_event_body(channel_type="channel", ts="1.1", event_id="Ev1"),
        make_event_body(channel_type="channel", channel="C999", ts="1.2", event_id="Ev2"),
        # A thread is its own conversation, apart from the channel's top level and other threads
        make_event_body(channel_type="channel", ts="1.3", thread_ts="1.0", event_id="Ev3"),
        make_event_body(channel_type="channel", ts="1.4", thread_ts="1.0", event_id="Ev4"),
        make_event_body(channel_type="channel", ts="1.5", thread_ts="2.0", event_id="Ev5"),
        make_event_body(channel_type="mpim", channel="G123", ts="1.6", event_id="Ev6"),
        make_event_body(channel_type="mpim", channel="G123", ts="1.7", event_id="Ev7"),
    ]
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
        for body in bodies:
            await handle_message(body, client, ctx)
    posted = [(call.kwargs["channel"], call.kwargs["thread_ts"]) for call in client.chat_postEphemeral.call_args_list]
    assert posted == [("C123", None), ("C999", None), ("C123", "1.0"), ("C123", "2.0"), ("G123", None)]


@pytest.mark.asyncio
async def test_handle_message_refusal_of_plain_messages_is_shown_again_after_the_window():
    ctx = make_ctx(users={"U_OTHER": "alice"}, reply_to_mentions_only=False)
    client = make_async_client_mock()
    fake_time = Mock()
    times = [1000.0, 1000.0 + LookupCache.LOOKUP_TTL_SECONDS - 1, 1000.0 + LookupCache.LOOKUP_TTL_SECONDS + 1]
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock), patch.object(helpers, "time", fake_time):
        for i, now in enumerate(times):
            fake_time.monotonic.return_value = now
            await handle_message(make_event_body(channel_type="channel", ts=f"1.{i}", event_id=f"Ev{i}"), client, ctx)
    assert client.chat_postEphemeral.await_count == 2


@pytest.mark.asyncio
async def test_handle_message_refusal_of_a_mention_is_shown_while_the_bot_id_is_unknown():
    # auth.test failed; the event's authorizations still name the bot
    ctx = make_ctx(users={"U_OTHER": "alice"}, reply_to_mentions_only=False)
    assert ctx.bot_user_id is None
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
        for i in range(2):
            body = make_event_body(
                text=f"<@{BOT_USER_ID}> hello", channel_type="channel", ts=f"1.{i}", event_id=f"Ev{i}"
            )
            await handle_message(body, client, ctx)
    assert client.chat_postEphemeral.await_count == 2


@pytest.mark.asyncio
async def test_handle_message_refusal_to_try_again_is_shown_once_and_does_not_hide_the_refusal():
    ctx = make_ctx(users={"U123": "alice"}, reply_to_mentions_only=False)
    client = make_async_client_mock()
    # The role store is unreachable twice, then refuses
    checks = AsyncMock(
        side_effect=[RuntimeError("down"), RuntimeError("down"), PermissionError("no access"), PermissionError("no")]
    )
    with (
        patch("agno.os.interfaces.slack.security.resolve_principal_authorization", checks),
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock),
    ):
        for i in range(4):
            await handle_message(make_event_body(channel_type="channel", ts=f"1.{i}", event_id=f"Ev{i}"), client, ctx)
    texts = [call.kwargs["text"] for call in client.chat_postEphemeral.call_args_list]
    assert texts == [_PERMISSIONS_UNAVAILABLE_MESSAGE, "Not run: no access"]


@pytest.mark.asyncio
async def test_handle_message_refusal_that_was_not_posted_does_not_start_the_window():
    ctx = make_ctx(users={"U_OTHER": "alice"}, reply_to_mentions_only=False)
    client = make_async_client_mock()
    client.chat_postEphemeral.side_effect = [slack_error("ratelimited"), None, None]
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
        for i in range(3):
            await handle_message(make_event_body(channel_type="channel", ts=f"1.{i}", event_id=f"Ev{i}"), client, ctx)
    assert client.chat_postEphemeral.await_count == 2


@pytest.mark.asyncio
async def test_dismiss_deletes_the_ephemeral_through_its_response_url():
    ephemeral = {**make_action_body(ACTION_DISMISS), "container": {"type": "message", "is_ephemeral": True}}
    response_url = "https://hooks.slack.com/actions/T1/1/abc"
    sent = AsyncMock(return_value=SimpleNamespace(status_code=200, body="ok"))
    with patch("slack_sdk.webhook.async_client.AsyncWebhookClient.send_dict", sent):
        await handle_dismiss({**ephemeral, "response_url": response_url}, None, make_ctx())
        await handle_dismiss(ephemeral, None, make_ctx())
    sent.assert_awaited_once_with({"delete_original": True})


@pytest.mark.asyncio
async def test_dismiss_on_a_channel_message_deletes_nothing():
    body = {
        **make_action_body(ACTION_DISMISS),
        "container": {"type": "message", "is_ephemeral": False},
        "response_url": "https://hooks.slack.com/actions/T1/1/abc",
    }
    sent = AsyncMock(return_value=SimpleNamespace(status_code=200, body="ok"))
    with patch("slack_sdk.webhook.async_client.AsyncWebhookClient.send_dict", sent):
        await handle_dismiss(body, None, make_ctx())
    sent.assert_not_awaited()


@pytest.mark.asyncio
async def test_dismiss_that_slack_refuses_is_logged():
    body = {
        **make_action_body(ACTION_DISMISS),
        "container": {"type": "message", "is_ephemeral": True},
        "response_url": "https://hooks.slack.com/actions/T1/1/abc",
    }
    sent = AsyncMock(return_value=SimpleNamespace(status_code=404, body="expired_url"))
    with (
        patch("slack_sdk.webhook.async_client.AsyncWebhookClient.send_dict", sent),
        patch("agno.os.interfaces.slack.handlers.log_warning") as warning,
    ):
        await handle_dismiss(body, None, make_ctx())
    warning.assert_called_once_with("Slack dismiss failed: 404 expired_url")


@pytest.mark.asyncio
async def test_handle_message_unmapped_user_gets_one_ephemeral_for_the_mention_and_message_pair():
    ctx = make_ctx(users={"U_OTHER": "alice"})
    client = make_async_client_mock()

    async def slow_ephemeral(**kwargs):
        await asyncio.sleep(0.01)

    client.chat_postEphemeral = AsyncMock(side_effect=slow_ephemeral)
    mention = make_event_body(event_type="app_mention", event_id="Ev1")
    message = make_event_body(event_type="message", event_id="Ev2")
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await asyncio.gather(handle_message(mention, client, ctx), handle_message(message, client, ctx))
    assert not run_event.called
    assert client.chat_postEphemeral.await_count == 1


@pytest.mark.asyncio
async def test_handle_message_stopped_before_the_other_delivery_does_not_run():
    ctx = make_ctx()
    ctx.runs.record_stop(new_event_context(make_event_body(event_type="app_mention", event_id="Ev1"), ctx).run_id)
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(event_type="message", event_id="Ev2"), make_async_client_mock(), ctx)
    assert not run_event.called


@pytest.mark.asyncio
async def test_handle_message_mapped_user_runs_as_principal():
    ctx = make_ctx(users={"U123": "alice"})
    authority = object()
    with (
        patch("agno.os.interfaces.slack.security.resolve_principal_authorization", AsyncMock(return_value=authority)),
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event,
    ):
        await handle_message(make_event_body(), make_async_client_mock(), ctx)
    event_context = run_event.call_args.args[0]
    assert (event_context.user_id, event_context.owner, event_context.authority) == ("alice", "U123", authority)


@pytest.mark.asyncio
async def test_handle_message_refused_principal_gets_ephemeral():
    ctx = make_ctx(users={"U123": "alice"})
    client = make_async_client_mock()
    refused = AsyncMock(side_effect=PermissionError("User is disabled"))
    with (
        patch("agno.os.interfaces.slack.security.resolve_principal_authorization", refused),
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event,
    ):
        await handle_message(make_event_body(), client, ctx)
    assert not run_event.called
    assert client.chat_postEphemeral.call_args.kwargs["text"] == "Not run: User is disabled"


# -- a reply under a proactive post --

POST_TS = "1796492745.000100"
PROACTIVE_THREAD = {
    "original post": "Upgrade to Agno 3.3.2 is proposed.",
    "item": 'Task "Upgrade to Agno 3.3.2" (ID task-1) under Goal "AgentOS maintenance"',
    "state now": "still waiting, as in the original post",
}


def _proactive_ctx(thread):
    ctx = make_ctx()
    ctx.bot_id, ctx.bot_user_id = BOT_ID, BOT_USER_ID
    ctx.company = SimpleNamespace(
        proactive_thread=AsyncMock(return_value=thread), authorize=AsyncMock(return_value=None)
    )
    return ctx


async def _reply(ctx, **event):
    body = make_event_body(
        text="<@U_SELF> start it", thread_ts=POST_TS, event_type="app_mention", channel_type="channel", **event
    )
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(body, client, ctx)
    return run_event.call_args.args[0], client


@pytest.mark.asyncio
async def test_a_reply_under_a_proactive_post_is_given_its_proactive_thread_from_the_receipt():
    from agno.os.interfaces.slack.executor import PROACTIVE_THREAD_DEPENDENCY, _slack_dependencies

    ctx = _proactive_ctx(PROACTIVE_THREAD)
    event_context, client = await _reply(ctx)
    ctx.company.proactive_thread.assert_awaited_once_with("C123", POST_TS, event_context.message_ts)
    assert _slack_dependencies(event_context, ctx)[PROACTIVE_THREAD_DEPENDENCY] == PROACTIVE_THREAD
    # The thread keeps Slack's own conversation, and Slack's history is not read for it.
    assert event_context.session_id == f"agent-1:C123:{POST_TS}"
    assert not client.conversations_replies.called and not client.conversations_history.called
    # Every reply is given the item as it is now, so the receipt is read each time.
    await _reply(ctx, ts="1796492900.000200", event_id="Ev2")
    assert ctx.company.proactive_thread.await_count == 2


@pytest.mark.asyncio
async def test_a_thread_with_no_proactive_post_yet_is_looked_up_again_at_the_next_reply():
    from agno.os.interfaces.slack.executor import PROACTIVE_THREAD_DEPENDENCY, _slack_dependencies

    ctx = _proactive_ctx(None)
    # The post is in Slack, and its receipt does not say so yet. A check confirms it between the two replies.
    ctx.company.proactive_thread = AsyncMock(side_effect=[None, PROACTIVE_THREAD])
    first, _ = await _reply(ctx)
    second, _ = await _reply(ctx, ts="1796492900.000200", event_id="Ev2")
    assert first.proactive_thread is None and PROACTIVE_THREAD_DEPENDENCY not in _slack_dependencies(first, ctx)
    # No answer of "none" is kept: the second reply is given the post without waiting for anything to expire.
    assert _slack_dependencies(second, ctx)[PROACTIVE_THREAD_DEPENDENCY] == PROACTIVE_THREAD
    assert ctx.company.proactive_thread.await_count == 2


@pytest.mark.asyncio
async def test_a_top_level_message_an_interface_without_company_and_a_failed_read_get_no_proactive_thread():
    ctx = _proactive_ctx(PROACTIVE_THREAD)
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(text="hello"), make_async_client_mock(), ctx)
    assert run_event.call_args.args[0].proactive_thread is None
    ctx.company.proactive_thread.assert_not_awaited()
    # An interface that serves another agent has no Company to ask.
    plain = make_ctx()
    assert (await _reply(plain))[0].proactive_thread is None
    # The receipt cannot be read: the reply still runs.
    broken = _proactive_ctx(PROACTIVE_THREAD)
    broken.company.proactive_thread = AsyncMock(side_effect=RuntimeError("database is down"))
    assert (await _reply(broken))[0].proactive_thread is None


@pytest.mark.asyncio
async def test_handle_message_super_agent_authorizes_through_company():
    company = AsyncMock()
    company.authorize = AsyncMock(return_value=None)
    ctx = make_ctx(users={"U123": "alice"})
    ctx.company = company
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(), make_async_client_mock(), ctx)
    # A mapped user runs as their own principal, with its own roles
    company.authorize.assert_awaited_once_with(None, "alice", "agent-1", None)
    # With AgentOS authorization off there is no authority, and the message still runs as the principal
    assert run_event.call_args.args[0].user_id == "alice"


@pytest.mark.asyncio
async def test_handle_message_super_agent_without_users_runs_under_a_jwt_middleware():
    from agno.agent import Agent
    from agno.os import AgentOS
    from agno.os.middleware.jwt import JWTMiddleware

    app = AgentOS(id="slack-handlers", agents=[Agent(id="agent-1")], telemetry=False).get_app()
    # The documented pattern adds the middleware after get_app(), so the app flag is unset
    app.add_middleware(JWTMiddleware, verification_keys=[JWT_KEY], algorithm="HS256", authorization=True)
    ctx = make_ctx().bind(app)
    ctx.company = AsyncMock()
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(), client, ctx)
    assert not client.chat_postEphemeral.called
    # Permission checks see a caller with no roles, not authorization turned off
    authority = run_event.call_args.args[0].authority
    assert authority is not None and authority.context.principal_id == "slack:U123"


@pytest.mark.asyncio
async def test_handle_message_agent_without_users_runs_unchecked_under_a_jwt_middleware():
    from agno.agent import Agent
    from agno.os import AgentOS
    from agno.os.middleware.jwt import JWTMiddleware

    app = AgentOS(id="slack-handlers", agents=[Agent(id="agent-1")], telemetry=False).get_app()
    app.add_middleware(JWTMiddleware, verification_keys=[JWT_KEY], algorithm="HS256", authorization=True)
    ctx = make_ctx().bind(app)
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(), client, ctx)
    assert not client.chat_postEphemeral.called
    # An agent other than Super Agent runs unchecked without users=
    assert run_event.call_args.args[0].authority is None


@pytest.mark.parametrize("super_agent", [True, False], ids=["super-agent", "agent"])
@pytest.mark.asyncio
async def test_handle_message_without_users_runs_as_the_slack_user_with_the_default_roles_access(super_agent):
    ctx = make_ctx(default_role="slack-bot")
    authority = object()
    authorize = AsyncMock(return_value=authority)
    if super_agent:
        ctx.company = AsyncMock()
        ctx.company.authorize = authorize
    with (
        patch("agno.os.interfaces.slack.security.resolve_principal_authorization", authorize),
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event,
    ):
        await handle_message(make_event_body(), make_async_client_mock(), ctx)
    # The member acts as themselves; the default role only supplies the permissions
    if super_agent:
        authorize.assert_awaited_once_with(ctx.app, "U123", "agent-1", ["slack-bot"])
    else:
        authorize.assert_awaited_once_with(ctx.app, "U123", "agents", "agent-1", ["slack-bot"])
    event_context = run_event.call_args.args[0]
    assert (event_context.user_id, event_context.authority) == ("U123", authority)


@pytest.mark.parametrize(
    "super_agent, authorization",
    [(True, True), (True, False), (False, True), (False, False)],
    ids=[
        "super-agent-authorization-on",
        "super-agent-authorization-off",
        "agent-authorization-on",
        "agent-authorization-off",
    ],
)
@pytest.mark.asyncio
async def test_handle_message_member_not_in_users_runs_with_the_default_roles_access(super_agent, authorization):
    from agno.agent import Agent
    from agno.os import AgentOS
    from agno.os.middleware.jwt import JWTMiddleware

    app = AgentOS(id="slack-handlers", agents=[Agent(id="agent-1")], telemetry=False).get_app()
    if authorization:
        app.add_middleware(JWTMiddleware, verification_keys=[JWT_KEY], algorithm="HS256", authorization=True)
    ctx = make_ctx(users={"U999": "alice"}, default_role="slack-bot").bind(app)
    authority = object()
    authorize = AsyncMock(return_value=authority)
    if super_agent:
        ctx.company = AsyncMock()
        ctx.company.authorize = authorize
    client = make_async_client_mock()
    with (
        patch("agno.os.interfaces.slack.security.resolve_principal_authorization", authorize),
        patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event,
    ):
        await handle_message(make_event_body(), client, ctx)
    if authorization:
        authorize.assert_awaited_once()
        event_context = run_event.call_args.args[0]
        assert (event_context.user_id, event_context.authority) == ("U123", authority)
    else:
        # Without authorization the default role grants nothing, so users= still refuses the member
        assert not run_event.called
        assert client.chat_postEphemeral.call_args.kwargs["text"] == _NOT_LINKED_MESSAGE


@pytest.mark.asyncio
async def test_handle_message_skips_channel_message_when_mentions_only():
    ctx = make_ctx()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run_event:
        await handle_message(make_event_body(channel_type="channel"), make_async_client_mock(), ctx)
    assert not run_event.called


# -- Prompts and title --


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
async def test_app_home_opened_messages_tab_sets_prompts_without_thread_ts(streaming):
    ctx = make_ctx(streaming=streaming)
    client = make_async_client_mock()
    await handle_app_home_opened(
        {"event": {"type": "app_home_opened", "tab": "messages", "channel": "D1", "user": "U1"}}, client, ctx
    )
    client.assistant_threads_setSuggestedPrompts.assert_awaited_once_with(
        channel_id="D1", prompts=DEFAULT_SUGGESTED_PROMPTS
    )
    assert "Search the web" not in str(DEFAULT_SUGGESTED_PROMPTS)


@pytest.mark.asyncio
async def test_app_home_opened_refused_prompts_warn_once_not_per_open():
    from slack_sdk.errors import SlackApiError

    ctx = make_ctx()
    client = make_async_client_mock()
    client.assistant_threads_setSuggestedPrompts = AsyncMock(
        side_effect=SlackApiError("not_agent_app", {"ok": False, "error": "not_agent_app"})
    )
    opened = {"event": {"type": "app_home_opened", "tab": "messages", "channel": "D1", "user": "U1"}}
    with (
        patch("agno.os.interfaces.slack.handlers.log_warning") as warning,
        patch("agno.os.interfaces.slack.helpers.log_error") as error,
    ):
        # Each request gets its own bound copy of the context, as the listener builds it
        for _ in range(3):
            await handle_app_home_opened(opened, client, ctx.bind(None))
    assert warning.call_count == 1
    assert not error.called


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event",
    [
        {"type": "app_home_opened", "tab": "home", "channel": "D1"},
        {"type": "app_home_opened", "tab": "messages", "channel": "D1", "thread_ts": "1.0"},
    ],
)
async def test_app_home_opened_other_tabs_and_threads_set_no_prompts(event):
    client = make_async_client_mock()
    await handle_app_home_opened({"event": event}, client, make_ctx())
    assert not client.assistant_threads_setSuggestedPrompts.called


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
async def test_assistant_thread_started_sets_custom_prompts(streaming):
    prompts = [{"title": "Plan", "message": "Plan my week"}]
    ctx = make_ctx(streaming=streaming, suggested_prompts=prompts)
    client = make_async_client_mock()
    await handle_assistant_thread_started(
        {"event": {"assistant_thread": {"channel_id": "D1", "thread_ts": "1.0"}}}, client, ctx
    )
    client.assistant_threads_setSuggestedPrompts.assert_awaited_once_with(
        channel_id="D1", prompts=prompts, thread_ts="1.0"
    )


@pytest.mark.asyncio
async def test_assistant_thread_started_marks_the_thread_for_its_title():
    ctx = make_ctx()
    await handle_assistant_thread_started(
        {"event": {"assistant_thread": {"channel_id": "C123", "thread_ts": "5.0"}}}, make_async_client_mock(), ctx
    )
    # The first message takes the mark, so a later one keeps the title the user may have changed
    assert ctx.runs.take_thread_started("C123", "5.0") is True
    assert ctx.runs.take_thread_started("C123", "5.0") is False


@pytest.mark.asyncio
async def test_assistant_thread_started_without_channel_returns_early():
    client = make_async_client_mock()
    await handle_assistant_thread_started({"event": {"assistant_thread": {"thread_ts": "1.0"}}}, client, make_ctx())
    assert not client.assistant_threads_setSuggestedPrompts.called


# -- Stop --


@pytest.mark.asyncio
async def test_session_stopped_hands_the_stop_to_the_executor():
    ctx = make_ctx()
    client = make_async_client_mock()
    with patch(f"{_EXECUTOR}.stop_runs", new_callable=AsyncMock) as stop_runs:
        await handle_session_stopped(make_stop_body(streaming_message_ts=["1.5"]), client, ctx)
        await handle_session_stopped(make_stop_body(), client, ctx)
    assert stop_runs.call_args_list[0].args == (ctx, client, "U123", "C123", "1700000000.000100", ["1.5"])
    assert stop_runs.call_args_list[1].args[5] == []


# -- event_context_from_run --


def _run(user_id: str, session_id: str = "agent-1:C9:3.0"):
    return SimpleNamespace(run_id="run-1", session_id=session_id, user_id=user_id)


@pytest.mark.asyncio
async def test_event_context_from_run_owner_from_the_card_first():
    ctx = make_ctx(users={"U_MAPPED": "alice"})
    event_context = await event_context_from_run(ctx, _run("alice"), owner="U_CARD")
    assert (event_context.owner, event_context.channel, event_context.thread_ts, event_context.user_id) == (
        "U_CARD",
        "C9",
        "3.0",
        "alice",
    )


@pytest.mark.asyncio
async def test_event_context_from_run_owner_from_mapped_users():
    event_context = await event_context_from_run(make_ctx(users={"U_MAPPED": "alice"}), _run("alice"))
    assert event_context.owner == "U_MAPPED"


@pytest.mark.asyncio
async def test_event_context_from_run_owner_by_email():
    client = make_async_client_mock()
    client.users_lookupByEmail = AsyncMock(return_value={"user": {"id": "U_EMAIL"}})
    event_context = await event_context_from_run(
        make_ctx(resolve_user_identity=True), _run("test@example.com"), client=client
    )
    assert event_context.owner == "U_EMAIL"


@pytest.mark.asyncio
async def test_event_context_from_run_plain_slack_id_and_legacy_session():
    event_context = await event_context_from_run(make_ctx(), _run("U123", session_id="agent-1:3.0"), channel="C1")
    assert (event_context.owner, event_context.channel, event_context.thread_ts) == ("U123", "C1", "3.0")
