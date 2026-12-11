import asyncio
import gc
import logging
import threading
from contextlib import contextmanager
from functools import partial
from typing import Any, Iterator, List, Optional, Tuple
from unittest.mock import patch

import httpx2
import pytest
from microsoft_teams.api import Account, ApiClient
from microsoft_teams.api.activities import MessageActivityInput
from microsoft_teams.api.models import ConversationAccount, ConversationReference
from microsoft_teams.apps import HttpStream

from agno.os.interfaces.msteams.helpers import MSTeamsConfig, _sdk_client, _split_message
from agno.os.interfaces.msteams.stream import _MSTeamsStream, _StreamGuard, _StreamStopped

from .test_msteams_helpers import TeamsHttp, teams_http

_real_sleep = asyncio.sleep
_PLACEHOLDER = "DO_NOT_USE_PLACEHOLDER_ID"
_BOT = {"id": "28:bot", "name": "Bot"}
_EXPIRED = httpx2.Response(403, json={"error": {"message": "Content stream exceeded streaming time."}})


class Clock:
    """A monotonic clock that sleeping moves forward, so pacing is measured without waiting.

    Long waits (the 9-minute rotation timer, the 15-second typing loop) never end on their own; tests call
    ``_expire_after(0)`` instead.
    """

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        if seconds >= 10:
            await asyncio.Event().wait()
        self.now += max(seconds, 0)
        await _real_sleep(0)


async def within_real_seconds(awaitable: Any, seconds: float = 5) -> None:
    """Await `awaitable`, failing after `seconds` of real time.

    The fake clock patches `time.monotonic`, which also drives the event loop's timers, so a wait such as the SDK's
    30-second close never ends in these tests; a thread measures real time instead.
    """
    task = asyncio.ensure_future(awaitable)
    finished = threading.Event()
    watchdog = asyncio.ensure_future(asyncio.to_thread(finished.wait, seconds))
    done, _ = await asyncio.wait({task, watchdog}, return_when=asyncio.FIRST_COMPLETED)
    finished.set()
    if task not in done:
        task.cancel()
        pytest.fail(f"still waiting after {seconds} s of real time")
    await task


async def settle() -> None:
    """Let the SDK's background flush tasks finish."""
    for _ in range(50):
        await _real_sleep(0)


@contextmanager
def streaming(*replies: Any) -> Iterator[Tuple[Clock, TeamsHttp]]:
    clock = Clock()
    with (
        teams_http(*replies) as http,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
        patch("agno.os.interfaces.msteams.stream.asyncio.sleep", clock.sleep),
    ):
        http.clock = clock
        yield clock, http


def config() -> MSTeamsConfig:
    return MSTeamsConfig(app_id="app-id", app_password="secret", tenant_id="tenant-123")


def make_stream() -> _MSTeamsStream:
    return _MSTeamsStream("https://svc", "conv-1", config(), reply_to_activity_id="act-1", bot_identity=_BOT)


def sent(http: TeamsHttp) -> List[Tuple[str, Optional[str]]]:
    """Each request as (kind, text): a stream's informative/streaming/final update, an in-place edit, or a message."""
    kinds = []
    for request, body in zip(http.requests, http.bodies):
        info = next((entity for entity in body.get("entities", []) if entity["type"] == "streaminfo"), None)
        kind = "edit" if request.method == "PUT" else info["streamType"] if info else body["type"]
        kinds.append((kind, body.get("text")))
    return kinds


def paced(http: TeamsHttp) -> bool:
    """Whether each streamed message's requests were at least a second apart; Teams' limit is per stream."""
    previous = None
    for time, (kind, _) in zip(http.times, sent(http)):
        if kind == "message":
            continue
        if previous is not None and time - previous < 1.0:
            return False
        previous = None if kind in ("final", "edit") else time
    return True


# === The guard, against the SDK's own HttpStream ===


def guarded_stream(guard: _StreamGuard) -> HttpStream:
    client = _sdk_client(config())
    client.use(guard)
    ref = ConversationReference(
        bot=Account(**_BOT),
        conversation=ConversationAccount(id="conv-1"),
        channel_id="msteams",
        service_url="https://svc",
        activity_id="act-1",
    )
    return HttpStream(ApiClient("https://svc", client), ref)


def text(delta: str) -> MessageActivityInput:
    return MessageActivityInput(text=delta, text_format="extendedmarkdown")


@pytest.mark.asyncio
async def test_guard_paces_sdk_stream_requests_and_stops_sdk_retries(caplog):
    guard = _StreamGuard()
    with streaming(
        httpx2.Response(201, json={"id": "s1"}), httpx2.Response(429, headers={"Retry-After": "0"}), 201, 500, 201
    ) as (_, http):
        stream = guarded_stream(guard)
        for delta in ("Hel", "lo", " there"):
            stream.emit(text(delta))
            await settle()
        assert guard.failed and guard.stream_id == "s1"
        await stream.close()
        del stream
        gc.collect()

    assert len(http.requests) == 5, "the SDK must not retry a request the guard stopped"
    assert paced(http)
    bodies = http.bodies
    assert [body["text"] for body in bodies] == ["Hel", "Hello", "Hello", "Hello there", "Hello there"]
    assert all(body["replyToId"] == "act-1" for body in bodies)
    assert bodies[-1]["entities"][0]["streamType"] == "final"
    assert guard.confirmed == "Hello there"
    assert not any(record.name == "asyncio" for record in caplog.records)


def _timeout(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout("timeout", request=request)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "opener",
    [httpx2.Response(201, content=b""), httpx2.Response(201, json={"id": ""}), 500, 404, _timeout],
    ids=["empty-body", "empty-id", "server-error", "refused", "timeout"],
)
async def test_unconfirmed_opener_sends_nothing_more_and_never_a_placeholder_id(opener):
    guard = _StreamGuard()
    with streaming(opener) as (_, http):
        stream = guarded_stream(guard)
        stream.emit(text("Hello"))
        await settle()
        assert guard.opened.is_set() and guard.failed and guard.stream_id is None
        stream.emit(text(" there"))
        await settle()

    assert len(http.requests) == 1
    assert all(_PLACEHOLDER not in request.content.decode() for request in http.requests)


@pytest.mark.asyncio
async def test_a_stream_update_that_never_reached_teams_is_retried_once():
    def dropped(request):
        raise httpx2.ConnectError("connection dropped", request=request)

    with streaming(dropped) as (_, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        await stream.stop()
        await stream.close()
    # The first update never left, so sending it again cannot open a second message
    assert sent(http) == [("streaming", "Hello"), ("streaming", "Hello"), ("final", "Hello")]
    assert paced(http)


@pytest.mark.asyncio
async def test_ten_minute_limit_passes_through_so_the_sdk_edits_the_message_in_place():
    guard = _StreamGuard()
    with streaming(httpx2.Response(201, json={"id": "s1"}), _EXPIRED, httpx2.Response(200, json={"id": "s1"})) as (
        _,
        http,
    ):
        stream = guarded_stream(guard)
        stream.emit(text("Hello"))
        await settle()
        stream.emit(text(" there"))
        await settle()
        await stream.close()

    assert guard.timed_out and not guard.failed
    put = http.requests[-1]
    assert (put.method, str(put.url)) == ("PUT", "https://svc/v3/conversations/conv-1/activities/s1")
    assert http.bodies[-1]["text"] == "Hello there"
    assert guard.confirmed == "Hello there"


def test_stream_errors_do_not_reach_asyncio_logs(caplog):
    async def fail() -> None:
        raise _StreamStopped()

    async def run() -> None:
        task = asyncio.get_running_loop().create_task(fail())
        await settle()
        del task
        gc.collect()

    with caplog.at_level(logging.ERROR, logger="asyncio"):
        asyncio.run(run())
    assert caplog.records == []


# === _MSTeamsStream: one reply across Teams messages ===


@pytest.mark.asyncio
async def test_a_reply_grows_one_message_then_finishes_it():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.append("Hel")
        await settle()
        clock.now += 1
        await stream.append("lo there")
        await settle()
        await stream.stop("Hello there, world")
        await stream.close()
    assert sent(http) == [
        ("streaming", "Hel"),
        ("streaming", "Hello there"),
        ("streaming", "Hello there, world"),
        ("final", "Hello there, world"),
    ]
    assert paced(http)
    for request, body in zip(http.requests, http.bodies):
        assert str(request.url) == "https://svc/v3/conversations/conv-1/activities"
        assert request.headers["Authorization"] == "Bearer bot-token"
        assert (body["textFormat"], body["replyToId"], body["from"]) == ("extendedmarkdown", "act-1", _BOT)
    assert [body["entities"][0].get("streamId") for body in http.bodies] == [None, "sent", "sent", "sent"]


@pytest.mark.asyncio
async def test_text_is_given_to_teams_at_most_once_a_second():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.append("one")
        await settle()
        clock.now += 0.5
        await stream.append(" two")
        await settle()
        assert sent(http) == [("streaming", "one")]
        await stream.close()


@pytest.mark.asyncio
async def test_a_failed_update_still_finishes_the_message_with_all_its_text(caplog):
    with streaming(201, 500) as (clock, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        clock.now += 1
        await stream.append(" there")
        await settle()
        clock.now += 1
        await stream.append(" again")
        await stream.stop()
        await stream.close()
    assert sent(http) == [
        ("streaming", "Hello"),
        ("streaming", "Hello there"),
        ("streaming", "Hello there again"),
        ("final", "Hello there again"),
    ]
    assert paced(http)
    assert (
        "Teams streaming update failed, sending the rest of the reply at the end: HTTPStatusError: POST status=500"
        in (caplog.text)
    )


@pytest.mark.asyncio
async def test_a_failed_update_with_a_newer_one_queued_finishes_without_waiting(caplog):
    in_flight, release = asyncio.Event(), asyncio.Event()

    async def refused_update(request):
        in_flight.set()
        await release.wait()
        return httpx2.Response(500)

    with streaming(201, refused_update) as (clock, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        clock.now += 1
        await stream.append(" there")
        await asyncio.wait_for(in_flight.wait(), timeout=1)
        clock.now += 1
        # Queued behind the update Teams is about to refuse
        await stream.append(" again")
        release.set()
        await settle()
        # The SDK's close would wait 30 s for a queue nothing flushes any more
        await within_real_seconds(stream.stop())
        await stream.close()
    assert sent(http) == [
        ("streaming", "Hello"),
        ("streaming", "Hello there"),
        ("streaming", "Hello there again"),
        ("final", "Hello there again"),
    ]
    assert (
        "Teams streaming update failed, sending the rest of the reply at the end: HTTPStatusError: POST status=500"
        in (caplog.text)
    )


@pytest.mark.asyncio
async def test_a_throttled_stream_waits_at_most_its_budget_and_still_finishes_the_whole_reply(caplog):
    throttled = [
        httpx2.Response(429, headers={"Retry-After": "5"}),
        httpx2.Response(429, headers={"Retry-After": "10"}),
    ]
    with streaming(201, *throttled) as (clock, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        clock.now += 1
        await stream.append(" there")
        await settle()
        await within_real_seconds(stream.stop("Hello there"))
        await stream.close()
    assert sent(http) == [
        ("streaming", "Hello"),
        ("streaming", "Hello there"),
        ("streaming", "Hello there"),
        ("final", "Hello there"),
    ]
    # Waiting 5 s and then 10 s more would exceed the 10-second throttle budget, so the update is given up after 5 s
    assert http.times[-1] - http.times[0] <= 1 + 10 + 1
    assert (
        "Teams streaming update failed, sending the rest of the reply at the end: HTTPStatusError: POST status=429"
        in (caplog.text)
    )


@pytest.mark.asyncio
async def test_a_message_teams_will_not_finish_or_edit_continues_after_what_it_took():
    with streaming(201, 500, 500, 500) as (clock, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        clock.now += 1
        await stream.append(" there")
        await stream.stop()
        await stream.close()
    assert sent(http) == [
        ("streaming", "Hello"),
        ("streaming", "Hello there"),
        ("final", "Hello there"),
        ("edit", "Hello there"),
        ("message", "_(continued)_  \n there"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "final",
    [502, httpx2.Response(429, headers={"Retry-After": "31"})],
    ids=["server-error", "throttled-too-long"],
)
async def test_a_refused_final_after_every_word_was_shown_is_finished_in_place(final, caplog):
    with streaming(201, final, httpx2.Response(200, json={"id": "sent"})) as (_, http):
        stream = make_stream()
        await stream.append("Hello there")
        await settle()
        await stream.stop()
        await stream.close()
    # The user already sees every word: the message is finished with an edit, and nothing is sent again
    assert sent(http) == [("streaming", "Hello there"), ("final", "Hello there"), ("edit", "Hello there")]
    edit = http.requests[-1]
    assert (edit.method, str(edit.url)) == ("PUT", "https://svc/v3/conversations/conv-1/activities/sent")
    assert "streaminfo" not in edit.content.decode()
    assert (
        "Teams streamed reply could not be finished, editing it in place: HTTPStatusError: POST status=" in caplog.text
    )


@pytest.mark.asyncio
async def test_a_refused_final_and_edit_send_nothing_the_user_already_sees(caplog):
    with streaming(201, 502, 502) as (_, http):
        stream = make_stream()
        await stream.append("Hello there")
        await settle()
        await stream.stop()
        await stream.close()
    assert sent(http) == [("streaming", "Hello there"), ("final", "Hello there"), ("edit", "Hello there")]
    assert "Teams streamed reply could not be edited either: HTTPStatusError: PUT status=502" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "opener",
    [httpx2.Response(201, content=b""), httpx2.Response(201, json={"id": ""}), 500, 404, _timeout],
    ids=["empty-body", "empty-id", "server-error", "refused", "timeout"],
)
async def test_an_unconfirmed_first_update_sends_the_whole_answer_once_as_a_message(opener):
    with streaming(opener) as (clock, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        clock.now += 1
        await stream.append(" world")
        await stream.stop("Hello world")
        await stream.close()
    # The first update held at most the first words; the stream is never finished, so nothing waits for its id
    assert sent(http) == [("streaming", "Hello"), ("message", "Hello world")]
    assert all(_PLACEHOLDER not in request.content.decode() for request in http.requests)


@pytest.mark.asyncio
async def test_a_notice_after_streamed_text_keeps_the_text_and_follows_as_a_message():
    with streaming() as (_, http):
        stream = make_stream()
        await stream.append("Let me delete that")
        await stream.stop(notice="This request needs an approval step.")
        await stream.close()
    assert sent(http) == [
        ("streaming", "Let me delete that"),
        ("final", "Let me delete that"),
        ("message", "This request needs an approval step."),
    ]


@pytest.mark.asyncio
async def test_a_stream_near_its_lifetime_continues_in_a_new_message():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.append("Early")
        await settle()
        await stream._expire_after(0)
        clock.now += 1
        await stream.append(" late")
        await stream.stop()
        await stream.close()
    assert sent(http) == [
        ("streaming", "Early"),
        ("final", "Early"),
        ("streaming", "_(continued)_  \n late"),
        ("final", "_(continued)_  \n late"),
    ]
    assert "streamId" not in http.bodies[2]["entities"][0]


@pytest.mark.asyncio
async def test_teams_ten_minute_limit_edits_the_message_and_the_reply_continues_below():
    with streaming(201, _EXPIRED, httpx2.Response(200, json={"id": "sent"})) as (clock, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        clock.now += 1
        await stream.append(" there")
        await settle()
        clock.now += 1
        await stream.append(" again")
        await stream.stop()
        await stream.close()
    assert sent(http) == [
        ("streaming", "Hello"),
        ("streaming", "Hello there"),
        ("edit", "Hello there"),
        ("streaming", "_(continued)_  \n again"),
        ("final", "_(continued)_  \n again"),
    ]
    assert paced(http)


@pytest.mark.asyncio
async def test_a_reply_past_one_message_continues_and_reopens_its_code_block():
    with (
        streaming() as (clock, http),
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=80)),
    ):
        stream = make_stream()
        await stream.append("```\nline one\n")
        await settle()
        clock.now += 1
        await stream.append("line two\nline three\nline four\n")
        await stream.stop()
        await stream.close()
    finals = [message for kind, message in sent(http) if kind == "final"]
    assert finals == ["```\nline one\nline two\nline three\n\n```", "_(continued)_\n```\nline four\n"]
    assert paced(http)


@pytest.mark.asyncio
async def test_a_line_longer_than_a_message_after_a_cut_is_split_at_the_size_limit():
    with (
        streaming() as (clock, http),
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=80)),
    ):
        stream = make_stream()
        await stream.append("Intro line\n")
        await settle()
        clock.now += 1
        await stream.append("y" * 100 + "\nend")
        await stream.stop()
        await stream.close()
    delivered = [message for kind, message in sent(http) if kind in ("final", "message")]
    assert "".join(delivered).count("y") == 100
    assert delivered[-1].endswith("end")
    assert all(len(message) <= 40 for message in delivered)


@pytest.mark.asyncio
async def test_text_written_before_a_tool_is_shown_before_it_runs():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.append("Let me")
        await settle()
        clock.now += 0.4
        await stream.append(" check the weather")
        await stream.flush()
        await settle()
        await stream.close()
    assert sent(http) == [("streaming", "Let me"), ("streaming", "Let me check the weather")]
    assert paced(http)


@pytest.mark.asyncio
async def test_a_message_that_only_showed_a_status_ends_with_the_notice():
    with streaming() as (_, http):
        stream = make_stream()
        await stream.inform("Running delete_file")
        await settle()
        await stream.stop(notice="This request needs an approval step.")
        await stream.close()
    assert sent(http) == [
        ("informative", "Running delete_file"),
        ("streaming", "This request needs an approval step."),
        ("final", "This request needs an approval step."),
    ]


@pytest.mark.asyncio
async def test_a_tool_status_shows_until_the_first_words():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.inform("Running search_web")
        await settle()
        clock.now += 1
        await stream.append("Found it")
        await settle()
        clock.now += 1
        await stream.inform("Running fetch_page")
        await settle()
        await stream.close()
    assert sent(http) == [("informative", "Running search_web"), ("streaming", "Found it")]


@pytest.mark.asyncio
async def test_stop_is_safe_to_call_twice():
    with streaming() as (_, http):
        stream = make_stream()
        await stream.append("Hello")
        await stream.stop()
        await stream.stop("Sorry")
        await stream.close()
    assert sent(http) == [("streaming", "Hello"), ("final", "Hello")]
    assert stream.closed


@pytest.mark.asyncio
async def test_a_rotation_with_nothing_new_sends_no_continued_message():
    with streaming() as (_, http):
        stream = make_stream()
        await stream.append("Early")
        await settle()
        await stream._expire_after(0)
        await stream.flush()
        await stream.stop(notice="Sorry, there was an error.")
        await stream.close()
    assert sent(http) == [("streaming", "Early"), ("final", "Early"), ("message", "Sorry, there was an error.")]


@pytest.mark.asyncio
async def test_a_status_only_message_past_its_lifetime_ends_with_its_status():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.inform("Running wait_seconds")
        await settle()
        await stream._expire_after(0)
        clock.now += 1
        await stream.append("Done waiting")
        await stream.stop()
        await stream.close()
    assert sent(http) == [
        ("informative", "Running wait_seconds"),
        ("streaming", "Running wait_seconds"),
        ("final", "Running wait_seconds"),
        ("streaming", "Done waiting"),
        ("final", "Done waiting"),
    ]


@pytest.mark.asyncio
async def test_a_status_only_message_whose_first_update_failed_finishes_with_the_reply():
    with streaming(201, 500) as (clock, http):
        stream = make_stream()
        await stream.inform("Running search")
        await settle()
        clock.now += 1
        await stream.append("Hello world")
        await stream.stop("Hello world")
        await stream.close()
    assert sent(http) == [("informative", "Running search"), ("streaming", "Hello world"), ("final", "Hello world")]


@pytest.mark.asyncio
async def test_overflow_sent_at_the_end_keeps_its_code_block_across_messages():
    with (
        streaming() as (_, http),
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=40)),
    ):
        stream = make_stream()
        await stream.append("Intro\n")
        await stream.stop("Intro\n```\nline one\nline two\nline three\nline four\n```\n")
        await stream.close()
    messages = [message for kind, message in sent(http) if kind == "message"]
    assert messages[0].startswith("_(continued)_")
    for message in messages:
        assert sum(line.startswith("```") for line in message.split("\n")) % 2 == 0


@pytest.mark.asyncio
async def test_every_overflow_message_after_the_first_is_marked_continued():
    with (
        streaming() as (_, http),
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=40)),
    ):
        stream = make_stream()
        await stream.stop("First paragraph here.\nSecond paragraph here.\nThird paragraph here.\n")
        await stream.close()
    messages = [message for kind, message in sent(http) if kind == "message"]
    assert len(messages) == len(sent(http)) > 1 and not messages[0].startswith("_(continued)_")
    assert all(message.startswith("_(continued)_") for message in messages[1:])


@pytest.mark.asyncio
async def test_a_code_block_closing_right_after_a_timer_cut_is_not_reopened_empty():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.append("```\ncode line\n")
        await settle()
        await stream._expire_after(0)
        clock.now += 1
        await stream.append("```\nDone.")
        await stream.stop()
        await stream.close()
    finals = [message for kind, message in sent(http) if kind == "final"]
    assert finals == ["```\ncode line\n\n```", "_(continued)_  \nDone."]


@pytest.mark.asyncio
async def test_streamed_text_keeps_headings_and_only_ever_grows_with_line_breaks():
    with streaming() as (clock, http):
        stream = make_stream()
        await stream.append("Intro\n## Summary\nfirst line\nsec")
        await settle()
        clock.now += 1
        await stream.append("ond line\n\nnext paragraph")
        await stream.stop()
        await stream.close()
    texts = [message for _, message in sent(http)]
    # A line's break is added when it ends, so every update extends the one before
    assert all(later.startswith(earlier) for earlier, later in zip(texts, texts[1:]))
    # Streamed headings stay headings, so the line above one needs no hard break
    assert texts[-1] == "Intro\n## Summary\nfirst line  \nsecond line\n\nnext paragraph"


_HARSH = {"Harsh Sinha": "29:harsh"}
_HARSH_ENTITY = {
    "type": "mention",
    "text": "<at>Harsh Sinha</at>",
    "mentioned": {"id": "29:harsh", "name": "Harsh Sinha"},
}


def tagging_stream() -> _MSTeamsStream:
    return _MSTeamsStream(
        "https://svc", "conv-1", config(), reply_to_activity_id="act-1", bot_identity=_BOT, mention_ids=_HARSH
    )


@pytest.mark.asyncio
async def test_a_streamed_reply_tags_people_and_carries_the_mentions_on_its_final():
    with streaming() as (clock, http):
        stream = tagging_stream()
        await stream.append("Hi @Har")
        await settle()
        clock.now += 1
        await stream.append("sh Sinha, your report is ready")
        await settle()
        await stream.stop("Hi @Harsh Sinha, your report is ready")
        await stream.close()
    tagged = "Hi <at>Harsh Sinha</at>, your report is ready"
    # A name still being written is held back: streamed text can never be rewritten into a tag afterwards
    assert sent(http) == [("streaming", "Hi "), ("streaming", tagged), ("final", tagged)]
    assert _HARSH_ENTITY in http.bodies[-1]["entities"]
    assert all("entities" not in body or _HARSH_ENTITY not in body["entities"] for body in http.bodies[:-1])


@pytest.mark.asyncio
async def test_a_tagged_reply_sent_as_a_message_keeps_its_mentions():
    with streaming(500) as (_, http):
        stream = tagging_stream()
        await stream.append("Hi @Harsh Sinha, done")
        await settle()
        await stream.stop("Hi @Harsh Sinha, done")
        await stream.close()
    assert sent(http) == [("streaming", "Hi <at>Harsh Sinha</at>, done"), ("message", "Hi <at>Harsh Sinha</at>, done")]
    assert http.bodies[-1]["entities"] == [_HARSH_ENTITY]


@pytest.mark.asyncio
async def test_a_tag_is_never_cut_between_two_messages():
    with (
        streaming() as (clock, http),
        # 40 characters a message: the cut would land inside the tag that starts at character 29
        patch("agno.os.interfaces.msteams.stream._split_message", partial(_split_message, limit_bytes=80)),
    ):
        stream = tagging_stream()
        await stream.append("Twenty-eight characters here @Harsh Sinha and more words after the tag")
        await settle()
        await stream.stop()
        await stream.close()
    finals = [message for kind, message in sent(http) if kind in ("final", "message")]
    assert "".join(finals).count("<at>Harsh Sinha</at>") == 1
    assert all(message.count("<at>") == message.count("</at>") for message in finals)


@pytest.mark.asyncio
async def test_close_releases_the_reply_connections_without_a_stop():
    with streaming() as (_, http):
        stream = make_stream()
        await stream.append("Hello")
        await settle()
        await stream.close()
        await stream.append(" more")
        await settle()
    assert stream._client.http.is_closed
    assert sent(http) == [("streaming", "Hello")]


@pytest.mark.asyncio
async def test_streaming_keeps_ids_text_and_urls_out_of_logs(caplog):
    caplog.set_level(logging.DEBUG)
    with streaming(201, _EXPIRED, 500, 500) as (clock, http):
        stream = _MSTeamsStream(
            "https://SENTINEL-HOST.example",
            "19:SENTINEL-CONV",
            config(),
            reply_to_activity_id="SENTINEL-ACTIVITY",
            bot_identity={"id": "28:SENTINEL-BOT", "name": "SENTINEL-NAME"},
        )
        for delta in ("SENTINEL-TEXT one", " two", " three"):
            await stream.append(delta)
            await settle()
            clock.now += 1
        await stream.stop()
        await stream.close()
        gc.collect()
    assert len(http.requests) > 4
    # The safe diagnostics survive the stream guard: error type, method and status, nothing from the response
    assert "Teams streamed reply could not be edited either: HTTPStatusError: PUT status=500" in caplog.text
    assert "SENTINEL" not in caplog.text
