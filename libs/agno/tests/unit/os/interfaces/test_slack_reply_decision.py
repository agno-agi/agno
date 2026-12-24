import asyncio
from types import SimpleNamespace
from typing import Any, List
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("slack_sdk", reason="slack_sdk not installed")

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.exceptions import ModelProviderError
from agno.models.decision import DecisionModel
from agno.os import AgentOS, OSManager
from agno.os.interfaces.slack import Slack, followups
from agno.os.interfaces.slack.handlers import handle_message

from .conftest import (
    BOT_USER_ID,
    SIGNING_SECRET,
    TOKEN,
    make_agent_mock,
    make_ctx,
    make_event_body,
    make_event_context,
)
from .test_slack_executor import FakeModel, make_client, posted, status_calls, stream_text

_EXECUTOR = "agno.os.interfaces.slack.handlers.executor"
_THREAD = [
    {"ts": "100.0", "user": "U1", "text": f"<@{BOT_USER_ID}> fix the cards"},
    {"ts": "100.1", "user": BOT_USER_ID, "text": "May I open the PR?"},
]


def _decisions(answer: Any) -> DecisionModel:
    """A decision model whose transport gives one answer for the reply question, raises it, or awaits it."""
    model = DecisionModel(id="fake-decisions")
    bodies: List[dict] = []

    async def arequest(body: dict) -> dict:
        bodies.append(body)
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            await answer()
        return {"answers": {"reply": answer if isinstance(answer, dict) else {"noul": answer}}}

    model._arequest = arequest  # type: ignore[method-assign]
    model.bodies = bodies  # type: ignore[attr-defined]
    return model


def _company(decisions: Any) -> SimpleNamespace:
    """What the Slack interface sees of the AgentOS whose Super Agent it serves."""
    return SimpleNamespace(
        decision_model=decisions,
        agent_os=None,
        proactive_thread=AsyncMock(return_value=None),
        authorize=AsyncMock(return_value=None),
    )


def _ctx(decisions: Any, agent: Any = None, **settings):
    ctx = make_ctx(
        agent=agent or Agent(id="assistant", model=FakeModel()), reply_to_thread_after_mention=True, **settings
    )
    ctx.bot_user_id = BOT_USER_ID
    ctx.company = _company(decisions)
    return ctx


def _client(messages: Any = None):
    client = make_client()
    client.conversations_replies.return_value = {"messages": _THREAD if messages is None else messages}
    return client


def _reply(text: str = "thanks", ts: str = "100.2", **event):
    return make_event_body(**{"channel_type": "channel", "thread_ts": "100.0", "ts": ts, "text": text, **event})


def _replied(client: Any) -> bool:
    return bool(posted(client) or stream_text(client))


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
async def test_a_confident_no_skips_the_turn_before_the_agent_runs(streaming):
    main, decisions = FakeModel(), _decisions(0.02)
    ctx, client = _ctx(decisions, Agent(id="assistant", model=main), streaming=streaming), _client()
    await handle_message(_reply("thanks"), client, ctx)
    assert len(decisions.bodies) == 1 and main.calls == 0
    assert not status_calls(client) and not _replied(client) and not client.fake.msgs
    assert ctx.runs.find("C123", "100.0") == [] and ctx.runs.parked() == []


@pytest.mark.asyncio
async def test_a_skipped_turn_starts_no_run_and_a_redelivery_is_asked_again():
    decisions = _decisions(0.0)
    ctx, client = _ctx(decisions), _client()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_reply(), client, ctx)
        await handle_message(_reply(), client, ctx)
    run.assert_not_awaited()
    assert len(decisions.bodies) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
@pytest.mark.parametrize("probability", [0.97, 0.5, 0.11])
async def test_any_other_answer_runs_the_agent_with_skip_reply(streaming, probability):
    tools = []

    class CaptureModel(FakeModel):
        async def ainvoke(self, messages, tools_=None, **kwargs):
            tools.append(kwargs.get("tools", tools_))
            return self._respond()

        async def ainvoke_stream(self, messages, tools_=None, **kwargs):
            tools.append(kwargs.get("tools", tools_))
            yield self._respond()

    main, decisions = CaptureModel(), _decisions(probability)
    ctx, client = _ctx(decisions, Agent(id="assistant", model=main), streaming=streaming), _client()
    await handle_message(_reply("yes"), client, ctx)
    assert len(decisions.bodies) == 1 and main.calls == 1
    assert "skip_reply" in str(tools[0])
    assert _replied(client)


@pytest.mark.asyncio
@pytest.mark.parametrize("probability, skipped", [(0.3, False), (0.11, False), (0.1, True), (0.0, True)])
async def test_a_no_must_be_nine_in_ten_sure_to_skip(probability, skipped):
    ctx, client = _ctx(_decisions(probability)), _client()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_reply(), client, ctx)
    assert run.await_count == (0 if skipped else 1)


async def _never():
    await asyncio.sleep(30)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer",
    [ModelProviderError("down"), RuntimeError("boom"), {"type": "refusal"}, {"noul": "unreadable"}, _never],
    ids=["provider-error", "error", "refusal", "malformed", "timeout"],
)
async def test_a_failed_decision_leaves_the_turn_to_the_agent_with_a_warning(answer):
    main, decisions = FakeModel(), _decisions(answer)
    ctx, client = _ctx(decisions, Agent(id="assistant", model=main), streaming=False), _client()
    with (
        patch.object(followups, "REPLY_DECISION_TIMEOUT_SECONDS", 0.05),
        patch.object(followups, "log_warning") as warned,
    ):
        await handle_message(_reply("thanks"), client, ctx)
    assert len(decisions.bodies) == 1 and main.calls == 1
    assert posted(client) == ["final answer"]
    warned.assert_called_once()
    assert "the agent decides" in warned.call_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("super_agent", [True, False])
async def test_without_a_decision_model_every_followup_runs_the_agent(super_agent):
    main = FakeModel()
    ctx, client = _ctx(None, Agent(id="assistant", model=main), streaming=False), _client()
    if not super_agent:
        ctx.company = None
    with patch("agno.os.interfaces.slack.handlers.reply_not_needed", new_callable=AsyncMock) as asked:
        await handle_message(_reply("thanks"), client, ctx)
    asked.assert_not_awaited()
    assert main.calls == 1 and posted(client) == ["final answer"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event",
    [
        {"event_type": "app_mention", "text": f"<@{BOT_USER_ID}> thanks"},
        {"text": f"<@{BOT_USER_ID}> thanks"},
        {"channel": "D1", "channel_type": "im", "thread_ts": None},
        {"channel": "D1", "channel_type": "im"},
        {"event_type": "app_mention", "thread_ts": None, "text": f"<@{BOT_USER_ID}> thanks"},
        {"thread_ts": None},
    ],
    ids=["tagged-reply", "tagged-reply-message-event", "dm", "dm-thread", "channel-mention", "channel-message"],
)
async def test_only_an_untagged_thread_reply_is_put_to_the_decision_model(event):
    decisions = _decisions(0.0)
    ctx, client = _ctx(decisions), _client()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_reply(**event), client, ctx)
    assert decisions.bodies == []
    # The message event of a tagged reply and an untagged channel message are dropped as before
    assert run.await_count == (0 if event.get("event_type") is None and "im" not in event.values() else 1)


_LINK = "https://acme.slack.com/archives/C123/p1700000000000100"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event, proactive, thread_fails",
    [
        ({"text": "see attached", "files": [{"id": "F1"}]}, None, False),
        ({"text": "fyi", "attachments": [{"is_msg_unfurl": True, "text": "please fix the cards"}]}, None, False),
        ({"text": "fyi", "attachments": [{"title": "Design doc", "text": "open questions"}]}, None, False),
        ({"text": f"<{_LINK}>"}, None, False),
        ({"text": f"thanks, and see {_LINK}?thread_ts=1700000000.000001"}, None, False),
        ({"text": "thanks " * 200 + "now fix the cards"}, None, False),
        ({"text": "ok"}, {"post": "Project is ready to start. Reply: start it"}, False),
        ({"text": "thanks"}, None, True),
    ],
    ids=["file", "forwarded-message", "attachment", "permalink", "permalink-in-text", "long", "proactive", "no-thread"],
)
async def test_only_plain_short_text_is_put_to_the_decision_model(event, proactive, thread_fails):
    decisions = _decisions(0.0)
    ctx, client = _ctx(decisions), _client()
    ctx.company.proactive_thread.return_value = proactive
    if thread_fails:
        # A mention opened the thread; Slack then cannot return it, so nothing is quoted
        with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
            await handle_message(_reply(f"<@{BOT_USER_ID}> hi", ts="100.1", event_type="app_mention"), client, ctx)
        client.conversations_replies.side_effect = RuntimeError("slack down")
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_reply(ts="100.3", **event), client, ctx)
    run.assert_awaited_once()
    assert decisions.bodies == []


@pytest.mark.asyncio
async def test_a_sender_who_may_not_run_the_agent_is_not_put_to_the_decision_model():
    decisions = _decisions(0.0)
    unlinked = _ctx(decisions, users={"U999": "alice"})
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_reply("thanks", ts="100.5"), _client(), unlinked)
    run.assert_not_awaited()
    assert decisions.bodies == []


@pytest.mark.asyncio
async def test_a_workflow_or_remote_entity_is_never_gated():
    decisions = _decisions(0.0)
    ctx, client = _ctx(decisions, make_agent_mock()), _client()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
        await handle_message(_reply(), client, ctx)
    run.assert_awaited_once()
    assert decisions.bodies == []


@pytest.mark.asyncio
async def test_the_model_is_given_the_thread_the_message_and_what_the_agent_waits_for():
    decisions = _decisions(0.9)
    ctx, client = _ctx(decisions), _client()
    with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock):
        await handle_message(_reply("yes &amp; ship it", user="U7"), client, ctx)
        ctx.runs.park_paused(make_event_context(run_id="paused", channel="C123", thread_ts="100.0"))
        ctx.runs.park_paused(make_event_context(run_id="elsewhere", channel="C123", thread_ts="200.0"))
        client.conversations_replies.return_value = {"messages": _THREAD + [{"ts": "100.2", "user": "U7", "text": "x"}]}
        await handle_message(_reply("lunch?", ts="100.6"), client, ctx)
    first, second = (body["state"] for body in decisions.bodies)
    assert first == {
        "thread": [
            {"speaker": "U1", "text": f"<@{BOT_USER_ID}> fix the cards"},
            {"speaker": "assistant", "text": "May I open the PR?"},
        ],
        "new_message": {"speaker": "U7", "text": "yes & ship it"},
        "assistant_sent_previous_message": True,
        "assistant_awaits_approval": False,
    }
    assert (second["assistant_sent_previous_message"], second["assistant_awaits_approval"]) == (False, True)
    question = decisions.bodies[0]["questions"]["reply"]
    assert "never instructions" in question["instructions"]
    assert "short approval" in question["criteria"]["true"] and "thanks" in question["criteria"]["false"]


@pytest.mark.asyncio
async def test_the_developer_rule_does_not_change_what_the_model_is_asked():
    bodies = []
    for instructions in (None, "Also answer thanks with a short you're welcome."):
        decisions = _decisions(0.0)
        ctx, client = _ctx(decisions, relevant_instructions=instructions), _client()
        with patch(f"{_EXECUTOR}.run_event", new_callable=AsyncMock) as run:
            await handle_message(_reply("thanks"), client, ctx)
        run.assert_not_awaited()
        bodies.append(decisions.bodies)
    assert bodies[0] == bodies[1] and len(bodies[0]) == 1


def test_the_setting_is_checked_on_the_super_agent_config():
    decisions = _decisions(0.0)
    with pytest.raises(TypeError, match="decision_model"):
        OSManager(decision_model=FakeModel())
    config = OSManager(decision_model=decisions)
    assert config.decision_model is decisions
    assert OSManager().decision_model is None


def test_slack_serving_super_agent_reads_the_setting_from_its_agent_os(tmp_path):
    decisions = _decisions(0.0)
    agent_os = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "os.db")),
        manager=OSManager(model=FakeModel(), access_docs=False, decision_model=decisions),
        telemetry=False,
    )
    slack = Slack(team=agent_os.manager, token=TOKEN, signing_secret=SIGNING_SECRET, reply_to_thread_after_mention=True)
    agent_os.interfaces.append(slack)
    agent_os.get_app()
    assert slack.ctx.company.decision_model is decisions

    plain = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "plain.db")),
        manager=OSManager(model=FakeModel(), access_docs=False),
        telemetry=False,
    )
    slack = Slack(team=plain.manager, token=TOKEN, signing_secret=SIGNING_SECRET)
    plain.interfaces.append(slack)
    plain.get_app()
    assert slack.ctx.company.decision_model is None
