"""Provider-specific metrics must survive the streamed-usage resolution in ``models/base.py``.

``_update_stream_usage_metrics`` sets the token counters of ``stream_data.response_metrics`` to the
resolved usage instead of accumulating them, which bypasses the merge ``MessageMetrics.__add__``
performs for the provider-specific extras. Those extras - Claude's ``server_tool_use`` and
``service_tier``, Groq's ``prompt_time``/``completion_time``/``queue_time``/``total_time``,
Ollama's durations - were therefore dropped for every streamed response, while the non-streaming
path kept them.

The tests drive ``_populate_stream_data`` with the frames a provider parser emits
(``ModelResponse(response_usage=MessageMetrics(...))``), so they cover the shared aggregation
without needing a provider SDK.
"""

from typing import Any, Dict, List, Optional

import pytest

from agno.metrics import MessageMetrics
from agno.models.base import MessageData
from agno.models.message import Message
from agno.models.openai.like import OpenAILike
from agno.models.response import ModelResponse


def _model() -> OpenAILike:
    return OpenAILike(id="gpt-4o-mini", api_key="not-needed", base_url="http://localhost:18000/v1")


def _frame(
    input_tokens: int,
    output_tokens: int,
    provider_metrics: Optional[Dict[str, Any]] = None,
) -> ModelResponse:
    """Build one usage frame the way a provider's response-delta parser does."""
    return ModelResponse(
        response_usage=MessageMetrics(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            provider_metrics=provider_metrics,
        )
    )


def _run_stream(frames: List[ModelResponse]) -> MessageMetrics:
    model = _model()
    stream_data = MessageData()
    stream_data.response_metrics = MessageMetrics()
    stream_data.response_metrics.start_timer()

    for frame in frames:
        list(model._populate_stream_data(stream_data, frame))

    assistant_message = Message(role="assistant")
    model._populate_assistant_message_from_stream_data(assistant_message, stream_data)
    assert assistant_message.metrics is not None
    return assistant_message.metrics


def test_cumulative_stream_keeps_provider_metrics():
    """A cumulative stream must report the extras of its totals, not drop them."""
    frames = [
        _frame(38, 4, {"server_tool_use": {"web_search_requests": 1}, "service_tier": "standard"}),
        _frame(38, 24, {"server_tool_use": {"web_search_requests": 2}, "service_tier": "standard"}),
        _frame(38, 47, {"server_tool_use": {"web_search_requests": 2}, "service_tier": "standard"}),
    ]

    metrics = _run_stream(frames)

    assert metrics.total_tokens == 85
    assert metrics.provider_metrics == {
        "server_tool_use": {"web_search_requests": 2},
        "service_tier": "standard",
    }


def test_cumulative_stream_does_not_lose_extras_on_a_frame_without_them():
    """A later totals frame that omits the extras must not wipe the ones already reported."""
    frames = [
        _frame(38, 4, {"service_tier": "standard"}),
        _frame(38, 47, None),
    ]

    metrics = _run_stream(frames)

    assert metrics.total_tokens == 85
    assert metrics.provider_metrics == {"service_tier": "standard"}


def test_delta_stream_sums_provider_metrics():
    """Per-chunk delta providers keep adding their extras up, as the old ``+=`` merge did."""
    frames = [
        _frame(100, 1, {"prompt_time": 0.01, "queue_time": 0.001}),
        _frame(0, 1, {"prompt_time": 0.02, "queue_time": 0.001}),
        _frame(0, 3, {"prompt_time": 0.03, "queue_time": 0.001}),
    ]

    metrics = _run_stream(frames)

    assert metrics.total_tokens == 105
    assert metrics.provider_metrics is not None
    assert metrics.provider_metrics["prompt_time"] == pytest.approx(0.06)
    assert metrics.provider_metrics["queue_time"] == pytest.approx(0.003)


def test_response_metrics_hold_their_own_copy_of_provider_metrics():
    """The message metrics must not alias the dict carried by the stream's usage frame."""
    extras: Dict[str, Any] = {"service_tier": "standard"}

    metrics = _run_stream([_frame(38, 4, extras), _frame(38, 47, extras)])
    extras["service_tier"] = "batch"

    assert metrics.provider_metrics == {"service_tier": "standard"}
