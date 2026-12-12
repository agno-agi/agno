"""Unit tests for Cerebras usage parsing: cache-read and reasoning tokens."""

from cerebras.cloud.sdk.types.chat.chat_completion import (
    ChatChunkResponseUsage,
    ChatChunkResponseUsageCompletionTokensDetails,
    ChatChunkResponseUsagePromptTokensDetails,
    ChatCompletionResponseUsage,
    ChatCompletionResponseUsageCompletionTokensDetails,
    ChatCompletionResponseUsagePromptTokensDetails,
)

from agno.models.cerebras.cerebras import Cerebras


def _model() -> Cerebras:
    return Cerebras(id="gpt-oss-120b", api_key="test-key")


def test_metrics_include_cached_and_reasoning_tokens():
    """A completion whose usage carries both detail objects reports them."""
    usage = ChatCompletionResponseUsage(
        prompt_tokens=1200,
        completion_tokens=300,
        total_tokens=1500,
        prompt_tokens_details=ChatCompletionResponseUsagePromptTokensDetails(cached_tokens=896),
        completion_tokens_details=ChatCompletionResponseUsageCompletionTokensDetails(reasoning_tokens=128),
    )

    metrics = _model()._get_metrics(usage)

    assert metrics.input_tokens == 1200
    assert metrics.output_tokens == 300
    assert metrics.total_tokens == 1500
    assert metrics.cache_read_tokens == 896
    assert metrics.reasoning_tokens == 128


def test_chunk_metrics_include_cached_and_reasoning_tokens():
    """The streaming chunk usage object carries the same detail objects."""
    usage = ChatChunkResponseUsage(
        prompt_tokens=600,
        completion_tokens=120,
        total_tokens=720,
        prompt_tokens_details=ChatChunkResponseUsagePromptTokensDetails(cached_tokens=512),
        completion_tokens_details=ChatChunkResponseUsageCompletionTokensDetails(reasoning_tokens=64),
    )

    metrics = _model()._get_metrics(usage)

    assert metrics.cache_read_tokens == 512
    assert metrics.reasoning_tokens == 64


def test_metrics_without_details_stay_zero():
    """Usage with no detail objects leaves both counts at zero."""
    usage = ChatCompletionResponseUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15)

    metrics = _model()._get_metrics(usage)

    assert metrics.cache_read_tokens == 0
    assert metrics.reasoning_tokens == 0
