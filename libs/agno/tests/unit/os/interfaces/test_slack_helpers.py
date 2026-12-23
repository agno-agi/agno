from unittest.mock import AsyncMock, Mock, patch

import pytest

from agno.media import Audio
from agno.os.interfaces.slack.helpers import (
    BotNameResolver,
    EventDeduplicator,
    LookupCache,
    build_run_metadata,
    download_event_files_async,
    extract_event_context,
    member_name,
    post_ephemeral,
    resolve_session_id,
    resolve_slack_user,
    run_error_reply,
    send_slack_message_async,
    should_respond,
    stop_streams,
    strip_bot_mention,
    task_id,
    upload_response_media_async,
)
from agno.os.interfaces.slack.state import StreamState

from .conftest import slack_error


class TestTaskId:
    def test_truncates_long_name(self):
        result = task_id("A Very Long Agent Name Here", "id1")
        assert result == "a_very_long_agent_na_id1"
        assert len("a_very_long_agent_na") == 20

    def test_none_returns_base(self):
        assert task_id(None, "base_id") == "base_id"


class TestMemberName:
    def test_different_name_returned(self):
        chunk = Mock(agent_name="Research Agent")
        assert member_name(chunk, "Main Agent") == "Research Agent"

    def test_missing_attr_returns_none(self):
        chunk = Mock(spec=[])
        assert member_name(chunk, "Main Agent") is None


class TestShouldRespond:
    def test_app_mention_always_responds(self):
        assert should_respond({"type": "app_mention", "text": "hello"}, reply_to_mentions_only=True) is True

    def test_dm_always_responds(self):
        assert should_respond({"type": "message", "channel_type": "im"}, reply_to_mentions_only=True) is True

    def test_channel_blocked_with_mentions_only(self):
        assert should_respond({"type": "message", "channel_type": "channel"}, reply_to_mentions_only=True) is False

    def test_channel_allowed_without_mentions_only(self):
        assert should_respond({"type": "message", "channel_type": "channel"}, reply_to_mentions_only=False) is True

    def test_unknown_event_type(self):
        assert should_respond({"type": "reaction_added"}, reply_to_mentions_only=False) is False

    def test_app_mention_skipped_when_not_mentions_only(self):
        assert should_respond({"type": "app_mention", "channel_type": "channel"}, reply_to_mentions_only=False) is False

    def test_app_mention_dm_still_works(self):
        assert should_respond({"type": "app_mention", "channel_type": "im"}, reply_to_mentions_only=False) is True


class TestExtractEventContext:
    def test_prefers_thread_ts(self):
        ctx = extract_event_context({"text": "hi", "channel": "C1", "user": "U1", "ts": "111", "thread_ts": "222"})
        assert ctx["thread_id"] == "222"

    def test_falls_back_to_ts(self):
        ctx = extract_event_context({"text": "hi", "channel": "C1", "user": "U1", "ts": "111"})
        assert ctx["thread_id"] == "111"


class TestDownloadEventFilesAsync:
    @pytest.mark.asyncio
    async def test_video_routing(self):
        mock_response = Mock(content=b"video-data", status_code=200)
        mock_response.raise_for_status = Mock()
        event = {
            "files": [
                {"id": "F1", "name": "clip.mp4", "mimetype": "video/mp4", "url_private": "https://files.slack.com/F1"}
            ]
        }
        with patch("agno.os.interfaces.slack.helpers.httpx.AsyncClient") as mock_httpx:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_httpx.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_httpx.return_value.__aexit__ = AsyncMock(return_value=False)
            files, images, videos, audio, skipped = await download_event_files_async("xoxb-token", event, 1_073_741_824)
        assert len(videos) == 1
        assert len(files) == 0 and len(images) == 0
        assert len(skipped) == 0

    @pytest.mark.asyncio
    async def test_prefers_url_private_download(self):
        mock_response = Mock(content=b"%PDF-data", status_code=200)
        mock_response.raise_for_status = Mock()
        event = {
            "files": [
                {
                    "id": "F1",
                    "name": "apples.pdf",
                    "mimetype": "application/pdf",
                    "url_private": "https://files.slack.com/F1",
                    "url_private_download": "https://files.slack.com/F1/download",
                }
            ]
        }
        with patch("agno.os.interfaces.slack.helpers.httpx.AsyncClient") as mock_httpx:
            mock_client = AsyncMock()
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_httpx.return_value.__aenter__ = AsyncMock(return_value=mock_client)
            mock_httpx.return_value.__aexit__ = AsyncMock(return_value=False)
            files, images, videos, audio, skipped = await download_event_files_async("xoxb-token", event, 1_073_741_824)
        assert mock_client.get.call_args.args[0] == "https://files.slack.com/F1/download"
        assert len(files) == 1

    @pytest.mark.asyncio
    async def test_file_over_max_size_skipped(self):
        event = {
            "files": [
                {
                    "id": "F1",
                    "name": "huge.zip",
                    "mimetype": "application/zip",
                    "size": 50_000_000,
                    "url_private": "https://files.slack.com/F1",
                },
            ]
        }
        files, images, videos, audio, skipped = await download_event_files_async("xoxb-token", event, 25 * 1024 * 1024)
        assert len(skipped) == 1
        assert "huge.zip" in skipped[0]


class TestSendSlackMessageAsync:
    @pytest.mark.asyncio
    async def test_empty_skipped(self):
        client = AsyncMock()
        await send_slack_message_async(client, "C1", "ts1", "")
        client.chat_postMessage.assert_not_called()

    @pytest.mark.asyncio
    async def test_normal_send(self):
        client = AsyncMock()
        await send_slack_message_async(client, "C1", "ts1", "hello world")
        client.chat_postMessage.assert_called_once_with(
            channel="C1", text="hello world", thread_ts="ts1", unfurl_links=True, unfurl_media=True, mrkdwn=True
        )

    @pytest.mark.asyncio
    async def test_default_send_has_no_plaintext_kwargs(self):
        # Control: defaults keep Slack's markdown delivery, so parse/link_names stay unset
        client = AsyncMock()
        await send_slack_message_async(client, "C1", "ts1", "hello world")
        kwargs = client.chat_postMessage.call_args.kwargs
        assert "parse" not in kwargs
        assert "link_names" not in kwargs

    @pytest.mark.asyncio
    async def test_explicit_false_flags_forwarded(self):
        client = AsyncMock()
        await send_slack_message_async(
            client, "C1", "ts1", "hello", unfurl_links=False, unfurl_media=False, mrkdwn=False
        )
        kwargs = client.chat_postMessage.call_args.kwargs
        assert kwargs["unfurl_links"] is False
        assert kwargs["unfurl_media"] is False
        assert kwargs["mrkdwn"] is False

    @pytest.mark.asyncio
    async def test_mrkdwn_false_derives_plaintext_kwargs(self):
        # mrkdwn=False implies parse="none" and link_names=False so bare URLs and
        # pre-encoded mentions are not auto-linked
        client = AsyncMock()
        await send_slack_message_async(client, "C1", "ts1", "hello <!channel>", mrkdwn=False)
        kwargs = client.chat_postMessage.call_args.kwargs
        assert kwargs["parse"] == "none"
        assert kwargs["link_names"] is False

    @pytest.mark.asyncio
    async def test_long_message_batching(self):
        client = AsyncMock()
        await send_slack_message_async(client, "C1", "ts1", "x" * 50000)
        assert client.chat_postMessage.call_count == 2

    @pytest.mark.asyncio
    async def test_batch_path_forwards_flags(self):
        client = AsyncMock()
        await send_slack_message_async(
            client, "C1", "ts1", "x" * 50000, unfurl_links=False, unfurl_media=False, mrkdwn=False
        )
        assert client.chat_postMessage.call_count == 2
        for call in client.chat_postMessage.call_args_list:
            assert call.kwargs["unfurl_links"] is False
            assert call.kwargs["unfurl_media"] is False
            assert call.kwargs["mrkdwn"] is False
            assert call.kwargs["parse"] == "none"
            assert call.kwargs["link_names"] is False


class TestStopStreams:
    @pytest.mark.asyncio
    async def test_refused_chunks_fall_back_to_a_bare_stop(self):
        client = AsyncMock()
        client.chat_stopStream = AsyncMock(side_effect=[RuntimeError("invalid_chunks"), {"ok": True}])
        card = {"type": "task_card", "task_id": "tc1", "title": "lookup", "status": "in_progress"}
        await stop_streams(client, "C123", [{"ts": "100.2", "blocks": [card]}], "continued below")
        assert [call.kwargs["chunks"] for call in client.chat_stopStream.call_args_list] == [
            [{"type": "task_update", "id": "tc1", "title": "lookup: continued below", "status": "complete"}],
            None,
        ]

    @pytest.mark.asyncio
    async def test_open_tasks_of_a_plan_close_as_complete(self):
        client = AsyncMock()
        # In plan mode the cards are the tasks of one plan block
        tasks = [
            {"task_id": "tc1", "title": "lookup", "status": "in_progress"},
            {"task_id": "tc2", "title": "search", "status": "complete"},
        ]
        await stop_streams(client, "C123", [{"ts": "100.2", "blocks": [{"type": "plan", "tasks": tasks}]}], "stopped")
        assert client.chat_stopStream.call_args.kwargs["chunks"] == [
            {"type": "task_update", "id": "tc1", "title": "lookup: stopped", "status": "complete"}
        ]


class TestUploadResponseMediaAsync:
    @pytest.mark.asyncio
    async def test_all_types_uploaded(self):
        client = AsyncMock()
        response = Mock(
            images=[Mock(get_content_bytes=Mock(return_value=b"img"), filename="photo.png")],
            files=[Mock(get_content_bytes=Mock(return_value=b"file"), filename="doc.pdf")],
            videos=[Mock(get_content_bytes=Mock(return_value=b"vid"), filename=None)],
            audio=[Mock(get_content_bytes=Mock(return_value=b"aud"), filename=None)],
        )
        await upload_response_media_async(client, response, "C1", "ts1")
        assert client.files_upload_v2.call_count == 4

    @pytest.mark.asyncio
    async def test_audio_without_filename_is_named_after_its_format(self):
        client = AsyncMock()
        wav = b"RIFF" + b"\x00" * 40
        response = Mock(
            images=None,
            files=None,
            videos=None,
            audio=[Audio(content=wav, format="wav", mime_type="audio/wav")],
        )
        await upload_response_media_async(client, response, "C1", "ts1")

        client.files_upload_v2.assert_awaited_once_with(
            channel="C1", content=wav, filename="audio.wav", thread_ts="ts1"
        )

    @pytest.mark.asyncio
    async def test_audio_without_format_is_named_after_its_mime_type(self):
        client = AsyncMock()
        wav = b"RIFF" + b"\x00" * 40
        response = Mock(images=None, files=None, videos=None, audio=[Audio(content=wav, mime_type="audio/wav")])
        await upload_response_media_async(client, response, "C1", "ts1")

        client.files_upload_v2.assert_awaited_once_with(
            channel="C1", content=wav, filename="audio.wav", thread_ts="ts1"
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "mime, filename",
        [
            ("audio/wav; codecs=1", "audio.wav"),
            ("audio/mpeg; codecs=mp3", "audio.mp3"),
            ("audio/x-wav", "audio.wav"),
            ("audio/wave; codecs=1", "audio.wav"),
            ("audio/mp3", "audio.mp3"),
            ("audio/ogg", "audio.ogg"),
        ],
    )
    async def test_audio_mime_parameters_are_not_part_of_filename(self, mime, filename):
        client = AsyncMock()
        response = Mock(images=None, files=None, videos=None, audio=[Audio(content=b"audio", mime_type=mime)])
        await upload_response_media_async(client, response, "C1", "ts1")
        assert client.files_upload_v2.await_args.kwargs["filename"] == filename

    @pytest.mark.asyncio
    async def test_mpeg_audio_is_named_as_mp3(self):
        client = AsyncMock()
        response = Mock(images=None, files=None, videos=None, audio=[Audio(content=b"mp3", mime_type="audio/mpeg")])
        await upload_response_media_async(client, response, "C1", "ts1")
        assert client.files_upload_v2.await_args.kwargs["filename"] == "audio.mp3"

    @pytest.mark.asyncio
    async def test_audio_fallback_is_independent_for_each_item(self):
        client = AsyncMock()
        response = Mock(
            images=None,
            files=None,
            videos=None,
            audio=[Audio(content=b"wav", format="wav"), Audio(content=b"unknown"), Audio(content=b"mp3", format="mp3")],
        )
        await upload_response_media_async(client, response, "C1", "ts1")
        assert [call.kwargs["filename"] for call in client.files_upload_v2.await_args_list] == [
            "audio.wav",
            "audio.mp3",
            "audio.mp3",
        ]

    @pytest.mark.asyncio
    async def test_exception_continues(self):
        client = AsyncMock()
        client.files_upload_v2 = AsyncMock(side_effect=RuntimeError("upload failed"))
        response = Mock(
            images=[Mock(get_content_bytes=Mock(return_value=b"img"), filename="photo.png")],
            files=[Mock(get_content_bytes=Mock(return_value=b"file"), filename="doc.pdf")],
            videos=None,
            audio=None,
        )
        with patch("agno.os.interfaces.slack.helpers.log_error"):
            await upload_response_media_async(client, response, "C1", "ts1")


# -- StreamState --


class TestStreamState:
    def test_track_complete_lifecycle(self):
        state = StreamState()
        state.track_task("tool_1", "Running search")
        assert state.task_cards["tool_1"].status == "in_progress"

        state.complete_task("tool_1")
        assert state.task_cards["tool_1"].status == "complete"

        state.complete_task("nonexistent")
        assert len(state.task_cards) == 1

    def test_resolve_all_pending_skips_finished(self):
        state = StreamState()
        state.track_task("t1", "Task 1")
        state.complete_task("t1")
        state.track_task("t2", "Task 2")
        state.track_task("t3", "Task 3")
        state.error_task("t3")

        chunks = state.resolve_all_pending()
        assert len(chunks) == 1
        assert chunks[0]["id"] == "t2"
        assert state.task_cards["t1"].status == "complete"
        assert state.task_cards["t2"].status == "complete"
        assert state.task_cards["t3"].status == "error"

    def test_collect_media_deduplicates(self):
        state = StreamState()
        chunk = Mock(images=["img1", "img1"], videos=["vid1"], audio=[], files=[])
        state.collect_media(chunk)
        state.collect_media(chunk)
        assert state.images == ["img1"]
        assert state.videos == ["vid1"]

    def test_collect_media_tolerates_none(self):
        state = StreamState()
        chunk = Mock(images=None, videos=None, audio=None, files=None)
        state.collect_media(chunk)
        assert state.images == []


# -- resolve_slack_user --


class TestResolveSlackUser:
    @pytest.mark.asyncio
    async def test_returns_email_and_display_name(self):
        client = AsyncMock()
        client.users_info = AsyncMock(
            return_value={
                "user": {
                    "name": "ashpreet",
                    "is_email_confirmed": True,
                    "profile": {
                        "email": "ashpreet@example.com",
                        "display_name": "Ashpreet",
                        "real_name": "Ashpreet Bhatia",
                    },
                }
            }
        )
        resolved_id, display_name = await resolve_slack_user(client, "U123")
        assert resolved_id == "ashpreet@example.com"
        assert display_name == "Ashpreet"

    @pytest.mark.asyncio
    async def test_no_email_falls_back_to_slack_id(self):
        client = AsyncMock()
        client.users_info = AsyncMock(
            return_value={
                "user": {
                    "name": "bob",
                    "profile": {"display_name": "Bob", "real_name": "Bob Jones"},
                }
            }
        )
        resolved_id, display_name = await resolve_slack_user(client, "U456")
        assert resolved_id == "U456"
        assert display_name == "Bob"

    @pytest.mark.asyncio
    async def test_display_name_fallback_to_real_name(self):
        client = AsyncMock()
        client.users_info = AsyncMock(
            return_value={
                "user": {
                    "name": "charlie",
                    "is_email_confirmed": True,
                    "profile": {"email": "charlie@co.com", "display_name": "", "real_name": "Charlie Brown"},
                }
            }
        )
        resolved_id, display_name = await resolve_slack_user(client, "U789")
        assert resolved_id == "charlie@co.com"
        assert display_name == "Charlie Brown"

    @pytest.mark.asyncio
    async def test_display_name_fallback_to_username(self):
        client = AsyncMock()
        client.users_info = AsyncMock(
            return_value={
                "user": {
                    "name": "dave",
                    "is_email_confirmed": True,
                    "profile": {"email": "dave@co.com", "display_name": "", "real_name": ""},
                }
            }
        )
        resolved_id, display_name = await resolve_slack_user(client, "U101")
        assert resolved_id == "dave@co.com"
        assert display_name == "dave"

    @pytest.mark.asyncio
    async def test_api_error_falls_back_gracefully(self):
        client = AsyncMock()
        client.users_info = AsyncMock(side_effect=RuntimeError("Slack API error"))
        resolved_id, display_name = await resolve_slack_user(client, "UFAIL")
        assert resolved_id == "UFAIL"
        assert display_name is None


# -- resolve_bot_name --


class TestBotNameResolver:
    @pytest.mark.asyncio
    async def test_resolves_bot_display_name(self):
        resolver = BotNameResolver()
        client = AsyncMock()
        client.users_info = AsyncMock(
            return_value={"user": {"name": "scout_bot", "profile": {"display_name": "Scout", "real_name": "Scout Bot"}}}
        )
        name = await resolver.resolve(client, "UBOT123")
        assert name == "Scout"

    @pytest.mark.asyncio
    async def test_falls_back_to_real_name(self):
        resolver = BotNameResolver()
        client = AsyncMock()
        client.users_info = AsyncMock(
            return_value={"user": {"name": "scout_bot", "profile": {"display_name": "", "real_name": "Scout Bot"}}}
        )
        name = await resolver.resolve(client, "UBOT456")
        assert name == "Scout Bot"

    @pytest.mark.asyncio
    async def test_falls_back_to_username(self):
        resolver = BotNameResolver()
        client = AsyncMock()
        client.users_info = AsyncMock(return_value={"user": {"name": "scout_bot", "profile": {}}})
        name = await resolver.resolve(client, "UBOT789")
        assert name == "scout_bot"

    @pytest.mark.asyncio
    async def test_caches_result(self):
        resolver = BotNameResolver()
        client = AsyncMock()
        client.users_info = AsyncMock(return_value={"user": {"profile": {"display_name": "Scout"}}})
        await resolver.resolve(client, "UCACHED")
        await resolver.resolve(client, "UCACHED")
        assert client.users_info.call_count == 1

    @pytest.mark.asyncio
    async def test_api_error_returns_none(self):
        resolver = BotNameResolver()
        client = AsyncMock()
        client.users_info = AsyncMock(side_effect=RuntimeError("API error"))
        name = await resolver.resolve(client, "UFAIL")
        assert name is None

    @pytest.mark.asyncio
    async def test_api_error_not_cached(self):
        resolver = BotNameResolver()
        client = AsyncMock()
        client.users_info = AsyncMock(side_effect=RuntimeError("API error"))
        await resolver.resolve(client, "UFAIL")
        # Fix the client for the retry
        client.users_info = AsyncMock(return_value={"user": {"profile": {"display_name": "Scout"}}})
        name = await resolver.resolve(client, "UFAIL")
        assert name == "Scout"


# -- strip_bot_mention --


class TestStripBotMention:
    def test_strips_bot_mention(self):
        result = strip_bot_mention("<@U0APCSS3MDH> hello world", "U0APCSS3MDH")
        assert result == "hello world"

    def test_preserves_other_user_mentions(self):
        result = strip_bot_mention("<@U0APCSS3MDH> hey <@U999OTHER> check this", "U0APCSS3MDH")
        assert result == "hey <@U999OTHER> check this"

    def test_no_mention(self):
        result = strip_bot_mention("just a plain message", "U0APCSS3MDH")
        assert result == "just a plain message"

    def test_empty_text(self):
        result = strip_bot_mention("", "U0APCSS3MDH")
        assert result == ""

    def test_none_bot_id(self):
        result = strip_bot_mention("<@U0APCSS3MDH> hello", None)
        assert result == "<@U0APCSS3MDH> hello"

    def test_mention_only(self):
        result = strip_bot_mention("<@U0APCSS3MDH>", "U0APCSS3MDH")
        assert result == ""

    def test_mention_in_middle(self):
        result = strip_bot_mention("hey <@U0APCSS3MDH> what's up", "U0APCSS3MDH")
        assert result == "hey what's up"

    def test_strips_opening_or_closing_mention_with_bot_name(self):
        result = strip_bot_mention("<@U0APCSS3MDH> create a project", "U0APCSS3MDH", "Scout")
        assert result == "create a project"
        result = strip_bot_mention("create a project for the invoice export <@U0APCSS3MDH>", "U0APCSS3MDH", "Scout")
        assert result == "create a project for the invoice export"
        result = strip_bot_mention("create a project for the invoice export <@U0APCSS3MDH>.", "U0APCSS3MDH", "Scout")
        assert result == "create a project for the invoice export."
        result = strip_bot_mention("<@U0APCSS3MDH>, create a project", "U0APCSS3MDH", "Scout")
        assert result == "create a project"
        result = strip_bot_mention("create a project, <@U0APCSS3MDH>", "U0APCSS3MDH", "Scout")
        assert result == "create a project"

    def test_backslash_in_bot_name_is_kept_as_written(self):
        result = strip_bot_mention("hey <@U0APCSS3MDH> add a task", "U0APCSS3MDH", r"Scout \1 \g<0>")
        assert result == r"hey Scout \1 \g<0> add a task"

    def test_replaces_mention_in_middle_with_bot_name(self):
        result = strip_bot_mention("hey <@U0APCSS3MDH> what's up", "U0APCSS3MDH", "Scout")
        assert result == "hey Scout what's up"

    def test_preserves_other_mentions_when_replacing_with_name(self):
        result = strip_bot_mention("hey <@U0APCSS3MDH> ask <@U999OTHER>", "U0APCSS3MDH", "Scout")
        assert result == "hey Scout ask <@U999OTHER>"

    def test_repeated_mention_only_with_bot_name(self):
        result = strip_bot_mention("<@U0APCSS3MDH> <@U0APCSS3MDH>", "U0APCSS3MDH", "Scout")
        assert result == "Scout"
        result = strip_bot_mention("<@U0APCSS3MDH>?", "U0APCSS3MDH", "Scout")
        assert result == "Scout?"

    def test_mention_only_with_bot_name(self):
        result = strip_bot_mention("<@U0APCSS3MDH>", "U0APCSS3MDH", "Scout")
        assert result == "Scout"


# -- resolve_session_id --


@pytest.mark.asyncio
async def test_resolve_session_id_returns_legacy_key_when_session_exists():
    entity = Mock()
    entity.aget_session = AsyncMock(return_value={"session_id": "agent-1:111.222"})

    key = await resolve_session_id(entity, "agent-1", "C123", "111.222")
    assert key == "agent-1:111.222"
    entity.aget_session.assert_awaited_once_with(session_id="agent-1:111.222")


@pytest.mark.asyncio
async def test_resolve_session_id_returns_new_key_when_no_legacy_session():
    entity = Mock()
    entity.aget_session = AsyncMock(return_value=None)

    key = await resolve_session_id(entity, "agent-1", "C123", "111.222")
    assert key == "agent-1:C123:111.222"


@pytest.mark.asyncio
async def test_resolve_session_id_returns_new_key_when_aget_session_raises():
    entity = Mock()
    entity.aget_session = AsyncMock(side_effect=Exception("DB error"))

    key = await resolve_session_id(entity, "agent-1", "C123", "111.222")
    assert key == "agent-1:C123:111.222"


@pytest.mark.asyncio
async def test_resolve_session_id_returns_new_key_for_remote_entities():
    entity = Mock(spec=[])

    key = await resolve_session_id(entity, "agent-1", "C123", "111.222")
    assert key == "agent-1:C123:111.222"


@pytest.mark.asyncio
async def test_resolve_session_id_returns_new_key_when_no_db_access():
    entity = Mock(spec=[])
    entity.db = None

    key = await resolve_session_id(entity, "agent-1", "C123", "111.222")
    assert key == "agent-1:C123:111.222"


@pytest.mark.asyncio
async def test_resolve_session_id_caches_the_probe_per_thread():
    entity = Mock()
    entity.aget_session = AsyncMock(return_value=None)
    cache = LookupCache()

    first = await resolve_session_id(entity, "agent-1", "C123", "111.222", cache)
    second = await resolve_session_id(entity, "agent-1", "C123", "111.222", cache)
    assert first == second == "agent-1:C123:111.222"
    entity.aget_session.assert_awaited_once()


@pytest.mark.asyncio
async def test_resolve_session_id_does_not_cache_a_failed_probe():
    entity = Mock()
    entity.aget_session = AsyncMock(side_effect=[Exception("DB error"), {"session_id": "agent-1:111.222"}])
    cache = LookupCache()

    assert await resolve_session_id(entity, "agent-1", "C123", "111.222", cache) == "agent-1:C123:111.222"
    assert await resolve_session_id(entity, "agent-1", "C123", "111.222", cache) == "agent-1:111.222"


# -- LookupCache --


class TestLookupCache:
    @pytest.mark.asyncio
    async def test_channel_name_cached_until_ttl(self):
        from agno.os.interfaces.slack import helpers

        client = AsyncMock()
        client.conversations_info = AsyncMock(return_value={"channel": {"name": "general"}})
        fake_time = Mock()
        fake_time.monotonic.return_value = 1000.0
        with patch.object(helpers, "time", fake_time):
            cache = LookupCache()
            assert await cache.channel_name(client, "C1") == "general"
            assert await cache.channel_name(client, "C1") == "general"
            assert client.conversations_info.await_count == 1
            fake_time.monotonic.return_value = 1000.0 + LookupCache.LOOKUP_TTL_SECONDS + 1
            await cache.channel_name(client, "C1")
            assert client.conversations_info.await_count == 2

    @pytest.mark.asyncio
    async def test_failed_user_lookup_not_cached(self):
        client = AsyncMock()
        client.users_info = AsyncMock(
            side_effect=[
                Exception("ratelimited"),
                {"user": {"is_email_confirmed": True, "profile": {"email": "a@b.c"}}},
            ]
        )
        cache = LookupCache()
        with patch("agno.os.interfaces.slack.helpers.log_warning"):
            assert await cache.user_identity(client, "U1") == ("U1", None)
        assert await cache.user_identity(client, "U1") == ("a@b.c", None)
        assert await cache.user_identity(client, "U1") == ("a@b.c", None)
        assert client.users_info.await_count == 2


# -- EventDeduplicator --


class TestEventDeduplicator:
    def test_seen_set_is_bounded(self):
        with patch.object(EventDeduplicator, "DEDUP_MAX_ENTRIES", 3):
            dedupe = EventDeduplicator()
            assert [dedupe.is_duplicate(i) for i in ("a", "b", "c")] == [False, False, False]
            # Past the cap: the oldest id is evicted without error
            assert dedupe.is_duplicate("d") is False
            # Recent ids still dedupe
            assert dedupe.is_duplicate("d") is True
            assert dedupe.is_duplicate("b") is True
            # The evicted id is forgotten early: a late retry of it would run again (documented trade-off)
            assert dedupe.is_duplicate("a") is False

    def test_seen_ids_expire_after_ttl(self):
        from agno.os.interfaces.slack import helpers

        fake_time = Mock()
        fake_time.monotonic.return_value = 1000.0
        with patch.object(helpers, "time", fake_time):
            dedupe = EventDeduplicator()
            # Slack's last retry is at +5 min; the window must outlive it
            assert dedupe.DEDUP_TTL_SECONDS >= 5 * 60
            assert dedupe.is_duplicate("e") is False
            fake_time.monotonic.return_value = 1000.0 + 5 * 60
            assert dedupe.is_duplicate("e") is True
            fake_time.monotonic.return_value = 1000.0 + dedupe.DEDUP_TTL_SECONDS + 1
            assert dedupe.is_duplicate("e") is False


# -- Downloads and uploads --


def _httpx_client_mock(response):
    client = AsyncMock()
    client.get = AsyncMock(return_value=response)
    return client


@pytest.mark.asyncio
async def test_download_uses_ssl_context_and_tolerates_null_size():
    import ssl as ssl_module

    ssl_context = ssl_module.create_default_context()
    response = Mock(content=b"data")
    response.raise_for_status = Mock()
    event = {
        "files": [
            {
                "id": "F1",
                "name": "a.txt",
                "mimetype": "text/plain",
                "size": None,
                "url_private": "https://files.slack.com/F1",
            }
        ]
    }
    with patch("agno.os.interfaces.slack.helpers.httpx.AsyncClient") as mock_httpx:
        mock_httpx.return_value.__aenter__ = AsyncMock(return_value=_httpx_client_mock(response))
        mock_httpx.return_value.__aexit__ = AsyncMock(return_value=False)
        files, _, _, _, skipped = await download_event_files_async("xoxb", event, 1024, ssl_context)
    assert mock_httpx.call_args.kwargs["verify"] is ssl_context
    assert len(files) == 1 and skipped == []


@pytest.mark.asyncio
async def test_media_fetch_failure_skips_only_that_item():
    client = AsyncMock()
    broken = Mock(get_content_bytes=Mock(side_effect=RuntimeError("fetch failed")), filename="a.png")
    good = Mock(get_content_bytes=Mock(return_value=b"img"), filename="b.png")
    response = Mock(images=[broken, good], files=None, videos=None, audio=None)
    with patch("agno.os.interfaces.slack.helpers.log_error"):
        await upload_response_media_async(client, response, "C1", "ts1")
    client.files_upload_v2.assert_awaited_once()
    assert client.files_upload_v2.call_args.kwargs["filename"] == "b.png"


def test_build_run_metadata_keeps_action_token():
    metadata = build_run_metadata("Ann", "ann@x.io", {"action_token": "tok"})
    assert metadata == {"user_name": "Ann", "user_id": "ann@x.io", "action_token": "tok"}


def test_run_error_reply_maps_input_errors():
    from agno.exceptions import InputCheckError, UnsupportedMediaError

    assert run_error_reply(UnsupportedMediaError("x"), "fallback", "files") == "files"
    assert run_error_reply(InputCheckError("say less"), "fallback", "files") == "say less"
    assert run_error_reply(RuntimeError("boom"), "fallback", "files") == "fallback"


@pytest.mark.asyncio
async def test_post_ephemeral_shows_the_text_only_when_slack_refuses_the_layout():
    for failure, posted in [(slack_error("invalid_blocks"), True), (slack_error("channel_not_found"), False)]:
        client = AsyncMock()
        client.chat_postEphemeral.side_effect = [failure, {"ok": True}]
        assert await post_ephemeral(client, "C1", "U1", "Already submitted.") is posted
        calls = client.chat_postEphemeral.await_args_list
        assert "blocks" in calls[0].kwargs
        # Only a refused layout is posted again, as the plain text
        assert [("blocks" in call.kwargs) for call in calls[1:]] == ([False] if posted else [])


@pytest.mark.asyncio
async def test_post_ephemeral_shows_a_labelled_mention_as_the_user():
    client = AsyncMock()
    await post_ephemeral(client, "C1", "U2", "Only <@U1|alice> can stop this.")
    section = client.chat_postEphemeral.await_args.kwargs["blocks"][0]["elements"][0]
    assert {"type": "user", "user_id": "U1"} in section["elements"]
