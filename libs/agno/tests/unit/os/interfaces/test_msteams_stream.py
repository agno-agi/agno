from functools import partial
from typing import Any, List
from unittest.mock import AsyncMock, patch

import pytest

from agno.os.interfaces.msteams.helpers import MSTeamsConfig, _split_message
from agno.os.interfaces.msteams.stream import MSTeamsStream


def make_stream() -> MSTeamsStream:
    config = MSTeamsConfig(app_id="app-id", app_password="secret", tenant_id="tenant-123")
    return MSTeamsStream("https://svc", "conv-1", config, reply_to_activity_id="act-1")


class Clock:
    """A monotonic clock a test moves forward."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def activities(post: AsyncMock) -> List[Any]:
    return [call.args[2] for call in post.call_args_list]


@pytest.mark.asyncio
async def test_a_reply_grows_one_message_then_finishes_it():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
    ):
        await stream.append("Hel")
        clock.now += 1
        await stream.append("lo there")
        await stream.stop("Hello there, world")
    first, second, final = activities(post)
    assert first["type"] == "typing" and first["text"] == "Hel"
    assert first["entities"] == [{"type": "streaminfo", "streamType": "streaming", "streamSequence": 1}]
    assert second["text"] == "Hello there"
    assert second["entities"][0] == {
        "type": "streaminfo",
        "streamType": "streaming",
        "streamSequence": 2,
        "streamId": "s1",
    }
    assert final["type"] == "message" and final["text"] == "Hello there, world"
    assert final["entities"] == [{"type": "streaminfo", "streamType": "final", "streamId": "s1"}]


@pytest.mark.asyncio
async def test_updates_are_sent_at_most_once_a_second():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
    ):
        await stream.append("one")
        clock.now += 0.5
        await stream.append(" two")
    stream._cancel_timer()
    assert len(activities(post)) == 1


@pytest.mark.asyncio
async def test_a_failed_update_finishes_the_message_with_what_it_shows_and_sends_the_rest():
    clock, stream = Clock(), make_stream()
    post = AsyncMock(side_effect=[{"id": "s1"}, RuntimeError("throttled"), None])
    with (
        patch("agno.os.interfaces.msteams.stream._post_activity", post),
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.append("Hello")
        clock.now += 1
        await stream.append(" there")
        await stream.stop("Hello there")
    final = activities(post)[2]
    assert final["text"] == "Hello" and final["entities"][0]["streamType"] == "final"
    assert send.call_args.args[2] == "_(continued)_\n there"


@pytest.mark.asyncio
async def test_a_reply_that_never_opened_a_stream_is_sent_as_a_message():
    stream = make_stream()
    with (
        patch("agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, side_effect=RuntimeError),
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.append("Hello")
        await stream.stop("Hello")
    assert send.call_args.args[2] == "Hello"


@pytest.mark.asyncio
async def test_a_notice_after_streamed_text_keeps_the_text_and_follows_as_a_message():
    stream = make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.append("Let me delete that")
        await stream.stop(notice="This request needs an approval step.")
    assert activities(post)[-1]["text"] == "Let me delete that"
    assert send.call_args.args[2] == "This request needs an approval step."


@pytest.mark.asyncio
async def test_a_stream_near_its_lifetime_continues_in_a_new_message():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
    ):
        await stream.append("Early")
        await stream._expire_after(0)
        clock.now += 1
        await stream.append(" late")
        await stream.stop()
    sent = activities(post)
    assert [(a["type"], a["text"]) for a in sent] == [
        ("typing", "Early"),
        ("message", "Early"),
        ("typing", "_(continued)_\n late"),
        ("message", "_(continued)_  \n late"),
    ]
    assert "streamId" not in sent[2]["entities"][0]


@pytest.mark.asyncio
async def test_a_reply_past_one_message_continues_and_reopens_its_code_block():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=40)),
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock),
    ):
        await stream.append("```\nline one\n")
        clock.now += 1
        await stream.append("line two\nline three\nline four\n")
        await stream.stop()
    texts = [a["text"] for a in activities(post)]
    assert texts[1].endswith("\n```") and texts[1].startswith("```\nline one")
    assert texts[-1].startswith("_(continued)_\n```\n")


@pytest.mark.asyncio
async def test_text_written_before_a_tool_is_shown_before_it_runs():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
        patch("agno.os.interfaces.msteams.stream.asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        await stream.append("Let me")
        clock.now += 0.4
        await stream.append(" check the weather")
        await stream.flush()
    stream._cancel_timer()
    assert sleep.await_args.args[0] == pytest.approx(0.6)
    assert [a["text"] for a in activities(post)] == ["Let me", "Let me check the weather"]


@pytest.mark.asyncio
async def test_a_message_that_only_showed_a_status_ends_with_the_notice():
    stream = make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.inform("Running delete_file")
        await stream.stop(notice="This request needs an approval step.")
    final = activities(post)[-1]
    assert final["type"] == "message" and final["text"] == "This request needs an approval step."
    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_tool_status_shows_until_the_first_words():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
    ):
        await stream.inform("Running search_web")
        clock.now += 1
        await stream.append("Found it")
        clock.now += 1
        await stream.inform("Running fetch_page")
    sent = activities(post)
    assert [a["entities"][0]["streamType"] for a in sent] == ["informative", "streaming"]
    assert sent[0]["text"] == "Running search_web"


@pytest.mark.asyncio
async def test_stop_is_safe_to_call_twice():
    stream = make_stream()
    with patch(
        "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
    ) as post:
        await stream.append("Hello")
        await stream.stop()
        await stream.stop("Sorry")
    assert len(activities(post)) == 2
    assert stream.closed


@pytest.mark.asyncio
async def test_a_rotation_with_nothing_new_sends_no_continued_message():
    stream = make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.append("Early")
        await stream._expire_after(0)
        await stream.flush()
        await stream.stop(notice="Sorry, there was an error.")
    assert [a["text"] for a in activities(post)] == ["Early", "Early"]
    assert [call.args[2] for call in send.call_args_list] == ["Sorry, there was an error."]


@pytest.mark.asyncio
async def test_a_status_only_message_past_its_lifetime_ends_with_its_status():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
    ):
        await stream.inform("Running wait_seconds")
        await stream._expire_after(0)
        clock.now += 1
        await stream.append("Done waiting")
        await stream.stop()
    sent = [(a["type"], a["text"]) for a in activities(post)]
    assert sent == [
        ("typing", "Running wait_seconds"),
        ("message", "Running wait_seconds"),
        ("typing", "Done waiting"),
        ("message", "Done waiting"),
    ]


@pytest.mark.asyncio
async def test_a_status_only_message_whose_first_update_failed_finishes_with_the_reply():
    clock, stream = Clock(), make_stream()
    post = AsyncMock(side_effect=[{"id": "s1"}, RuntimeError("throttled"), None])
    with (
        patch("agno.os.interfaces.msteams.stream._post_activity", post),
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.inform("Running search")
        clock.now += 1
        await stream.append("Hello world")
        await stream.stop("Hello world")
    final = activities(post)[2]
    assert final["type"] == "message" and final["text"] == "Hello world"
    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_overflow_sent_at_the_end_keeps_its_code_block_across_messages():
    stream = make_stream()
    with (
        patch("agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}),
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=40)),
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.append("Intro\n")
        await stream.stop("Intro\n```\nline one\nline two\nline three\nline four\n```\n")
    sent = [call.args[2] for call in send.call_args_list]
    assert sent[0].startswith("_(continued)_\n")
    for message in sent:
        assert sum(line.startswith("```") for line in message.split("\n")) % 2 == 0


@pytest.mark.asyncio
async def test_every_overflow_message_after_the_first_is_marked_continued():
    stream = make_stream()
    with (
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=40)),
        patch("agno.os.interfaces.msteams.stream.send_teams_message_async", new_callable=AsyncMock) as send,
    ):
        await stream.stop("First paragraph here.\nSecond paragraph here.\nThird paragraph here.\n")
    sent = [call.args[2] for call in send.call_args_list]
    assert len(sent) > 1 and not sent[0].startswith("_(continued)_")
    assert all(message.startswith("_(continued)_\n") for message in sent[1:])


@pytest.mark.asyncio
async def test_a_code_block_closing_right_after_a_timer_cut_is_not_reopened_empty():
    clock, stream = Clock(), make_stream()
    with (
        patch(
            "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
        ) as post,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
    ):
        await stream.append("```\ncode line\n")
        await stream._expire_after(0)
        clock.now += 1
        await stream.append("```\nDone.")
        await stream.stop()
    texts = [a["text"] for a in activities(post)]
    assert texts[1] == "```\ncode line\n\n```"
    assert texts[-1] == "_(continued)_  \nDone."


@pytest.mark.asyncio
async def test_a_finished_stream_keeps_line_breaks_and_its_headings():
    stream = make_stream()
    with patch(
        "agno.os.interfaces.msteams.stream._post_activity", new_callable=AsyncMock, return_value={"id": "s1"}
    ) as post:
        await stream.append("## Summary\nfirst line\nsecond line")
        await stream.stop()
    # Teams rejects a finish that rewrites streamed text; added whitespace is accepted
    assert activities(post)[-1]["text"] == "## Summary\nfirst line  \nsecond line"
