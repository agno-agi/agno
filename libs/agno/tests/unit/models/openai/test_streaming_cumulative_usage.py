"""Regression tests for cumulative streaming usage on OpenAI-compatible endpoints (#11538).

vLLM (``--enable-force-include-usage``) and any OpenAI-compatible server that sets
``stream_options.continuous_usage_stats`` repeat the *running total* of the stream in every
SSE chunk instead of per-chunk deltas. Summing those chunks inflated
``run.metrics.total_tokens`` by roughly the chunk count (369 -> 19,746 in the issue).

These tests drive the real streaming aggregation path (``_parse_provider_response_delta`` ->
``_populate_stream_data`` -> ``_populate_assistant_message_from_stream_data``) with synthetic
chunks, so they cover both the OpenAI parser and the shared accumulation in ``models/base.py``.
"""

from types import SimpleNamespace
from typing import List, Optional

from openai.types import CompletionUsage
from openai.types.chat import ChatCompletionChunk
from openai.types.chat.chat_completion_chunk import Choice, ChoiceDelta

from agno.agent import Agent
from agno.metrics import MessageMetrics
from agno.models.base import MessageData
from agno.models.message import Message
from agno.models.openai.like import OpenAILike


def _chunk(
    content: Optional[str] = None,
    usage: Optional[CompletionUsage] = None,
    finish_reason: Optional[str] = None,
    with_choices: bool = True,
) -> ChatCompletionChunk:
    """Build a chunk shaped like the ones vLLM/OpenAI-compatible servers emit."""
    choices = (
        [Choice(index=0, delta=ChoiceDelta(content=content), finish_reason=finish_reason)]  # type: ignore[arg-type]
        if with_choices
        else []
    )
    return ChatCompletionChunk(
        id="chatcmpl-test",
        choices=choices,
        created=1,
        model="Qwen/Qwen2.5-0.5B-Instruct",
        object="chat.completion.chunk",
        usage=usage,
    )


def _usage(prompt: int, completion: int) -> CompletionUsage:
    return CompletionUsage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion)


def _run_stream(model: OpenAILike, chunks: List[ChatCompletionChunk]) -> MessageMetrics:
    """Feed synthetic chunks through the real streaming aggregation path."""
    stream_data = MessageData()
    stream_data.response_metrics = MessageMetrics()
    stream_data.response_metrics.start_timer()
    assistant_message = Message(role="assistant")

    for chunk in chunks:
        parsed = model._parse_provider_response_delta(chunk)
        list(model._populate_stream_data(stream_data, parsed))

    model._populate_assistant_message_from_stream_data(assistant_message, stream_data)
    assert assistant_message.metrics is not None
    return assistant_message.metrics


def _model(**kwargs) -> OpenAILike:
    return OpenAILike(
        id="Qwen/Qwen2.5-0.5B-Instruct", api_key="not-needed", base_url="http://localhost:18000/v1", **kwargs
    )


def _cumulative_chunks() -> List[ChatCompletionChunk]:
    """vLLM stream: every chunk carries the running totals, the last frame has no choices."""
    return [
        _chunk(content="AL", usage=_usage(38, 1)),
        _chunk(content="PH", usage=_usage(38, 4)),
        _chunk(content="A7", usage=_usage(38, 24), finish_reason="stop"),
        # Final usage-only frame (choices == []), exactly what vLLM sends.
        _chunk(usage=_usage(38, 47), with_choices=False),
    ]


def test_cumulative_stream_usage_is_not_summed():
    """The reported metrics must equal the final cumulative frame, not the sum of all frames."""
    metrics = _run_stream(_model(), _cumulative_chunks())

    assert metrics.input_tokens == 38
    assert metrics.output_tokens == 47
    assert metrics.total_tokens == 85


def test_cumulative_stream_usage_keeps_final_frame_with_collect_metrics_on_completion():
    """With collect_metrics_on_completion=True the empty-choices usage frame must still count."""
    metrics = _run_stream(_model(collect_metrics_on_completion=True), _cumulative_chunks())

    assert metrics.input_tokens == 38
    assert metrics.output_tokens == 47
    assert metrics.total_tokens == 85


def test_delta_stream_usage_is_still_summed():
    """Providers that send true per-chunk deltas (existing OpenAI behaviour) must be unaffected."""
    model = _model()
    chunks = [
        _chunk(content="AL", usage=_usage(100, 1)),
        _chunk(content="PH", usage=_usage(0, 1)),
        _chunk(content="A7", usage=_usage(0, 1), finish_reason="stop"),
    ]

    metrics = _run_stream(model, chunks)

    assert metrics.input_tokens == 100
    assert metrics.output_tokens == 3
    assert metrics.total_tokens == 103


def test_single_final_usage_frame_is_unchanged():
    """First-party OpenAI sends usage once at the end: replacing and summing agree."""
    model = _model()
    chunks = [
        _chunk(content="AL"),
        _chunk(content="PH"),
        _chunk(content="A7", finish_reason="stop"),
        _chunk(usage=_usage(38, 47), with_choices=False),
    ]

    metrics = _run_stream(model, chunks)

    assert metrics.input_tokens == 38
    assert metrics.output_tokens == 47
    assert metrics.total_tokens == 85


def test_should_collect_metrics_treats_usage_only_chunk_as_completion_frame():
    """An empty-choices chunk carrying usage is the completion frame (vLLM / include_usage)."""
    model = _model(collect_metrics_on_completion=True)
    response = _chunk(usage=_usage(38, 47), with_choices=False)

    assert model._should_collect_metrics(response) is True


def test_delta_stream_with_leading_zero_usage_chunk_is_still_summed():
    """A leading all-zero usage frame must not make the following deltas look cumulative."""
    chunks = [
        _chunk(usage=_usage(0, 0)),
        _chunk(content="AL", usage=_usage(100, 1)),
        _chunk(content="PH", usage=_usage(0, 1)),
        _chunk(content="A7", usage=_usage(0, 1), finish_reason="stop"),
    ]

    metrics = _run_stream(_model(), chunks)

    assert metrics.input_tokens == 100
    assert metrics.output_tokens == 3
    assert metrics.total_tokens == 103


def test_repeated_identical_cumulative_frames_are_not_summed():
    """A cumulative provider that repeats the same totals for a few chunks stays cumulative."""
    chunks = [
        _chunk(content="AL", usage=_usage(38, 4)),
        _chunk(content="P", usage=_usage(38, 4)),
        _chunk(content="HA", usage=_usage(38, 24)),
        _chunk(content="7", usage=_usage(38, 47), finish_reason="stop"),
    ]

    metrics = _run_stream(_model(), chunks)

    assert metrics.input_tokens == 38
    assert metrics.output_tokens == 47
    assert metrics.total_tokens == 85


def test_trailing_zero_usage_frame_does_not_reset_metrics():
    """A trailing all-zero usage frame must not wipe the totals already collected."""
    chunks = [*_cumulative_chunks(), _chunk(usage=_usage(0, 0), with_choices=False)]

    metrics = _run_stream(_model(), chunks)

    assert metrics.input_tokens == 38
    assert metrics.output_tokens == 47
    assert metrics.total_tokens == 85


class _FakeCompletions:
    def __init__(self, chunks: List[ChatCompletionChunk]):
        self._chunks = chunks

    def create(self, **kwargs):
        return iter(self._chunks)


class _FakeClient:
    def __init__(self, chunks: List[ChatCompletionChunk]):
        self.chat = SimpleNamespace(completions=_FakeCompletions(chunks))


def test_agent_run_reports_final_cumulative_usage():
    """End-to-end: Agent.run(stream=True) metrics equal the final cumulative frame."""

    class _StreamingOpenAILike(OpenAILike):
        def get_client(self):
            return _FakeClient([_chunk(), *_cumulative_chunks()])

    agent = Agent(
        model=_StreamingOpenAILike(
            id="Qwen/Qwen2.5-0.5B-Instruct", api_key="not-needed", base_url="http://localhost:18000/v1"
        )
    )

    last = None
    for event in agent.run("Say exactly: ALPHA7", stream=True, stream_events=True):
        last = event

    assert last is not None and last.metrics is not None
    assert last.metrics.input_tokens == 38
    assert last.metrics.output_tokens == 47
    assert last.metrics.total_tokens == 85
