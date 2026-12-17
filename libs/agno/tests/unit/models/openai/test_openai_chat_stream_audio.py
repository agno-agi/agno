"""Unit tests for OpenAIChat streaming audio metadata aggregation."""

from types import SimpleNamespace

from agno.models.base import MessageData
from agno.models.openai import OpenAIChat


def _chunk(audio_payload: dict) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(
                    content=None,
                    role="assistant",
                    tool_calls=None,
                    audio=audio_payload,
                ),
                finish_reason=None,
            )
        ],
        usage=None,
    )


def test_stream_audio_preserves_provider_id_and_expires_at():
    chat = OpenAIChat(id="gpt-4o-audio-preview")
    stream_data = MessageData()

    chunks = [
        _chunk({"id": "audio_fixed_789", "data": "cGFydDE="}),
        _chunk({"data": "cGFydDI="}),
        _chunk({"expires_at": 1700000000}),
    ]

    for chunk in chunks:
        delta = chat._parse_provider_response_delta(chunk)
        list(chat._populate_stream_data(stream_data=stream_data, model_response_delta=delta))

    assert stream_data.response_audio is not None
    assert stream_data.response_audio.id == "audio_fixed_789"
    assert stream_data.response_audio.expires_at == 1700000000
    assert stream_data.response_audio.content == b"cGFydDE=cGFydDI="
