import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from agno.os.interfaces.slack import executor, handlers
from agno.os.interfaces.slack.durable import reply_mark
from agno.os.interfaces.slack.views import VIEW_FENCE, SlackChart, SlackView, parse_view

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


def choice_payload(owner, blocks, button=None):
    payload = {
        "user": {"id": owner},
        "channel": {"id": "C1"},
        "team": {"id": "T1"},
        "message": {"user": "U_BOT", "ts": "2.1", "thread_ts": "1.1", "text": "Delivery", "blocks": blocks},
    }
    if button is not None:
        payload["actions"] = [dict(button, action_ts="3.1")]
    return payload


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
    block = dashboard().blocks(event.owner)[-1]
    payload = choice_payload(event.owner, [block], block["elements"][0])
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
    assert parse_view(view.to_markdown()) == (view, "")
    assert parse_view("Example\n" + view.to_markdown()) == (None, "")
    rejected, _ = parse_view(view.to_markdown().replace('"title":', '"action_id":"submit_pause","title":', 1))
    assert isinstance(rejected, str) and "Juniper" in rejected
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
        patch.object(AsyncWebClient, "conversations_replies", new_callable=AsyncMock, return_value={}),
        patch.object(AsyncWebClient, "chat_update", new_callable=AsyncMock),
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
    payload = choice_payload("U1", [block], block["elements"][0])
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


@pytest.mark.asyncio
async def test_view_after_text_and_a_tool_call_still_renders():
    from .test_slack_executor import tool_started

    source = dashboard().to_markdown()
    entity = make_streaming_entity([content("Checking the projects."), tool_started()] + [content(c) for c in source])
    ctx = make_ctx(agent=entity, buffer_size=1)
    client = make_client()
    await executor.run_event(make_message_event_context(ctx), client, ctx)
    assert stream_text(client) == "Checking the projects."
    assert client.chat_postMessage.await_args.kwargs["blocks"][0]["type"] == "header"
    assert "slack-view" not in posted(client)[0]


@pytest.mark.asyncio
async def test_non_streaming_view_after_text_and_a_tool_call_still_renders():
    from agno.models.message import Message

    ctx = make_ctx()
    client = make_client()
    source = dashboard().to_markdown()
    response = SimpleNamespace(
        images=None,
        files=None,
        videos=None,
        audio=None,
        content="Checking the projects." + source,
        messages=[
            Message(role="assistant", content="Checking the projects."),
            Message(role="tool", content="Juniper: 2"),
            Message(role="assistant", content=source),
        ],
        reasoning_content=None,
        status=executor.RunStatus.completed,
    )
    await executor.post_response(make_message_event_context(ctx), client, ctx, response)
    first, view = client.chat_postMessage.await_args_list
    assert first.kwargs["text"] == "Checking the projects."
    assert view.kwargs["blocks"][0]["type"] == "header"
    assert "slack-view" not in view.kwargs["text"]


def test_view_accepts_common_model_output():
    view, after = parse_view(
        "```slack-view\n"
        '{"title":"Budget share across every initiative this quarter, by team",'
        '"metrics":{"Open":14},"table":[["Project","Open","Notes"],["Juniper",2,""]],'
        '"charts":[{"type":"pie","title":"Share","labels":["Customer Onboarding Revamp","Data Platform Migration"],'
        '"series":{"Budget":[60,40]}}]}\n```\nSource: CRM export.'
    )
    assert isinstance(view, SlackView) and after == "Source: CRM export."
    assert view.metrics == {"Open": "14"} and view.table[1] == ["Juniper", "2", ""]
    assert len(view.title) == 50 and all(len(label) <= 20 for label in view.charts[0].labels)
    assert view.blocks("U1")[-1]["rows"][1][2]["text"] == " "


@pytest.mark.asyncio
async def test_view_slack_cannot_show_still_posts_its_data_as_text():
    source = '```slack-view\n{"title":"Tickets","charts":[{"type":"pie","title":"Status","labels":["Open","Blocked"],"series":{"Tickets":[2,0]}}]}\n```'
    ctx = make_ctx(agent=make_streaming_entity([content(source)]))
    client = make_client()
    await executor.run_event(make_message_event_context(ctx), client, ctx)
    message = client.chat_postMessage.await_args.kwargs
    assert "blocks" not in message
    assert "Open: 2" in message["text"] and "Blocked: 0" in message["text"]


def view_client():
    """A client whose view reads return the blocks of its last update, read after a yield, as two clicks race."""
    client = make_client()
    view = {"ts": "2.1", "blocks": []}

    async def replies(**kwargs):
        await asyncio.sleep(0)
        return {"messages": [dict(view)]}

    async def update(**kwargs):
        await asyncio.sleep(0)
        view["blocks"] = kwargs["blocks"]

    client.conversations_replies = AsyncMock(side_effect=replies)
    client.chat_update = AsyncMock(side_effect=update)
    return client


async def start(event, *args, on_start):
    await on_start()


@pytest.mark.asyncio
async def test_same_choice_twice_runs_once_and_lists_it_as_picked():
    ctx = make_ctx()
    ctx.bot_user_id = "U_BOT"
    event = make_message_event_context(ctx, "dashboard")
    blocks = dashboard().blocks(event.owner)
    click = choice_payload(event.owner, blocks, blocks[-1]["elements"][0])
    client = view_client()
    with (
        patch.object(handlers.executor, "run_event", new_callable=AsyncMock, side_effect=start) as run,
        patch.object(handlers, "_authorize_event", new_callable=AsyncMock, return_value=True),
    ):
        await asyncio.gather(*(handlers.handle_view_choice(click, client, ctx) for _ in range(2)))
        # A later click on the picked button finds the same run
        marked = client.chat_update.await_args.kwargs["blocks"]
        await handlers.handle_view_choice(choice_payload(event.owner, marked, marked[-2]["elements"][0]), client, ctx)
    run.assert_awaited_once()
    # The turn is the view's own message, which a Task's result delivery reads back
    assert run.await_args.args[0].message_ts == "2.1"
    updated = client.chat_update.await_args.kwargs
    assert updated["ts"] == "2.1"
    actions, picked = updated["blocks"][-2:]
    assert actions["block_id"] == blocks[-1]["block_id"]
    assert [b["text"]["text"] for b in actions["elements"]] == ["Juniper", "Alder"]
    assert picked["elements"][0]["text"] == "Picked: Juniper"


@pytest.mark.asyncio
async def test_two_different_choices_run_twice_and_list_both_as_picked():
    ctx = make_ctx()
    ctx.bot_user_id = "U_BOT"
    event = make_message_event_context(ctx, "dashboard")
    blocks = dashboard().blocks(event.owner)
    clicks = [choice_payload(event.owner, blocks, button) for button in blocks[-1]["elements"]]
    client = view_client()
    with (
        patch.object(handlers.executor, "run_event", new_callable=AsyncMock, side_effect=start) as run,
        patch.object(handlers, "_authorize_event", new_callable=AsyncMock, return_value=True),
    ):
        await asyncio.gather(*(handlers.handle_view_choice(click, client, ctx) for click in clicks))
    turns = [call.args[0] for call in run.await_args_list]
    assert sorted(turn.text for turn in turns) == ["I chose Alder", "I chose Juniper"]
    assert len({turn.run_id for turn in turns}) == 2
    assert {turn.message_ts for turn in turns} == {"2.1"}
    actions, picked = client.chat_update.await_args.kwargs["blocks"][-2:]
    assert [b["text"]["text"] for b in actions["elements"]] == ["Juniper", "Alder"]
    # The line lists both picks in the order their turns started
    assert picked["elements"][0]["text"] == "Picked: " + ", ".join(turn.text.removeprefix("I chose ") for turn in turns)


@pytest.mark.asyncio
async def test_text_after_the_view_is_posted_after_it():
    source = dashboard().to_markdown() + "\nSource: CRM export."
    ctx = make_ctx(agent=make_streaming_entity([content(source)]))
    client = make_client()
    await executor.run_event(make_message_event_context(ctx), client, ctx)
    view, after = client.chat_postMessage.await_args_list
    assert view.kwargs["blocks"][0]["type"] == "header"
    assert "Source: CRM export." in after.kwargs["text"]
    response = SimpleNamespace(
        images=None,
        files=None,
        videos=None,
        audio=None,
        content=source,
        reasoning_content=None,
        status=executor.RunStatus.completed,
    )
    client = make_client()
    await executor.post_response(make_message_event_context(ctx), client, ctx, response)
    view, after = client.chat_postMessage.await_args_list
    assert view.kwargs["blocks"][0]["type"] == "header"
    assert "Source: CRM export." in after.kwargs["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize("refusal", ["refused", "busy"])
async def test_refused_or_busy_choice_leaves_the_view_unchanged(refusal):
    from agno.exceptions import SessionBusyError

    async def busy(*args, **kwargs):
        raise SessionBusyError("busy")
        yield

    entity = make_streaming_entity()
    entity.arun = Mock(side_effect=busy)
    ctx = make_ctx(agent=entity)
    ctx.bot_user_id = "U_BOT"
    event = make_message_event_context(ctx, "dashboard")
    # A view with one choice already picked; a second, refused or busy choice leaves it as it is
    blocks = handlers._mark_choices(dashboard().blocks(event.owner), [0])
    payload = choice_payload(event.owner, blocks, blocks[-2]["elements"][1])
    client = make_client()
    with patch.object(handlers, "_authorize_event", new_callable=AsyncMock, return_value=refusal == "busy"):
        await handlers.handle_view_choice(payload, client, ctx)
        await handlers.handle_view_choice({**payload, "user": {"id": "someone-else"}}, client, ctx)
    client.chat_update.assert_not_awaited()


@pytest.mark.asyncio
async def test_refused_choice_can_be_answered_again():
    ctx = make_ctx()
    ctx.bot_user_id = "U_BOT"
    event = make_message_event_context(ctx, "dashboard")
    blocks = dashboard().blocks(event.owner)
    payload = choice_payload(event.owner, blocks, blocks[-1]["elements"][0])
    client = view_client()
    with (
        patch.object(handlers.executor, "run_event", new_callable=AsyncMock, side_effect=start) as run,
        patch.object(handlers, "_authorize_event", new_callable=AsyncMock, side_effect=[False, True, True]),
    ):
        await handlers.handle_view_choice(payload, client, ctx)
        run.assert_not_awaited()
        await asyncio.gather(*(handlers.handle_view_choice(payload, client, ctx) for _ in range(2)))
    run.assert_awaited_once()
    client.chat_update.assert_awaited_once()


def test_table_past_slacks_limit_posts_its_data_as_text():
    view, _ = parse_view(SlackView(title="Rows").to_markdown().replace("}", ',"table":[["' + "x" * 1500 + '"]]}', 1))
    assert isinstance(view, SlackView)
    rows = ",".join(f'["{"x" * 1500}"]' for _ in range(7))
    view, _ = parse_view(SlackView(title="Rows").to_markdown().replace("}", f',"table":[{rows}]}}', 1))
    assert isinstance(view, str) and "x" * 1500 in view


def test_series_names_alike_once_shortened_post_their_data_as_text():
    chart = '{"type":"bar","title":"Open","labels":["A"],"series":{"Open items this week A":[1],"Open items this week B":[2]}}'
    view, _ = parse_view(f'```slack-view\n{{"title":"Items","charts":[{chart}]}}\n```')
    assert isinstance(view, str) and "A: 1" in view and "A: 2" in view


@pytest.mark.asyncio
async def test_choice_while_views_are_off_says_so():
    ctx = make_ctx(generated_views=False)
    payload = {"user": {"id": "U1"}, "channel": {"id": "C1"}, "message": {"thread_ts": "1.1"}, "actions": [{}]}
    client = make_client()
    with patch.object(handlers.executor, "run_event", new_callable=AsyncMock) as run:
        await handlers.handle_view_choice(payload, client, ctx)
    client.chat_postEphemeral.assert_awaited_once()
    run.assert_not_awaited()


@pytest.mark.parametrize(
    "text, shown",
    [
        ("Lima grows. ([a.example](https://a.example/x?utm_source=openai))", "Lima grows."),
        ("Lima grows ([a](https://a.example/Lima_(city)), [b](https://b.example)) fast.", "Lima grows fast."),
        # A page the list does not show would be lost
        ("Lima grows. ([c.example](https://c.example/x?utm_source=openai))", None),
        ("Read the guide ([Setup](https://docs.example)) first.", None),
        ("Lima grows ([b](https://b.example), [Setup](https://docs.example)).", None),
    ],
    ids=["openai", "listed", "openai not listed", "own link", "listed and own link"],
)
def test_only_a_citation_listed_under_the_view_leaves_its_text(text, shown):
    after = "More at ([b](https://b.example))."
    content = f'{VIEW_FENCE}\n{{"title": "Cities", "summary": "{text}"}}\n```\n\n{after}'
    view, rest = parse_view(content, {"https://a.example/x", "https://a.example/Lima_(city)", "https://b.example"})
    assert (view.summary, rest) == (shown or text, after)
