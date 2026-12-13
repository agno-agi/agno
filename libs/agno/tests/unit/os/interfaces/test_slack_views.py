import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from agno.os.interfaces.slack import SlackChart, SlackView, executor, handlers
from agno.os.interfaces.slack.durable import reply_mark
from agno.os.interfaces.slack.views import parse_view

from .conftest import make_client, make_ctx, make_message_event_context, slack_error
from .test_slack_executor import content, make_streaming_entity, posted, stream_text


def dashboard():
    return SlackView(
        title="Delivery",
        summary="Three projects in review.",
        metrics={"Ready": "2", "Blocked": "1"},
        charts=[SlackChart(type="bar", title="Items", labels=["A", "B"], series={"Open": [0, 12]})],
        sections={"Note": "A | B and x < 3. <!channel>"},
        question="Which project should we compare?",
        choices=["Juniper", "Alder"],
    )


@pytest.mark.asyncio
async def test_fragmented_view_is_one_message_with_native_blocks_and_fallback():
    source = dashboard().to_markdown()
    entity = make_streaming_entity([content(c) for c in source])
    ctx = make_ctx(agent=entity, buffer_size=1)
    event = make_message_event_context(ctx, "Show a dashboard")
    client = make_client()
    await executor.run_event(event, client, ctx)
    client.chat_startStream.assert_not_awaited()
    client.chat_postMessage.assert_awaited_once()
    message = client.chat_postMessage.await_args.kwargs
    assert message["thread_ts"] == event.thread_ts
    blocks = message["blocks"]
    assert [b["type"] for b in blocks] == [
        "header",
        "section",
        "section",
        "data_visualization",
        "section",
        "section",
        "actions",
    ]
    assert blocks[3]["chart"]["series"][0]["data"] == [{"label": "A", "value": 0}, {"label": "B", "value": 12}]
    assert "A: 0" in message["text"] and "B: 12" in message["text"]
    assert "A | B" in message["text"] and "<!channel>" not in message["text"]
    assert message["link_names"] is False and message["mrkdwn"] is False
    assert [b["text"]["text"] for b in blocks[-1]["elements"]] == ["Juniper", "Alder"]
    assert "slack-view" not in message["text"]


@pytest.mark.asyncio
async def test_rejected_view_falls_back_only_on_definitive_rejection():
    ctx = make_ctx()
    event = make_message_event_context(ctx, "dashboard")
    for failure, count in [(slack_error("invalid_blocks"), 2), (TimeoutError(), 1)]:
        client = make_client()
        client.chat_postMessage.side_effect = [failure, {"ok": True}]
        response = SimpleNamespace(
            images=None,
            files=None,
            videos=None,
            audio=None,
            content=dashboard().to_markdown(),
            reasoning_content=None,
            status=executor.RunStatus.completed,
        )
        if count == 1:
            with pytest.raises(TimeoutError):
                await executor.post_response(event, client, ctx, response)
        else:
            await executor.post_response(event, client, ctx, response, metadata=reply_mark("r", 1))
            assert "blocks" not in client.chat_postMessage.await_args.kwargs
            assert client.chat_postMessage.await_args.kwargs["metadata"] == reply_mark("r", 1)
            assert posted(client)[0] == posted(client)[1]
        assert client.chat_postMessage.await_count == count


@pytest.mark.parametrize("kind", ["bar", "line", "area", "pie"])
def test_native_charts(kind):
    chart = SlackChart(type=kind, title="Sales", labels=["A", "B"], series={"New": [1, 2]})
    assert chart.block()["chart"]["type"] == kind
    assert ("segments" in chart.block()["chart"]) == (kind == "pie")


@pytest.mark.parametrize(
    "bad",
    [
        {"series": {"Sales": [1]}},
        {"labels": ["A", "A"]},
        {"type": "pie", "series": {"Sales": [-1, 2]}},
        {"series": {"Sales": [1, float("nan")]}},
        {"type": "pie", "series": {"X": [1, 2], "Y": [1, 2]}},
        {"series": {"Sales": [True, 2]}},
        {"type": "image", "url": "https://example.com"},
    ],
)
def test_invalid_chart_is_not_rendered(bad):
    spec = dict(type="bar", title="Sales", labels=["A", "B"], series={"Sales": [1, 2]})
    with pytest.raises(ValueError):
        SlackChart.model_validate({**spec, **bad})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["Plain answer", "~~~python\nx < 3\n~~~", "A | B", "See the example below\n" + dashboard().to_markdown()]
)
async def test_regular_markdown_unchanged(text):
    ctx = make_ctx(agent=make_streaming_entity([content(c) for c in text]), buffer_size=1)
    client = make_client()
    await executor.run_event(make_message_event_context(ctx, "hello"), client, ctx)
    assert stream_text(client) == text
    client.chat_postMessage.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirmed_choice_passes_visible_label_through_authorized_thread_once():
    ctx = make_ctx()
    ctx.bot_user_id = "U_BOT"
    event = make_message_event_context(ctx, "dashboard")
    button = dashboard().blocks(event.owner)[-1]["elements"][0]
    payload = {
        "user": {"id": event.owner},
        "channel": {"id": "C1"},
        "team": {"id": "T1"},
        "message": {"user": "U_BOT", "ts": "2.1", "thread_ts": "1.1", "blocks": [dashboard().blocks(event.owner)[-1]]},
        "actions": [dict(button, action_ts="3.1")],
    }
    client = make_client()
    with (
        patch.object(handlers.executor, "run_event", new_callable=AsyncMock) as run,
        patch.object(handlers, "_authorize_event", new_callable=AsyncMock, return_value=True) as auth,
    ):
        await asyncio.gather(*(handlers.handle_view_choice(payload, client, ctx) for _ in range(2)))
        auth.assert_awaited_once()
        run.assert_awaited_once()
        received = run.await_args.args[0]
        assert (received.channel, received.thread_ts, received.owner) == ("C1", "1.1", event.owner)
        assert "Juniper" in received.text
        assert received.session_id == f"{ctx.entity_id}:C1:1.1"
        await handlers.handle_view_choice({**payload, "user": {"id": "someone-else"}}, client, ctx)
        client.chat_postEphemeral.assert_awaited_once()
        run.assert_awaited_once()


def test_view_round_trip_and_reject_untrusted_properties():
    view = dashboard()
    assert parse_view(view.to_markdown()) == view
    assert parse_view("Example\n" + view.to_markdown()) is None
    rejected = parse_view(view.to_markdown().replace('"title":', '"action_id":"submit_pause","title":', 1))
    assert rejected and not rejected.choices and not rejected.charts
    for bad in [
        {"choices": ["A", "B"]},
        {"table": [["One"], ["A", "B"]]},
        {"question": "Which?", "choices": ["A", "A"]},
        {"question": "Which?", "choices": ["A", "<!here>"]},
    ]:
        with pytest.raises(ValueError):
            SlackView(title="View", **bad)


@pytest.mark.asyncio
async def test_views_can_be_disabled():
    source = dashboard().to_markdown()
    entity = make_streaming_entity([content(source)])
    ctx = make_ctx(agent=entity, generated_views=False)
    client = make_client()
    await executor.run_event(make_message_event_context(ctx), client, ctx)
    assert stream_text(client) == source
    assert "Slack reply format" not in entity.calls[0][1]["dependencies"]


@pytest.mark.asyncio
async def test_progress_finishes_before_view_and_mark_is_only_on_the_view():
    from .test_slack_executor import tool_started

    ctx = make_ctx(agent=make_streaming_entity([tool_started(), content(dashboard().to_markdown())]))
    client = make_client()
    with patch.object(executor, "live_reply_mark", AsyncMock(return_value=reply_mark("r", 1))):
        await executor.run_event(make_message_event_context(ctx), client, ctx)
    assert "metadata" not in client.chat_stopStream.await_args.kwargs
    assert client.chat_postMessage.await_args.kwargs["metadata"] == reply_mark("r", 1)
    assert not stream_text(client)


@pytest.mark.asyncio
async def test_stopping_progress_suppresses_view_and_background_redelivery():
    from .test_slack_executor import tool_started

    ctx = make_ctx(agent=make_streaming_entity([tool_started(), content(dashboard().to_markdown())]))
    client = make_client()
    client.chat_stopStream.side_effect = slack_error("stopped_by_user")
    with patch.object(executor, "live_reply_mark", AsyncMock(return_value=reply_mark("r", 1))):
        await executor.run_event(make_message_event_context(ctx), client, ctx)
    client.chat_stopStream.assert_awaited_once()
    client.chat_postMessage.assert_not_awaited()
    assert ctx.runs.replied("r", 1)


@pytest.mark.usefixtures("auth_test_mock")
def test_signed_button_delivery_reaches_same_thread_and_session():
    from fastapi.testclient import TestClient
    from slack_sdk.web.async_client import AsyncWebClient

    from .conftest import BOT_USER_ID, build_app, make_action_body, make_agent_mock, make_signed_request, wait_until

    agent = make_agent_mock()
    agent.aget_session.return_value = None
    agent._uses_native_hitl = False
    actions = dashboard().blocks("U123")[-1]
    button = actions["elements"][1]
    payload = make_action_body(button["action_id"], button["value"])
    payload["message"].update(user=BOT_USER_ID, blocks=[actions])
    payload["actions"][0].update(text=button["text"], action_ts="333.444")
    with (
        patch.object(AsyncWebClient, "chat_postMessage", new_callable=AsyncMock) as post,
        patch.object(AsyncWebClient, "assistant_threads_setStatus", new_callable=AsyncMock),
        patch.object(AsyncWebClient, "users_info", new_callable=AsyncMock, return_value={}),
        patch.object(AsyncWebClient, "conversations_info", new_callable=AsyncMock, return_value={}),
        TestClient(build_app(agent)) as client,
    ):
        assert make_signed_request(client, payload, path="/interactions").status_code == 200
        wait_until(lambda: post.await_count > 0)
        agent.arun.assert_called_once()
        assert agent.arun.call_args.args[0] == "I chose Alder"
        assert agent.arun.call_args.kwargs["session_id"] == "agent-1:C123:111.222"
        assert post.await_args.kwargs["thread_ts"] == "111.222"


@pytest.mark.asyncio
async def test_incomplete_view_never_leaks_a_wire_payload():
    source = dashboard().to_markdown()[:-12]
    ctx = make_ctx(agent=make_streaming_entity([content(source)]))
    client = make_client()
    await executor.run_event(make_message_event_context(ctx), client, ctx)
    assert "Incomplete view" in posted(client)[0]
    assert "slack-view" not in posted(client)[0]
    assert "actions" not in str(client.chat_postMessage.await_args.kwargs["blocks"])


@pytest.mark.asyncio
async def test_choice_cannot_bypass_mapping_or_supply_hidden_input():
    ctx = make_ctx(users={"U2": "principal"})
    ctx.bot_user_id = "U_BOT"
    block = dashboard().blocks("U1")[-1]
    button = block["elements"][0]
    payload = {
        "user": {"id": "U1"},
        "channel": {"id": "C1"},
        "team": {"id": "T1"},
        "message": {"user": "U_BOT", "ts": "2.1", "thread_ts": "1.1", "blocks": [block]},
        "actions": [dict(button, action_ts="3.1")],
    }
    client = make_client()
    with patch.object(handlers.executor, "run_event", new_callable=AsyncMock) as run:
        await handlers.handle_view_choice(payload, client, ctx)
        client.chat_postEphemeral.assert_awaited_once()
        run.assert_not_awaited()
        ctx.users = None
        payload["actions"][0].update(text={"text": "Something else"}, action_ts="4.1")
        await handlers.handle_view_choice(payload, client, ctx)
        run.assert_not_awaited()


@pytest.mark.asyncio
async def test_interrupted_view_keeps_error_but_drops_partial_json():
    from agno.run.agent import RunErrorEvent

    entity = make_streaming_entity(
        [content(dashboard().to_markdown()[:-15]), RunErrorEvent(run_id="run-1", content="Interrupted")]
    )
    ctx = make_ctx(agent=entity)
    client = make_client()
    await executor.run_event(make_message_event_context(ctx), client, ctx)
    assert "slack-view" not in stream_text(client)
    assert "Interrupted" in stream_text(client)
    client.chat_postMessage.assert_not_awaited()
