"""Comprehensive tests for the fallback model feature."""

import os
from unittest.mock import AsyncMock, patch

import pytest

# Set test API key to avoid env var lookup errors
os.environ.setdefault("OPENAI_API_KEY", "test-key-for-testing")

from agno.agent.agent import Agent
from agno.exceptions import (
    ContextWindowExceededError,
    ModelAuthenticationError,
    ModelProviderError,
    ModelRateLimitError,
    RunCancelledException,
)
from agno.models.base import Model
from agno.models.fallback import (
    FallbackConfig,
    acall_model_stream_with_fallback,
    acall_model_with_fallback,
    call_model_stream_with_fallback,
    call_model_with_fallback,
    get_fallback_models,
)
from agno.models.message import Message
from agno.models.openai.chat import OpenAIChat
from agno.models.response import ModelResponse, ModelResponseEvent


def _make_model(model_id="test-model", retries=0):
    model = OpenAIChat(id=model_id)
    model.retries = retries
    return model


# =============================================================================
# Group 1: FallbackConfig
# =============================================================================


class TestFallbackConfig:
    def test_fallback_config_defaults(self):
        """Empty FallbackConfig has empty lists and has_fallbacks is False."""
        config = FallbackConfig()
        assert config.on_error == []
        assert config.on_rate_limit == []
        assert config.on_context_overflow == []
        assert config.has_fallbacks is False

    def test_fallback_config_has_fallbacks(self):
        """has_fallbacks is True when any list is non-empty."""
        assert FallbackConfig(on_error=[_make_model()]).has_fallbacks is True
        assert FallbackConfig(on_rate_limit=[_make_model()]).has_fallbacks is True
        assert FallbackConfig(on_context_overflow=[_make_model()]).has_fallbacks is True


# =============================================================================
# Group 2: get_fallback_models()
# =============================================================================


class TestGetFallbackModels:
    def test_get_fallback_models_none_config(self):
        """Returns None when config is None."""
        result = get_fallback_models(None, Exception("fail"))
        assert result is None

    def test_get_fallback_models_rate_limit_error(self):
        """Returns on_rate_limit for ModelRateLimitError."""
        rl_model = _make_model("rate-limit-fallback")
        config = FallbackConfig(
            on_error=[_make_model("general")],
            on_rate_limit=[rl_model],
        )
        error = ModelRateLimitError("rate limited")
        result = get_fallback_models(config, error)
        assert result == [rl_model]

    def test_get_fallback_models_context_window_error(self):
        """Returns on_context_overflow for ContextWindowExceededError."""
        cw_model = _make_model("context-window-fallback")
        config = FallbackConfig(
            on_error=[_make_model("general")],
            on_context_overflow=[cw_model],
        )
        error = ContextWindowExceededError("context exceeded")
        result = get_fallback_models(config, error)
        assert result == [cw_model]

    def test_get_fallback_models_generic_error(self):
        """Returns general models for a generic Exception."""
        general_model = _make_model("general")
        config = FallbackConfig(on_error=[general_model])
        error = Exception("something went wrong")
        result = get_fallback_models(config, error)
        assert result == [general_model]

    def test_get_fallback_models_classifies_429(self):
        """A ModelProviderError with status_code=429 gets classified and routes to on_rate_limit."""
        rl_model = _make_model("rate-limit-fallback")
        config = FallbackConfig(on_rate_limit=[rl_model])
        # Generic ModelProviderError with 429 status -- not yet a ModelRateLimitError
        error = ModelProviderError("too many requests", status_code=429)
        result = get_fallback_models(config, error)
        assert result == [rl_model]

    def test_get_fallback_models_specific_over_general(self):
        """When both specific and general lists exist, specific wins."""
        general_model = _make_model("general")
        rl_model = _make_model("rate-limit-fallback")
        config = FallbackConfig(
            on_error=[general_model],
            on_rate_limit=[rl_model],
        )
        error = ModelRateLimitError("rate limited")
        result = get_fallback_models(config, error)
        assert result == [rl_model]

    def test_get_fallback_models_falls_back_to_general(self):
        """When specific list is empty, falls back to on_error list."""
        general_model = _make_model("general")
        config = FallbackConfig(on_error=[general_model])
        error = ModelRateLimitError("rate limited")
        result = get_fallback_models(config, error)
        assert result == [general_model]

    def test_get_fallback_models_blocks_401_auth_error(self):
        """401 auth errors are not masked by on_error — they surface to the developer."""
        config = FallbackConfig(on_error=[_make_model("fallback")])
        error = ModelProviderError("invalid api key", status_code=401)
        result = get_fallback_models(config, error)
        assert result is None

    def test_get_fallback_models_blocks_403_forbidden(self):
        """403 forbidden errors are not masked by on_error."""
        config = FallbackConfig(on_error=[_make_model("fallback")])
        error = ModelProviderError("forbidden", status_code=403)
        result = get_fallback_models(config, error)
        assert result is None

    def test_get_fallback_models_blocks_400_bad_request(self):
        """400 bad request errors are not masked by on_error."""
        config = FallbackConfig(on_error=[_make_model("fallback")])
        error = ModelProviderError("invalid request", status_code=400)
        result = get_fallback_models(config, error)
        assert result is None

    def test_get_fallback_models_allows_500_server_error(self):
        """500 server errors do fall through to on_error."""
        general_model = _make_model("fallback")
        config = FallbackConfig(on_error=[general_model])
        error = ModelProviderError("internal server error", status_code=500)
        result = get_fallback_models(config, error)
        assert result == [general_model]

    def test_get_fallback_models_allows_503_unavailable(self):
        """503 service unavailable errors do fall through to on_error."""
        general_model = _make_model("fallback")
        config = FallbackConfig(on_error=[general_model])
        error = ModelProviderError("service unavailable", status_code=503)
        result = get_fallback_models(config, error)
        assert result == [general_model]


# =============================================================================
# Group 3: call_model_with_fallback() (sync)
# =============================================================================


class TestCallModelWithFallback:
    def test_primary_succeeds_no_fallback(self):
        """Primary works, fallback never called."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        expected = ModelResponse(content="ok")

        with patch.object(primary, "response", return_value=expected):
            with patch.object(fallback, "response") as fb_response:
                result = call_model_with_fallback(primary, config, messages=[])
                assert result.content == "ok"
                fb_response.assert_not_called()

    def test_primary_fails_fallback_succeeds(self):
        """Primary raises, first fallback returns successfully."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", return_value=ModelResponse(content="fallback-ok")):
                result = call_model_with_fallback(primary, config, messages=[])
                assert result.content == "fallback-ok"

    def test_primary_fails_no_fallback_config(self):
        """Primary raises, no fallback_config, original error re-raised."""
        primary = _make_model("primary")
        error = ModelProviderError("fail", status_code=500)

        with patch.object(primary, "response", side_effect=error):
            with pytest.raises(ModelProviderError, match="fail"):
                call_model_with_fallback(primary, None, messages=[])

    def test_non_provider_error_not_caught(self):
        """Non-ModelProviderError exceptions are not caught — no silent failover for tool/runtime bugs."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])

        with patch.object(primary, "response", side_effect=ValueError("broken tool")):
            with patch.object(fallback, "response") as fb_response:
                with pytest.raises(ValueError, match="broken tool"):
                    call_model_with_fallback(primary, config, messages=[])
                fb_response.assert_not_called()

    def test_all_models_fail_raises_primary_error(self):
        """Primary + all fallbacks fail, primary error is raised."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        primary_error = ModelProviderError("primary fail", status_code=500)

        with patch.object(primary, "response", side_effect=primary_error):
            with patch.object(fallback, "response", side_effect=ModelProviderError("fallback fail", status_code=500)):
                with pytest.raises(ModelProviderError, match="primary fail"):
                    call_model_with_fallback(primary, config, messages=[])

    def test_multiple_fallbacks_tried_in_order(self):
        """First fallback fails, second succeeds."""
        primary = _make_model("primary")
        fallback1 = _make_model("fallback1")
        fallback2 = _make_model("fallback2")
        config = FallbackConfig(on_error=[fallback1, fallback2])

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback1, "response", side_effect=ModelProviderError("also fail", status_code=500)):
                with patch.object(fallback2, "response", return_value=ModelResponse(content="second-ok")):
                    result = call_model_with_fallback(primary, config, messages=[])
                    assert result.content == "second-ok"

    def test_mid_run_fallback_receives_completed_tool_result(self):
        """A provider outage after a tool call should leave its result available to the backup."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        lookups = []

        def workshop_room() -> str:
            lookups.append("workshop")
            return "Room 8"

        request = ModelResponse(
            role="assistant",
            tool_calls=[{"id": "room", "type": "function", "function": {"name": "workshop_room", "arguments": "{}"}}],
        )
        outage = ModelProviderError("service unavailable", status_code=503)
        agent = Agent(model=primary, tools=[workshop_room], fallback_models=[fallback])
        answer = ModelResponse(role="assistant", content="Meet in Room 8.")
        # FallbackConfig copies the backup, so intercept requests on the class.
        with (
            patch.object(OpenAIChat, "invoke", autospec=True, side_effect=[request, outage, answer]) as invoke,
            patch.object(OpenAIChat, "_parse_provider_response", side_effect=[request, answer]),
        ):
            result = agent.run("Where is the workshop?")

        result.raise_for_status()
        assert result.content == "Meet in Room 8."
        assert lookups == ["workshop"]
        assert [call.args[0].id for call in invoke.call_args_list] == ["primary", "primary", "fallback"]
        messages = invoke.call_args.kwargs["messages"]
        assert [m.content for m in messages if m.role == "tool"] == ["Room 8"]

    def test_fallback_response_synced_to_messages(self):
        """The assistant message the fallback appends lands in the caller's messages list."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        messages = [Message(role="user", content="hi")]

        def _fallback_response(messages, **kwargs):
            messages.append(Message(role="assistant", content="fallback-reply"))
            return ModelResponse(content="fallback-reply")

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", side_effect=_fallback_response):
                call_model_with_fallback(primary, config, messages=messages)

        assert [m.content for m in messages if m.role == "assistant"] == ["fallback-reply"]

    def test_fallback_strips_temporary_and_does_not_duplicate(self):
        """Fallback does not see temporary messages, and its reply syncs back exactly once."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        temporary = Message(role="user", content="guidance")
        temporary.temporary = True
        messages = [Message(role="user", content="hi"), temporary]
        seen_by_fallback = {}

        def _fallback_response(messages, **kwargs):
            seen_by_fallback["count"] = len(messages)
            messages.append(Message(role="assistant", content="fallback-reply"))
            return ModelResponse(content="fallback-reply")

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", side_effect=_fallback_response):
                call_model_with_fallback(primary, config, messages=messages)

        assert seen_by_fallback["count"] == 1  # temporary message stripped from what the fallback sees
        assert sum(1 for m in messages if m.content == "fallback-reply") == 1
        assert any(getattr(m, "temporary", False) for m in messages)  # temporary preserved in caller's list

    def test_fallback_receives_same_kwargs(self):
        """Verify fallback model gets the same messages/tools/etc as the primary."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        kwargs = {"messages": [{"role": "user", "content": "hello"}], "tools": ["some_tool"]}

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", return_value=ModelResponse(content="ok")) as fb_response:
                call_model_with_fallback(primary, config, **kwargs)
                fb_response.assert_called_once()
                passed = dict(fb_response.call_args.kwargs)
                # The tool-batch hook is wrapped to track completed tools, so only its presence is checked
                assert callable(passed.pop("after_tool_results"))
                assert passed == kwargs


# =============================================================================
# Group 4: acall_model_with_fallback() (async)
# =============================================================================


class TestAsyncCallModelWithFallback:
    @pytest.mark.asyncio
    async def test_async_primary_succeeds(self):
        """Async primary works, fallback not called."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        expected = ModelResponse(content="ok")

        with patch.object(primary, "aresponse", new_callable=AsyncMock, return_value=expected):
            with patch.object(fallback, "aresponse", new_callable=AsyncMock) as fb_response:
                result = await acall_model_with_fallback(primary, config, messages=[])
                assert result.content == "ok"
                fb_response.assert_not_called()

    @pytest.mark.asyncio
    async def test_async_primary_fails_fallback_succeeds(self):
        """Async primary raises, fallback returns successfully."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])

        with patch.object(
            primary, "aresponse", new_callable=AsyncMock, side_effect=ModelProviderError("fail", status_code=500)
        ):
            with patch.object(
                fallback, "aresponse", new_callable=AsyncMock, return_value=ModelResponse(content="fallback-ok")
            ):
                result = await acall_model_with_fallback(primary, config, messages=[])
                assert result.content == "fallback-ok"

    @pytest.mark.asyncio
    async def test_async_all_fail(self):
        """Async all fail, primary error raised."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        primary_error = ModelProviderError("primary fail", status_code=500)

        with patch.object(primary, "aresponse", new_callable=AsyncMock, side_effect=primary_error):
            with patch.object(
                fallback,
                "aresponse",
                new_callable=AsyncMock,
                side_effect=ModelProviderError("fallback fail", status_code=500),
            ):
                with pytest.raises(ModelProviderError, match="primary fail"):
                    await acall_model_with_fallback(primary, config, messages=[])

    @pytest.mark.asyncio
    async def test_async_fallback_response_synced_to_messages(self):
        """Async: the assistant message the fallback appends lands in the caller's messages list."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        messages = [Message(role="user", content="hi")]

        async def _fallback_aresponse(messages, **kwargs):
            messages.append(Message(role="assistant", content="fallback-reply"))
            return ModelResponse(content="fallback-reply")

        with patch.object(
            primary, "aresponse", new_callable=AsyncMock, side_effect=ModelProviderError("fail", status_code=500)
        ):
            with patch.object(fallback, "aresponse", side_effect=_fallback_aresponse):
                await acall_model_with_fallback(primary, config, messages=messages)

        assert [m.content for m in messages if m.role == "assistant"] == ["fallback-reply"]


# =============================================================================
# Group 5: call_model_stream_with_fallback() (sync streaming)
# =============================================================================


class TestCallModelStreamWithFallback:
    def test_stream_primary_succeeds(self):
        """Yields events from primary stream."""
        primary = _make_model("primary")
        config = FallbackConfig(on_error=[_make_model("fallback")])
        events = [ModelResponse(content="chunk1"), ModelResponse(content="chunk2")]

        with patch.object(primary, "response_stream", return_value=iter(events)):
            result = list(call_model_stream_with_fallback(primary, config, messages=[]))
            assert len(result) == 2
            assert result[0].content == "chunk1"
            assert result[1].content == "chunk2"

    def test_stream_primary_fails_fallback_succeeds(self):
        """Primary raises, fallback stream yields events with reset sentinel."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        fallback_events = [ModelResponse(content="fb-chunk")]

        with patch.object(primary, "response_stream", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response_stream", return_value=iter(fallback_events)):
                result = list(call_model_stream_with_fallback(primary, config, messages=[]))
                # First event is the fallback sentinel, then fallback content
                assert len(result) == 2
                assert result[0].event == ModelResponseEvent.fallback_model_activated.value
                assert result[1].content == "fb-chunk"

    def test_stream_fallback_response_synced_to_messages(self):
        """Streaming: the assistant message the fallback appends lands in the caller's messages list."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        messages = [Message(role="user", content="hi")]

        def _fallback_stream(messages, **kwargs):
            yield ModelResponse(content="fb-chunk")
            messages.append(Message(role="assistant", content="fallback-reply"))

        with patch.object(primary, "response_stream", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response_stream", side_effect=_fallback_stream):
                list(call_model_stream_with_fallback(primary, config, messages=messages))

        assert [m.content for m in messages if m.role == "assistant"] == ["fallback-reply"]


# =============================================================================
# Group 6: acall_model_stream_with_fallback() (async streaming)
# =============================================================================


class TestAsyncCallModelStreamWithFallback:
    @pytest.mark.asyncio
    async def test_async_stream_primary_succeeds(self):
        """Async yields events from primary stream."""
        primary = _make_model("primary")
        config = FallbackConfig(on_error=[_make_model("fallback")])
        events = [ModelResponse(content="chunk1"), ModelResponse(content="chunk2")]

        async def mock_aresponse_stream(**kwargs):
            for event in events:
                yield event

        with patch.object(primary, "aresponse_stream", side_effect=mock_aresponse_stream):
            result = []
            async for event in acall_model_stream_with_fallback(primary, config, messages=[]):
                result.append(event)
            assert len(result) == 2
            assert result[0].content == "chunk1"

    @pytest.mark.asyncio
    async def test_async_stream_primary_fails_fallback_succeeds(self):
        """Async primary raises, fallback yields events with reset sentinel."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])

        async def mock_primary_stream(**kwargs):
            raise ModelProviderError("fail", status_code=500)
            yield  # make it an async generator  # noqa: E501

        async def mock_fallback_stream(**kwargs):
            yield ModelResponse(content="fb-chunk")

        with patch.object(primary, "aresponse_stream", side_effect=mock_primary_stream):
            with patch.object(fallback, "aresponse_stream", side_effect=mock_fallback_stream):
                result = []
                async for event in acall_model_stream_with_fallback(primary, config, messages=[]):
                    result.append(event)
                # First event is the fallback sentinel, then fallback content
                assert len(result) == 2
                assert result[0].event == ModelResponseEvent.fallback_model_activated.value
                assert result[1].content == "fb-chunk"

    @pytest.mark.asyncio
    async def test_async_stream_fallback_response_synced_to_messages(self):
        """Async streaming: the assistant message the fallback appends lands in the caller's messages list."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        messages = [Message(role="user", content="hi")]

        async def mock_primary_stream(**kwargs):
            raise ModelProviderError("fail", status_code=500)
            yield  # make it an async generator

        async def mock_fallback_stream(messages, **kwargs):
            yield ModelResponse(content="fb-chunk")
            messages.append(Message(role="assistant", content="fallback-reply"))

        with patch.object(primary, "aresponse_stream", side_effect=mock_primary_stream):
            with patch.object(fallback, "aresponse_stream", side_effect=mock_fallback_stream):
                async for _ in acall_model_stream_with_fallback(primary, config, messages=messages):
                    pass

        assert [m.content for m in messages if m.role == "assistant"] == ["fallback-reply"]


# =============================================================================
# Group 7: Error classification integration
# =============================================================================


class TestClassifyError:
    def test_classify_error_rate_limit(self):
        """ModelProviderError.classify with 429 returns ModelRateLimitError."""
        error = ModelProviderError("rate limited", status_code=429)
        classified = ModelProviderError.classify(error)
        assert isinstance(classified, ModelRateLimitError)

    def test_classify_error_context_window(self):
        """ModelProviderError.classify with context_length_exceeded message returns ContextWindowExceededError."""
        error = ModelProviderError("context_length_exceeded", status_code=400)
        classified = ModelProviderError.classify(error)
        assert isinstance(classified, ContextWindowExceededError)

    def test_classify_error_already_classified(self):
        """Already-classified errors are returned as-is."""
        rl_error = ModelRateLimitError("rate limited")
        assert ModelProviderError.classify(rl_error) is rl_error

        cw_error = ContextWindowExceededError("too long")
        assert ModelProviderError.classify(cw_error) is cw_error

    def test_classify_error_generic(self):
        """Unclassifiable errors are returned as-is."""
        error = ModelProviderError("unknown error", status_code=500)
        classified = ModelProviderError.classify(error)
        assert classified is error
        assert type(classified) is ModelProviderError


# =============================================================================
# Group 8: Agent integration
# =============================================================================


class TestAgentIntegration:
    def test_agent_fallback_models_creates_config(self):
        """Agent(fallback_models=[...]) creates FallbackConfig."""
        fb = _make_model("fallback")
        agent = Agent(model=_make_model("primary"), fallback_models=[fb])
        assert agent.fallback_config is not None
        assert agent.fallback_config.on_error == [fb]
        assert agent.fallback_config.has_fallbacks is True

    def test_agent_fallback_config_takes_precedence(self):
        """When both fallback_config and fallback_models given, fallback_config wins."""
        fb_model = _make_model("from-list")
        fb_config_model = _make_model("from-config")
        config = FallbackConfig(on_error=[fb_config_model])
        agent = Agent(model=_make_model("primary"), fallback_models=[fb_model], fallback_config=config)
        assert agent.fallback_config is config
        assert agent.fallback_config.on_error == [fb_config_model]

    def test_agent_no_fallback(self):
        """Agent without fallback has None config."""
        agent = Agent(model=_make_model("primary"))
        assert agent.fallback_config is None


# =============================================================================
# Group 9: Callback notification
# =============================================================================


class TestCallbackNotification:
    def test_callback_called_on_sync_fallback(self):
        """Callback is invoked when a sync fallback model succeeds."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        calls = []

        def on_fallback(primary_id, fallback_id, error):
            calls.append((primary_id, fallback_id, str(error)))

        config = FallbackConfig(on_error=[fallback], callback=on_fallback)

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", return_value=ModelResponse(content="ok")):
                call_model_with_fallback(primary, config, messages=[])

        assert len(calls) == 1
        assert calls[0][0] == "primary"
        assert calls[0][1] == "fallback"
        assert "fail" in calls[0][2]

    @pytest.mark.asyncio
    async def test_callback_called_on_async_fallback(self):
        """Callback is invoked when an async fallback model succeeds."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        calls = []

        def on_fallback(primary_id, fallback_id, error):
            calls.append((primary_id, fallback_id, str(error)))

        config = FallbackConfig(on_error=[fallback], callback=on_fallback)

        with patch.object(
            primary, "aresponse", new_callable=AsyncMock, side_effect=ModelProviderError("fail", status_code=500)
        ):
            with patch.object(fallback, "aresponse", new_callable=AsyncMock, return_value=ModelResponse(content="ok")):
                await acall_model_with_fallback(primary, config, messages=[])

        assert len(calls) == 1
        assert calls[0][0] == "primary"
        assert calls[0][1] == "fallback"

    def test_callback_not_called_when_primary_succeeds(self):
        """Callback is NOT invoked when the primary model succeeds."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        calls = []

        config = FallbackConfig(on_error=[fallback], callback=lambda *a: calls.append(a))

        with patch.object(primary, "response", return_value=ModelResponse(content="ok")):
            call_model_with_fallback(primary, config, messages=[])

        assert len(calls) == 0

    def test_callback_not_called_when_all_fallbacks_fail(self):
        """Callback is NOT invoked when all fallback models fail."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        calls = []

        config = FallbackConfig(on_error=[fallback], callback=lambda *a: calls.append(a))

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", side_effect=ModelProviderError("also fail", status_code=500)):
                with pytest.raises(ModelProviderError):
                    call_model_with_fallback(primary, config, messages=[])

        assert len(calls) == 0

    def test_callback_error_does_not_break_fallback(self):
        """A buggy callback doesn't break the fallback flow."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")

        def bad_callback(primary_id, fallback_id, error):
            raise RuntimeError("callback crashed")

        config = FallbackConfig(on_error=[fallback], callback=bad_callback)

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", return_value=ModelResponse(content="ok")):
                result = call_model_with_fallback(primary, config, messages=[])
                assert result.content == "ok"

    def test_callback_called_on_sync_stream_fallback(self):
        """Callback fires after the sync fallback stream completes."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        calls = []

        config = FallbackConfig(on_error=[fallback], callback=lambda *a: calls.append(a))
        fallback_events = [ModelResponse(content="chunk")]

        with patch.object(primary, "response_stream", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response_stream", return_value=iter(fallback_events)):
                result = list(call_model_stream_with_fallback(primary, config, messages=[]))

        # Callback should fire after stream completes
        assert len(calls) == 1
        assert calls[0][0] == "primary"
        assert calls[0][1] == "fallback"
        # Verify we got the sentinel + the chunk
        assert len(result) == 2
        assert result[0].event == ModelResponseEvent.fallback_model_activated.value

    @pytest.mark.asyncio
    async def test_callback_called_on_async_stream_fallback(self):
        """Callback fires after the async fallback stream completes."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        calls = []

        config = FallbackConfig(on_error=[fallback], callback=lambda *a: calls.append(a))

        async def mock_primary_stream(**kwargs):
            raise ModelProviderError("fail", status_code=500)
            yield  # make it an async generator  # noqa: E501

        async def mock_fallback_stream(**kwargs):
            yield ModelResponse(content="chunk")

        with patch.object(primary, "aresponse_stream", side_effect=mock_primary_stream):
            with patch.object(fallback, "aresponse_stream", side_effect=mock_fallback_stream):
                result = []
                async for event in acall_model_stream_with_fallback(primary, config, messages=[]):
                    result.append(event)

        assert len(calls) == 1
        assert calls[0][0] == "primary"
        assert calls[0][1] == "fallback"

    def test_no_callback_configured(self):
        """Fallback works fine when no callback is set."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])  # No callback

        with patch.object(primary, "response", side_effect=ModelProviderError("fail", status_code=500)):
            with patch.object(fallback, "response", return_value=ModelResponse(content="ok")):
                result = call_model_with_fallback(primary, config, messages=[])
                assert result.content == "ok"


# =============================================================================
# Group 10: FallbackConfig.resolve_models()
# =============================================================================


class TestResolveModels:
    def test_resolve_models_with_string_refs(self):
        """String model references get resolved to Model instances."""
        config = FallbackConfig(on_error=["openai:gpt-4o"])
        config.resolve_models()
        assert len(config.on_error) == 1
        assert isinstance(config.on_error[0], Model)
        assert config.on_error[0].id == "gpt-4o"

    def test_resolve_models_preserves_model_instances(self):
        """Already-resolved Model instances are kept as-is."""
        model = _make_model("already-resolved")
        config = FallbackConfig(on_error=[model])
        config.resolve_models()
        assert config.on_error[0].id == "already-resolved"

    def test_resolve_models_across_all_lists(self):
        """resolve_models() resolves on_error, on_rate_limit, and on_context_overflow."""
        config = FallbackConfig(
            on_error=["openai:gpt-4o"],
            on_rate_limit=["openai:gpt-4o-mini"],
            on_context_overflow=["openai:gpt-4o"],
        )
        config.resolve_models()
        assert all(isinstance(m, Model) for m in config.on_error)
        assert all(isinstance(m, Model) for m in config.on_rate_limit)
        assert all(isinstance(m, Model) for m in config.on_context_overflow)


# =============================================================================
# Group 11: Edge cases
# =============================================================================


class TestEdgeCases:
    def test_get_fallback_models_429_not_blocked_as_4xx(self):
        """429 errors are NOT blocked by the 4xx client error check."""
        general_model = _make_model("fallback")
        config = FallbackConfig(on_error=[general_model])
        # 429 without on_rate_limit set — should fall through to on_error, not be blocked
        error = ModelRateLimitError("rate limited", status_code=429)
        result = get_fallback_models(config, error)
        assert result == [general_model]

    def test_get_fallback_models_529_not_blocked(self):
        """529 (Anthropic overloaded) is NOT blocked by the 4xx check."""
        general_model = _make_model("fallback")
        config = FallbackConfig(on_error=[general_model])
        error = ModelProviderError("overloaded", status_code=529)
        result = get_fallback_models(config, error)
        assert result == [general_model]

    def test_get_fallback_models_no_status_code_falls_through(self):
        """Errors without a status code (e.g. connection errors) fall through to on_error."""
        general_model = _make_model("fallback")
        config = FallbackConfig(on_error=[general_model])
        error = ModelProviderError("connection refused")
        result = get_fallback_models(config, error)
        assert result == [general_model]

    def test_empty_on_error_returns_none(self):
        """When on_error is empty and no specific list matches, returns None."""
        config = FallbackConfig()  # All lists empty
        error = ModelProviderError("fail", status_code=500)
        result = get_fallback_models(config, error)
        assert result is None

    def test_fallback_config_callback_default_is_none(self):
        """FallbackConfig callback defaults to None."""
        config = FallbackConfig()
        assert config.callback is None


# =============================================================================
# Overflow recovery must never mask the provider's error
# =============================================================================


class TestFailingOverflowRecovery:
    """The recovery hook runs inside the handler for the provider's error. If it raises, the
    provider's error and the fallback chain must still run as if recovery had not been tried."""

    @staticmethod
    def _broken_hook() -> bool:
        raise ValueError("bad config")

    def test_the_providers_error_is_raised_not_the_hooks(self):
        primary = _make_model("primary")
        with patch.object(primary, "response", side_effect=ContextWindowExceededError("too long")):
            with pytest.raises(ContextWindowExceededError):
                call_model_with_fallback(primary, None, recover_from_overflow=self._broken_hook, messages=[])

    def test_the_fallback_chain_still_runs(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_context_overflow=[fallback])
        with patch.object(primary, "response", side_effect=ContextWindowExceededError("too long")):
            with patch.object(fallback, "response", return_value=ModelResponse(content="fallback-ok")):
                result = call_model_with_fallback(primary, config, recover_from_overflow=self._broken_hook, messages=[])
        assert result.content == "fallback-ok"

    def test_streaming_and_async_paths_behave_the_same(self):
        import asyncio

        primary = _make_model("primary")
        error = ContextWindowExceededError("too long")

        def stream(**kwargs):
            raise error
            yield  # pragma: no cover

        async def aresponse(**kwargs):
            raise error

        async def astream(**kwargs):
            raise error
            yield  # pragma: no cover

        async def consume_async_stream():
            async for _ in acall_model_stream_with_fallback(
                primary, None, recover_from_overflow=self._broken_hook, messages=[]
            ):
                pass

        with patch.object(primary, "response_stream", side_effect=stream):
            with pytest.raises(ContextWindowExceededError):
                list(
                    call_model_stream_with_fallback(primary, None, recover_from_overflow=self._broken_hook, messages=[])
                )
        with patch.object(primary, "aresponse", side_effect=aresponse):
            with pytest.raises(ContextWindowExceededError):
                asyncio.run(
                    acall_model_with_fallback(primary, None, recover_from_overflow=self._broken_hook, messages=[])
                )
        with patch.object(primary, "aresponse_stream", side_effect=astream):
            with pytest.raises(ContextWindowExceededError):
                asyncio.run(consume_async_stream())


class TestAsyncOverflowHook:
    """The async wrappers await a hook that returns an awaitable, so recovery - a summarizer call -
    never blocks the event loop. A sync hook keeps working."""

    def test_an_async_hook_is_awaited_and_the_call_retried(self):
        import asyncio

        primary = _make_model("primary")
        recovered = []

        async def hook():
            await asyncio.sleep(0)
            recovered.append(True)
            return True

        responses = [ContextWindowExceededError("too long"), ModelResponse(content="ok")]

        async def aresponse(**kwargs):
            outcome = responses.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        with patch.object(primary, "aresponse", side_effect=aresponse):
            result = asyncio.run(acall_model_with_fallback(primary, None, recover_from_overflow=hook, messages=[]))

        assert result.content == "ok"
        assert recovered == [True]

    def test_a_sync_hook_still_works_on_the_async_path(self):
        import asyncio

        primary = _make_model("primary")
        responses = [ContextWindowExceededError("too long"), ModelResponse(content="ok")]

        async def aresponse(**kwargs):
            outcome = responses.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        with patch.object(primary, "aresponse", side_effect=aresponse):
            result = asyncio.run(
                acall_model_with_fallback(primary, None, recover_from_overflow=lambda: True, messages=[])
            )

        assert result.content == "ok"

    def test_a_failing_async_hook_does_not_mask_the_providers_error(self):
        import asyncio

        primary = _make_model("primary")

        async def broken():
            raise ValueError("bad config")

        with patch.object(primary, "aresponse", side_effect=ContextWindowExceededError("too long")):
            with pytest.raises(ContextWindowExceededError):
                asyncio.run(acall_model_with_fallback(primary, None, recover_from_overflow=broken, messages=[]))


# =============================================================================
# A failed retry after overflow recovery raises the retry's error
# =============================================================================


class TestFailedOverflowRetry:
    """After recovery shrinks the request and the retry still overflows, the caller must see the
    retry's error - it describes the request as last sent, not the one before the fold."""

    first = ContextWindowExceededError("input is 300000 tokens")
    second = ContextWindowExceededError("input is 210000 tokens")

    def test_sync(self):
        primary = _make_model("primary")
        with patch.object(primary, "response", side_effect=[self.first, self.second]):
            with pytest.raises(ContextWindowExceededError) as raised:
                call_model_with_fallback(primary, None, recover_from_overflow=lambda: True, messages=[])
        assert raised.value is self.second

    def test_async(self):
        import asyncio

        primary = _make_model("primary")
        with patch.object(primary, "aresponse", AsyncMock(side_effect=[self.first, self.second])):
            with pytest.raises(ContextWindowExceededError) as raised:
                asyncio.run(acall_model_with_fallback(primary, None, recover_from_overflow=lambda: True, messages=[]))
        assert raised.value is self.second

    def test_stream(self):
        primary = _make_model("primary")
        errors = iter([self.first, self.second])

        def stream(**kwargs):
            raise next(errors)
            yield  # pragma: no cover

        with patch.object(primary, "response_stream", side_effect=stream):
            with pytest.raises(ContextWindowExceededError) as raised:
                list(call_model_stream_with_fallback(primary, None, recover_from_overflow=lambda: True, messages=[]))
        assert raised.value is self.second

    def test_async_stream(self):
        import asyncio

        primary = _make_model("primary")
        errors = iter([self.first, self.second])

        async def astream(**kwargs):
            raise next(errors)
            yield  # pragma: no cover

        async def consume():
            async for _ in acall_model_stream_with_fallback(
                primary, None, recover_from_overflow=lambda: True, messages=[]
            ):
                pass

        with patch.object(primary, "aresponse_stream", side_effect=astream):
            with pytest.raises(ContextWindowExceededError) as raised:
                asyncio.run(consume())
        assert raised.value is self.second


# =============================================================================
# Sticky fallback
# =============================================================================


def _server_error():
    return ModelProviderError("down", status_code=500)


class TestStickyFallback:
    def test_not_sticky_by_default(self):
        """Without sticky=True, every call tries the primary first."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])

        with patch.object(primary, "response", side_effect=_server_error()) as primary_response:
            with patch.object(fallback, "response", return_value=ModelResponse(content="fb")):
                call_model_with_fallback(primary, config, messages=[])
                call_model_with_fallback(primary, config, messages=[])

        assert primary_response.call_count == 2
        assert config.get_sticky_fallback(primary) is None

    def test_sticky_skips_primary_after_fallback(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)

        with patch.object(primary, "response", side_effect=_server_error()) as primary_response:
            with patch.object(fallback, "response", return_value=ModelResponse(content="fb")) as fb_response:
                call_model_with_fallback(primary, config, messages=[])
                result = call_model_with_fallback(primary, config, messages=[])

        assert result.content == "fb"
        assert primary_response.call_count == 1
        assert fb_response.call_count == 2
        assert config.get_sticky_fallback(primary) is fallback

    def test_sticky_uses_the_fallback_that_succeeded(self):
        primary = _make_model("primary")
        first = _make_model("first")
        second = _make_model("second")
        config = FallbackConfig(on_error=[first, second], sticky=True)

        with patch.object(primary, "response", side_effect=_server_error()):
            with patch.object(first, "response", side_effect=_server_error()):
                with patch.object(second, "response", return_value=ModelResponse(content="second")):
                    call_model_with_fallback(primary, config, messages=[])

        assert config.get_sticky_fallback(primary) is second

    def test_sticky_rate_limit_fallback(self):
        primary = _make_model("primary")
        rl_fallback = _make_model("rl")
        config = FallbackConfig(on_rate_limit=[rl_fallback], sticky=True)

        with patch.object(primary, "response", side_effect=ModelRateLimitError("slow down")):
            with patch.object(rl_fallback, "response", return_value=ModelResponse(content="rl")):
                call_model_with_fallback(primary, config, messages=[])

        assert config.get_sticky_fallback(primary) is rl_fallback

    def test_context_overflow_fallback_does_not_stick(self):
        """A context-window fallback depends on the request, so the next call tries the primary again."""
        primary = _make_model("primary")
        big = _make_model("big")
        config = FallbackConfig(on_context_overflow=[big], sticky=True)

        with patch.object(primary, "response", side_effect=ContextWindowExceededError("too long")):
            with patch.object(big, "response", return_value=ModelResponse(content="big")):
                call_model_with_fallback(primary, config, messages=[])

        assert config.get_sticky_fallback(primary) is None

    def test_failed_sticky_returns_to_primary(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(primary, fallback)

        with patch.object(primary, "response", return_value=ModelResponse(content="primary")) as primary_response:
            with patch.object(fallback, "response", side_effect=_server_error()):
                result = call_model_with_fallback(primary, config, messages=[])

        assert result.content == "primary"
        primary_response.assert_called_once()
        assert config.get_sticky_fallback(primary) is None

    def test_sticky_response_synced_to_messages(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(primary, fallback)
        messages = [Message(role="user", content="hi")]

        def _fallback_response(messages, **kwargs):
            messages.append(Message(role="assistant", content="sticky-reply"))
            return ModelResponse(content="sticky-reply")

        with patch.object(fallback, "response", side_effect=_fallback_response):
            call_model_with_fallback(primary, config, messages=messages)

        assert [m.content for m in messages] == ["hi", "sticky-reply"]

    def test_retry_primary_after_expires(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True, retry_primary_after=60)

        with patch("agno.models.fallback.monotonic", return_value=1000.0):
            config.set_sticky_fallback(primary, fallback)
        with patch("agno.models.fallback.monotonic", return_value=1059.0):
            assert config.get_sticky_fallback(primary) is fallback
        with patch("agno.models.fallback.monotonic", return_value=1060.0):
            assert config.get_sticky_fallback(primary) is None

    def test_retry_primary_after_rejects_negative(self):
        with pytest.raises(ValueError):
            FallbackConfig(sticky=True, retry_primary_after=-1)

    def test_clear_sticky_fallback(self):
        primary = _make_model("primary")
        other = _make_model("other")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(primary, fallback)
        config.set_sticky_fallback(other, fallback)

        config.clear_sticky_fallback(primary)
        assert config.get_sticky_fallback(primary) is None
        assert config.get_sticky_fallback(other) is fallback

        config.clear_sticky_fallback()
        assert config.get_sticky_fallback(other) is None

    def test_sticky_state_is_per_primary_model(self):
        """A config shared by two agents only redirects the primary that failed."""
        failing = _make_model("failing")
        healthy = _make_model("healthy")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(failing, fallback)

        assert config.get_sticky_fallback(healthy) is None

    def test_callback_fires_on_activation_only(self):
        calls = []
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True, callback=lambda *args: calls.append(args))

        with patch.object(primary, "response", side_effect=_server_error()):
            with patch.object(fallback, "response", return_value=ModelResponse(content="fb")):
                call_model_with_fallback(primary, config, messages=[])
                call_model_with_fallback(primary, config, messages=[])

        assert len(calls) == 1

    def test_agent_deep_copy_shares_sticky_state(self):
        """AgentOS runs each request on a deep copy; the copies must see the same sticky fallback."""
        primary = _make_model("primary")
        config = FallbackConfig(on_error=[_make_model("fallback")], sticky=True)
        agent = Agent(model=primary, fallback_config=config, telemetry=False)
        request_copy = agent.deep_copy()
        assert request_copy.fallback_config is not config
        assert request_copy.model is primary  # the instance sticky state is keyed on

        # Agent init resolves the copy's fallback list into fresh model instances
        request_copy.fallback_config.resolve_models()
        request_fallback = request_copy.fallback_config.on_error[0]
        request_copy.fallback_config.set_sticky_fallback(request_copy.model, request_fallback)

        assert config.get_sticky_fallback(primary) is config.on_error[0]

    @pytest.mark.asyncio
    async def test_async_sticky(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)

        with patch.object(primary, "aresponse", AsyncMock(side_effect=_server_error())) as primary_response:
            with patch.object(fallback, "aresponse", AsyncMock(return_value=ModelResponse(content="fb"))):
                await acall_model_with_fallback(primary, config, messages=[])
                result = await acall_model_with_fallback(primary, config, messages=[])

        assert result.content == "fb"
        assert primary_response.call_count == 1

    @pytest.mark.asyncio
    async def test_async_failed_sticky_returns_to_primary(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(primary, fallback)

        with patch.object(primary, "aresponse", AsyncMock(return_value=ModelResponse(content="primary"))):
            with patch.object(fallback, "aresponse", AsyncMock(side_effect=_server_error())):
                result = await acall_model_with_fallback(primary, config, messages=[])

        assert result.content == "primary"
        assert config.get_sticky_fallback(primary) is None

    def test_stream_sticky(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(primary, fallback)

        with patch.object(primary, "response_stream") as primary_stream:
            with patch.object(fallback, "response_stream", return_value=iter([ModelResponse(content="fb")])):
                result = list(call_model_stream_with_fallback(primary, config, messages=[]))

        primary_stream.assert_not_called()
        assert [e.content for e in result] == ["fb"]

    def test_stream_failed_sticky_resets_then_streams_primary(self):
        """Content the sticky model streamed before failing is discarded via the reset event."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(primary, fallback)

        def _sticky_stream(**kwargs):
            yield ModelResponse(content="partial")
            raise _server_error()

        with patch.object(primary, "response_stream", return_value=iter([ModelResponse(content="primary")])):
            with patch.object(fallback, "response_stream", side_effect=_sticky_stream):
                result = list(call_model_stream_with_fallback(primary, config, messages=[]))

        assert result[0].content == "partial"
        assert result[1].event == ModelResponseEvent.fallback_model_activated.value
        assert result[2].content == "primary"
        assert config.get_sticky_fallback(primary) is None

    def test_stream_fallback_becomes_sticky(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)

        with patch.object(primary, "response_stream", side_effect=_server_error()):
            with patch.object(fallback, "response_stream", return_value=iter([ModelResponse(content="fb")])):
                list(call_model_stream_with_fallback(primary, config, messages=[]))

        assert config.get_sticky_fallback(primary) is fallback

    @pytest.mark.asyncio
    async def test_async_stream_sticky(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)

        async def _failing_stream(**kwargs):
            raise _server_error()
            yield  # pragma: no cover

        async def _fallback_stream(**kwargs):
            yield ModelResponse(content="fb")

        with patch.object(primary, "aresponse_stream", side_effect=_failing_stream) as primary_stream:
            with patch.object(fallback, "aresponse_stream", side_effect=_fallback_stream):
                [e async for e in acall_model_stream_with_fallback(primary, config, messages=[])]
                second = [e async for e in acall_model_stream_with_fallback(primary, config, messages=[])]

        assert primary_stream.call_count == 1
        assert [e.content for e in second] == ["fb"]

    @pytest.mark.asyncio
    async def test_async_stream_failed_sticky_resets_then_streams_primary(self):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(primary, fallback)

        async def _sticky_stream(**kwargs):
            yield ModelResponse(content="partial")
            raise _server_error()

        async def _primary_stream(**kwargs):
            yield ModelResponse(content="primary")

        with patch.object(primary, "aresponse_stream", side_effect=_primary_stream):
            with patch.object(fallback, "aresponse_stream", side_effect=_sticky_stream):
                result = [e async for e in acall_model_stream_with_fallback(primary, config, messages=[])]

        assert result[1].event == ModelResponseEvent.fallback_model_activated.value
        assert result[2].content == "primary"
        assert config.get_sticky_fallback(primary) is None


# =============================================================================
# Tool-batch checkpoints during fallback calls
# =============================================================================


def _tool_batch(messages, after_tool_results):
    messages.append(Message(role="assistant", content="calling tool"))
    messages.append(Message(role="tool", content="tool result"))
    return after_tool_results(ModelResponse())


class TestFallbackCheckpointSync:
    """The tool-batch checkpoint reads the caller's messages, so each batch must be there when it fires."""

    def _setup(self, sticky: bool):
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=sticky)
        if sticky:
            config.set_sticky_fallback(primary, fallback)
        messages = [Message(role="user", content="hi")]
        seen_at_checkpoint = []
        return primary, fallback, config, messages, seen_at_checkpoint

    def test_sticky_checkpoint_sees_tool_batch(self):
        primary, fallback, config, messages, seen = self._setup(sticky=True)

        def _response(messages, after_tool_results, **kwargs):
            _tool_batch(messages, after_tool_results)
            messages.append(Message(role="assistant", content="done"))
            return ModelResponse(content="done")

        with patch.object(fallback, "response", side_effect=_response):
            call_model_with_fallback(
                primary,
                config,
                messages=messages,
                after_tool_results=lambda _: seen.append([m.content for m in messages]),
            )

        assert seen == [["hi", "calling tool", "tool result"]]
        assert [m.content for m in messages] == ["hi", "calling tool", "tool result", "done"]

    def test_activated_fallback_checkpoint_sees_tool_batch(self):
        primary, fallback, config, messages, seen = self._setup(sticky=False)

        def _response(messages, after_tool_results, **kwargs):
            _tool_batch(messages, after_tool_results)
            return ModelResponse(content="done")

        with patch.object(primary, "response", side_effect=_server_error()):
            with patch.object(fallback, "response", side_effect=_response):
                call_model_with_fallback(
                    primary,
                    config,
                    messages=messages,
                    after_tool_results=lambda _: seen.append(len(messages)),
                )

        assert seen == [3]

    def test_next_model_continues_from_checkpointed_turns(self):
        """A sticky model that fails after a tool batch hands that batch to the primary, which does not rerun it."""
        primary, fallback, config, messages, seen = self._setup(sticky=True)
        seen_by_primary = {}

        def _sticky_response(messages, after_tool_results, **kwargs):
            _tool_batch(messages, after_tool_results)
            raise _server_error()

        def _primary_response(messages, **kwargs):
            seen_by_primary["contents"] = [m.content for m in messages]
            return ModelResponse(content="primary")

        with patch.object(primary, "response", side_effect=_primary_response):
            with patch.object(fallback, "response", side_effect=_sticky_response):
                call_model_with_fallback(
                    primary,
                    config,
                    messages=messages,
                    after_tool_results=lambda _: seen.append(len(messages)),
                )

        assert seen == [3]
        assert seen_by_primary["contents"] == ["hi", "calling tool", "tool result"]

    @pytest.mark.asyncio
    async def test_async_sticky_checkpoint_sees_tool_batch(self):
        primary, fallback, config, messages, seen = self._setup(sticky=True)

        async def _checkpoint(_):
            seen.append(len(messages))

        async def _aresponse(messages, after_tool_results, **kwargs):
            await _tool_batch(messages, after_tool_results)
            return ModelResponse(content="done")

        with patch.object(fallback, "aresponse", side_effect=_aresponse):
            await acall_model_with_fallback(primary, config, messages=messages, after_tool_results=_checkpoint)

        assert seen == [3]

    def test_stream_sticky_checkpoint_sees_tool_batch(self):
        primary, fallback, config, messages, seen = self._setup(sticky=True)

        def _stream(messages, after_tool_results, **kwargs):
            _tool_batch(messages, after_tool_results)
            yield ModelResponse(content="done")

        with patch.object(fallback, "response_stream", side_effect=_stream):
            list(
                call_model_stream_with_fallback(
                    primary,
                    config,
                    messages=messages,
                    after_tool_results=lambda _: seen.append(len(messages)),
                )
            )

        assert seen == [3]
        assert len(messages) == 3

    @pytest.mark.asyncio
    async def test_async_stream_sticky_checkpoint_sees_tool_batch(self):
        primary, fallback, config, messages, seen = self._setup(sticky=True)

        async def _checkpoint(_):
            seen.append(len(messages))

        async def _astream(messages, after_tool_results, **kwargs):
            await _tool_batch(messages, after_tool_results)
            yield ModelResponse(content="done")

        with patch.object(fallback, "aresponse_stream", side_effect=_astream):
            [
                e
                async for e in acall_model_stream_with_fallback(
                    primary, config, messages=messages, after_tool_results=_checkpoint
                )
            ]

        assert seen == [3]
        assert len(messages) == 3


# =============================================================================
# Sticky fallback: failure handling
# =============================================================================


def _sticky_setup():
    primary = _make_model("primary")
    fallback = _make_model("fallback")
    config = FallbackConfig(on_error=[fallback], sticky=True)
    config.set_sticky_fallback(primary, fallback)
    return primary, fallback, config


def _tool_turn(messages):
    messages.append(Message(role="assistant", content="tool-turn"))
    messages.append(Message(role="tool", content="tool-result"))


class TestStickyFailureHandling:
    def test_same_model_id_on_another_endpoint_is_not_redirected(self):
        """Primaries sharing a class and id but not an endpoint keep separate sticky state."""
        failing = OpenAIChat(id="shared-id", base_url="http://endpoint-a/v1")
        healthy = OpenAIChat(id="shared-id", base_url="http://endpoint-b/v1")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback], sticky=True)
        config.set_sticky_fallback(failing, fallback)

        assert config.get_sticky_fallback(failing) is fallback
        assert config.get_sticky_fallback(healthy) is None

    def test_cancelled_sticky_run_keeps_completed_turns(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        def _response(messages, **kwargs):
            _tool_turn(messages)
            raise RunCancelledException("cancelled")

        with patch.object(primary, "response") as primary_response:
            with patch.object(fallback, "response", side_effect=_response):
                with pytest.raises(RunCancelledException):
                    call_model_with_fallback(primary, config, messages=messages)

        assert [m.content for m in messages] == ["go", "tool-turn", "tool-result"]
        primary_response.assert_not_called()
        assert config.get_sticky_fallback(primary) is fallback

    def test_cancelled_checkpointed_sticky_run_keeps_completed_turns(self):
        """Turns already mirrored for a checkpoint are not dropped when the run is cancelled."""
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        def _response(messages, after_tool_results, **kwargs):
            _tool_turn(messages)
            after_tool_results(ModelResponse())
            raise RunCancelledException("cancelled")

        with patch.object(fallback, "response", side_effect=_response):
            with pytest.raises(RunCancelledException):
                call_model_with_fallback(primary, config, messages=messages, after_tool_results=lambda _: None)

        assert [m.content for m in messages] == ["go", "tool-turn", "tool-result"]

    @pytest.mark.asyncio
    async def test_async_cancelled_sticky_run_keeps_completed_turns(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        async def _aresponse(messages, **kwargs):
            _tool_turn(messages)
            raise RunCancelledException("cancelled")

        with patch.object(fallback, "aresponse", side_effect=_aresponse):
            with pytest.raises(RunCancelledException):
                await acall_model_with_fallback(primary, config, messages=messages)

        assert [m.content for m in messages] == ["go", "tool-turn", "tool-result"]

    def test_closed_sticky_stream_keeps_completed_turns(self):
        """A consumer that stops reading (GeneratorExit) keeps what the sticky model already produced."""
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        def _stream(messages, **kwargs):
            _tool_turn(messages)
            yield ModelResponse(content="chunk")
            yield ModelResponse(content="never read")

        with patch.object(fallback, "response_stream", side_effect=_stream):
            stream = call_model_stream_with_fallback(primary, config, messages=messages)
            next(stream)
            stream.close()

        assert [m.content for m in messages] == ["go", "tool-turn", "tool-result"]
        assert config.get_sticky_fallback(primary) is fallback

    def test_auth_error_releases_sticky_and_tries_primary(self):
        primary, fallback, config = _sticky_setup()

        with patch.object(primary, "response", return_value=ModelResponse(content="primary")):
            with patch.object(fallback, "response", side_effect=ModelAuthenticationError("no key")):
                result = call_model_with_fallback(primary, config, messages=[])

        assert result.content == "primary"
        assert config.get_sticky_fallback(primary) is None

    @pytest.mark.asyncio
    async def test_async_auth_error_releases_sticky_and_tries_primary(self):
        primary, fallback, config = _sticky_setup()

        with patch.object(primary, "aresponse", AsyncMock(return_value=ModelResponse(content="primary"))):
            with patch.object(fallback, "aresponse", AsyncMock(side_effect=ModelAuthenticationError("no key"))):
                result = await acall_model_with_fallback(primary, config, messages=[])

        assert result.content == "primary"
        assert config.get_sticky_fallback(primary) is None

    def test_stream_auth_error_releases_sticky(self):
        primary, fallback, config = _sticky_setup()

        with patch.object(primary, "response_stream", return_value=iter([ModelResponse(content="primary")])):
            with patch.object(fallback, "response_stream", side_effect=ModelAuthenticationError("no key")):
                result = list(call_model_stream_with_fallback(primary, config, messages=[]))

        assert result[-1].content == "primary"
        assert config.get_sticky_fallback(primary) is None

    def test_context_overflow_on_sticky_keeps_it(self):
        """One oversized request tries the primary but leaves the sticky fallback for the next request."""
        primary, fallback, config = _sticky_setup()

        with patch.object(primary, "response", return_value=ModelResponse(content="primary")) as primary_response:
            with patch.object(fallback, "response", side_effect=ContextWindowExceededError("too long")):
                result = call_model_with_fallback(primary, config, messages=[])

        assert result.content == "primary"
        primary_response.assert_called_once()
        assert config.get_sticky_fallback(primary) is fallback

    @pytest.mark.asyncio
    async def test_async_stream_context_overflow_on_sticky_keeps_it(self):
        primary, fallback, config = _sticky_setup()

        async def _overflow(**kwargs):
            raise ContextWindowExceededError("too long")
            yield  # pragma: no cover

        async def _primary_stream(**kwargs):
            yield ModelResponse(content="primary")

        with patch.object(primary, "aresponse_stream", side_effect=_primary_stream):
            with patch.object(fallback, "aresponse_stream", side_effect=_overflow):
                [e async for e in acall_model_stream_with_fallback(primary, config, messages=[])]

        assert config.get_sticky_fallback(primary) is fallback


# =============================================================================
# A failed model's completed turns carry over to the next model
# =============================================================================


class TestCompletedTurnsCarryOver:
    """Tools a failed model already ran are visible to the next model, so they are not run again."""

    def test_primary_continues_from_failed_sticky_turns(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]
        seen_by_primary = {}

        def _sticky_response(messages, **kwargs):
            _tool_turn(messages)
            raise _server_error()

        def _primary_response(messages, **kwargs):
            seen_by_primary["contents"] = [m.content for m in messages]
            messages.append(Message(role="assistant", content="done"))
            return ModelResponse(content="done")

        with patch.object(primary, "response", side_effect=_primary_response):
            with patch.object(fallback, "response", side_effect=_sticky_response):
                call_model_with_fallback(primary, config, messages=messages)

        assert seen_by_primary["contents"] == ["go", "tool-turn", "tool-result"]
        assert [m.content for m in messages] == ["go", "tool-turn", "tool-result", "done"]

    @pytest.mark.asyncio
    async def test_async_primary_continues_from_failed_sticky_turns(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]
        seen_by_primary = {}

        async def _sticky_response(messages, **kwargs):
            _tool_turn(messages)
            raise _server_error()

        async def _primary_response(messages, **kwargs):
            seen_by_primary["contents"] = [m.content for m in messages]
            return ModelResponse(content="done")

        with patch.object(primary, "aresponse", side_effect=_primary_response):
            with patch.object(fallback, "aresponse", side_effect=_sticky_response):
                await acall_model_with_fallback(primary, config, messages=messages)

        assert seen_by_primary["contents"] == ["go", "tool-turn", "tool-result"]

    def test_stream_primary_continues_from_failed_sticky_turns(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]
        seen_by_primary = {}

        def _sticky_stream(messages, **kwargs):
            _tool_turn(messages)
            yield ModelResponse(content="partial")
            raise _server_error()

        def _primary_stream(messages, **kwargs):
            seen_by_primary["contents"] = [m.content for m in messages]
            yield ModelResponse(content="done")

        with patch.object(primary, "response_stream", side_effect=_primary_stream):
            with patch.object(fallback, "response_stream", side_effect=_sticky_stream):
                list(call_model_stream_with_fallback(primary, config, messages=messages))

        assert seen_by_primary["contents"] == ["go", "tool-turn", "tool-result"]

    def test_next_fallback_continues_from_failed_fallback_turns(self):
        primary = _make_model("primary")
        first = _make_model("first")
        second = _make_model("second")
        config = FallbackConfig(on_error=[first, second])
        messages = [Message(role="user", content="go")]
        seen_by_second = {}

        def _first_response(messages, **kwargs):
            _tool_turn(messages)
            raise _server_error()

        def _second_response(messages, **kwargs):
            seen_by_second["contents"] = [m.content for m in messages]
            return ModelResponse(content="done")

        with patch.object(primary, "response", side_effect=_server_error()):
            with patch.object(first, "response", side_effect=_first_response):
                with patch.object(second, "response", side_effect=_second_response):
                    call_model_with_fallback(primary, config, messages=messages)

        assert seen_by_second["contents"] == ["go", "tool-turn", "tool-result"]


class TestStreamedTurnsReachCaller:
    """A stream the consumer stops reading is not closed right away, so turns must already be in place."""

    @pytest.mark.asyncio
    async def test_async_stream_abandoned_after_tool_turn_keeps_it(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        async def _stream(messages, **kwargs):
            _tool_turn(messages)
            yield ModelResponse(content="after tool")
            yield ModelResponse(content="never read")

        with patch.object(fallback, "aresponse_stream", side_effect=_stream):
            stream = acall_model_stream_with_fallback(primary, config, messages=messages)
            with pytest.raises(RunCancelledException):
                async for _ in stream:
                    # The agent raises on cancellation from inside its loop over the stream
                    raise RunCancelledException("cancelled")
            # Checked before the abandoned generator is finalized, as the stored run is
            assert [m.content for m in messages] == ["go", "tool-turn", "tool-result"]
            await stream.aclose()

    def test_stream_abandoned_after_tool_turn_keeps_it(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        def _stream(messages, **kwargs):
            _tool_turn(messages)
            yield ModelResponse(content="after tool")
            yield ModelResponse(content="never read")

        with patch.object(fallback, "response_stream", side_effect=_stream):
            stream = call_model_stream_with_fallback(primary, config, messages=messages)
            next(stream)
            assert [m.content for m in messages] == ["go", "tool-turn", "tool-result"]
            stream.close()


# =============================================================================
# Retry guidance added and stripped mid-stream
# =============================================================================


def _retry_with_guidance(messages):
    """What Model does on a retry with guidance: append a temporary hint, later strip it in place."""
    guidance = Message(role="user", content="guidance", temporary=True)
    messages.append(guidance)
    return guidance


def _strip_temporary(messages):
    messages[:] = [m for m in messages if not m.temporary]


class TestTemporaryGuidanceSync:
    """Guidance is added as a temporary message and some providers (Gemini) strip it in place later."""

    def test_stream_guidance_removed_before_answer(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        def _stream(messages, **kwargs):
            _retry_with_guidance(messages)
            yield ModelResponse(content="delta")
            _strip_temporary(messages)
            messages.append(Message(role="assistant", content="answer"))
            yield ModelResponse(content="end")

        with patch.object(fallback, "response_stream", side_effect=_stream):
            list(call_model_stream_with_fallback(primary, config, messages=messages))

        assert [m.content for m in messages] == ["go", "answer"]

    @pytest.mark.asyncio
    async def test_async_stream_guidance_removed_before_answer(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        async def _stream(messages, **kwargs):
            _retry_with_guidance(messages)
            yield ModelResponse(content="delta")
            _strip_temporary(messages)
            messages.append(Message(role="assistant", content="answer"))
            yield ModelResponse(content="end")

        with patch.object(fallback, "aresponse_stream", side_effect=_stream):
            [e async for e in acall_model_stream_with_fallback(primary, config, messages=messages)]

        assert [m.content for m in messages] == ["go", "answer"]

    def test_guidance_left_in_place_is_kept_as_on_the_primary(self):
        """A provider that does not strip its guidance leaves it in history on the primary too."""
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        def _stream(messages, **kwargs):
            _retry_with_guidance(messages)
            yield ModelResponse(content="delta")
            messages.append(Message(role="assistant", content="answer"))
            yield ModelResponse(content="end")

        with patch.object(fallback, "response_stream", side_effect=_stream):
            list(call_model_stream_with_fallback(primary, config, messages=messages))

        assert [m.content for m in messages] == ["go", "guidance", "answer"]

    def test_callers_own_temporary_messages_are_kept(self):
        """Guidance the primary left in the caller's list stays there and is not shown to the fallback."""
        primary = _make_model("primary")
        fallback = _make_model("fallback")
        config = FallbackConfig(on_error=[fallback])
        primary_guidance = Message(role="user", content="primary guidance", temporary=True)
        messages = [Message(role="user", content="go"), primary_guidance]

        def _stream(messages, **kwargs):
            _retry_with_guidance(messages)
            yield ModelResponse(content="delta")
            _strip_temporary(messages)
            messages.append(Message(role="assistant", content="answer"))
            yield ModelResponse(content="end")

        with patch.object(primary, "response_stream", side_effect=_server_error()):
            with patch.object(fallback, "response_stream", side_effect=_stream):
                list(call_model_stream_with_fallback(primary, config, messages=messages))

        assert [m.content for m in messages] == ["go", "primary guidance", "answer"]

    def test_late_sync_keeps_messages_the_caller_appended_since(self):
        """An abandoned stream is closed by the event loop later; that final sync must not drop newer messages."""
        from agno.models.fallback import _FallbackAttempt

        messages = [Message(role="user", content="go")]
        attempt = _FallbackAttempt({"messages": messages})
        _tool_turn(attempt.kwargs["messages"])
        attempt.sync()
        messages.append(Message(role="user", content="next"))
        attempt.sync()

        assert [m.content for m in messages] == ["go", "tool-turn", "tool-result", "next"]


# =============================================================================
# Tools a failed model ran are reported on the response that ends the run
# =============================================================================


class TestCompletedToolExecutions:
    def _response_running(self, name, after_tool_results, fail=False):
        from agno.models.response import ToolExecution

        response = ModelResponse(tool_executions=[ToolExecution(tool_name=name)])
        after_tool_results(response)
        if fail:
            raise _server_error()
        return response

    def test_successful_models_own_tools_are_not_duplicated(self):
        primary, fallback, config = _sticky_setup()

        def _response(after_tool_results, **kwargs):
            return self._response_running("lookup", after_tool_results)

        with patch.object(fallback, "response", side_effect=_response):
            result = call_model_with_fallback(primary, config, messages=[])

        assert [t.tool_name for t in result.tool_executions] == ["lookup"]

    def test_failed_sticky_tools_come_first(self):
        primary, fallback, config = _sticky_setup()

        def _sticky(after_tool_results, **kwargs):
            return self._response_running("place_order", after_tool_results, fail=True)

        def _primary(after_tool_results, **kwargs):
            return self._response_running("send_receipt", after_tool_results)

        with patch.object(primary, "response", side_effect=_primary):
            with patch.object(fallback, "response", side_effect=_sticky):
                result = call_model_with_fallback(primary, config, messages=[])

        assert [t.tool_name for t in result.tool_executions] == ["place_order", "send_receipt"]

    @pytest.mark.asyncio
    async def test_async_caller_hook_still_awaited(self):
        """Wrapping the async hook keeps calling the caller's checkpoint callback."""
        primary, fallback, config = _sticky_setup()
        checkpoints = []

        async def _checkpoint(model_response):
            checkpoints.append(model_response)

        async def _aresponse(after_tool_results, **kwargs):
            from agno.models.response import ToolExecution

            response = ModelResponse(tool_executions=[ToolExecution(tool_name="lookup")])
            await after_tool_results(response)
            return response

        with patch.object(fallback, "aresponse", side_effect=_aresponse):
            result = await acall_model_with_fallback(primary, config, messages=[], after_tool_results=_checkpoint)

        assert len(checkpoints) == 1
        assert [t.tool_name for t in result.tool_executions] == ["lookup"]

    def test_failed_models_tool_media_and_session_state_carry_over(self):
        from agno.media import Audio, File, Image, Video

        primary, fallback, config = _sticky_setup()

        def _sticky(after_tool_results, **kwargs):
            response = ModelResponse(
                images=[Image(url="https://example.com/a.png")],
                audios=[Audio(url="https://example.com/a.mp3")],
                videos=[Video(url="https://example.com/a.mp4")],
                files=[File(url="https://example.com/a.pdf")],
                updated_session_state={"cart": ["order"], "step": 1},
            )
            after_tool_results(response)
            raise _server_error()

        def _primary(after_tool_results, **kwargs):
            response = ModelResponse(
                images=[Image(url="https://example.com/b.png")],
                updated_session_state={"step": 2},
            )
            after_tool_results(response)
            return response

        with patch.object(primary, "response", side_effect=_primary):
            with patch.object(fallback, "response", side_effect=_sticky):
                result = call_model_with_fallback(primary, config, messages=[])

        assert [i.url for i in result.images] == ["https://example.com/a.png", "https://example.com/b.png"]
        assert [a.url for a in result.audios] == ["https://example.com/a.mp3"]
        assert [v.url for v in result.videos] == ["https://example.com/a.mp4"]
        assert [f.url for f in result.files] == ["https://example.com/a.pdf"]
        assert result.updated_session_state == {"cart": ["order"], "step": 2}


class TestHandoverDropsGuidance:
    """The next model continues from a failed model's turns, but not from its retry guidance."""

    def _sticky_fails_after_tool_turn_with_guidance(self, messages):
        _tool_turn(messages)
        _retry_with_guidance(messages)

    def test_primary_gets_turns_without_guidance(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]
        seen = {}

        def _sticky(messages, **kwargs):
            self._sticky_fails_after_tool_turn_with_guidance(messages)
            raise _server_error()

        def _primary(messages, **kwargs):
            seen["contents"] = [m.content for m in messages]
            return ModelResponse(content="done")

        with patch.object(primary, "response", side_effect=_primary):
            with patch.object(fallback, "response", side_effect=_sticky):
                call_model_with_fallback(primary, config, messages=messages)

        assert seen["contents"] == ["go", "tool-turn", "tool-result"]

    def test_stream_primary_gets_turns_without_guidance(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]
        seen = {}

        def _sticky(messages, **kwargs):
            self._sticky_fails_after_tool_turn_with_guidance(messages)
            yield ModelResponse(content="partial")
            raise _server_error()

        def _primary(messages, **kwargs):
            seen["contents"] = [m.content for m in messages]
            yield ModelResponse(content="done")

        with patch.object(primary, "response_stream", side_effect=_primary):
            with patch.object(fallback, "response_stream", side_effect=_sticky):
                list(call_model_stream_with_fallback(primary, config, messages=messages))

        assert seen["contents"] == ["go", "tool-turn", "tool-result"]

    @pytest.mark.asyncio
    async def test_async_stream_primary_gets_turns_without_guidance(self):
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]
        seen = {}

        async def _sticky(messages, **kwargs):
            self._sticky_fails_after_tool_turn_with_guidance(messages)
            yield ModelResponse(content="partial")
            raise _server_error()

        async def _primary(messages, **kwargs):
            seen["contents"] = [m.content for m in messages]
            yield ModelResponse(content="done")

        with patch.object(primary, "aresponse_stream", side_effect=_primary):
            with patch.object(fallback, "aresponse_stream", side_effect=_sticky):
                [e async for e in acall_model_stream_with_fallback(primary, config, messages=messages)]

        assert seen["contents"] == ["go", "tool-turn", "tool-result"]

    def test_cancelled_run_keeps_messages_exactly(self):
        """No model takes over after a cancellation, so the list stays as the model left it."""
        primary, fallback, config = _sticky_setup()
        messages = [Message(role="user", content="go")]

        def _sticky(messages, **kwargs):
            self._sticky_fails_after_tool_turn_with_guidance(messages)
            raise RunCancelledException("cancelled")

        with patch.object(fallback, "response", side_effect=_sticky):
            with pytest.raises(RunCancelledException):
                call_model_with_fallback(primary, config, messages=messages)

        assert [m.content for m in messages] == ["go", "tool-turn", "tool-result", "guidance"]


class TestRemainingToolBudget:
    def _spent(self, *names):
        from agno.models.fallback import _CompletedTools
        from agno.models.response import ToolExecution

        completed = _CompletedTools()
        completed._record(ModelResponse(tool_executions=[ToolExecution(tool_name=n) for n in names]))
        return completed

    def test_limit_reduced_by_tools_earlier_calls_ran(self):
        completed = self._spent("a")
        assert completed.for_call({"tool_call_limit": 3})["tool_call_limit"] == 2

    def test_limit_floors_at_zero(self):
        completed = self._spent("a", "b")
        assert completed.for_call({"tool_call_limit": 1})["tool_call_limit"] == 0

    def test_no_limit_is_left_alone(self):
        completed = self._spent("a")
        kwargs = {"tool_call_limit": None}
        assert completed.for_call(kwargs) is kwargs

    def test_offload_read_back_tools_are_free(self):
        from agno.offload.types import NEVER_OFFLOADED_TOOLS

        read_back = next(iter(NEVER_OFFLOADED_TOOLS))
        completed = self._spent("a", read_back)
        assert completed.for_call({"tool_call_limit": 3, "result_store": object()})["tool_call_limit"] == 2
        assert completed.for_call({"tool_call_limit": 3})["tool_call_limit"] == 1

    def test_streamed_and_recorded_executions_are_counted_once(self):
        from agno.models.fallback import _CompletedTools
        from agno.models.response import ToolExecution

        te = ToolExecution(tool_name="a")
        completed = _CompletedTools()
        completed._record(ModelResponse(tool_executions=[te]))
        completed.observe(ModelResponse(event=ModelResponseEvent.tool_call_completed.value, tool_executions=[te]))
        assert completed.for_call({"tool_call_limit": 3})["tool_call_limit"] == 2
