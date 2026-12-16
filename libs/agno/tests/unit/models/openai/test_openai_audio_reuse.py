import base64
import io
import json
import time
import wave

import httpx
import pytest

from agno.agent import Agent
from agno.media import Audio
from agno.models.openai import OpenAIChat
from agno.utils.audio import pcm_to_wav_bytes, write_audio_to_file


@pytest.mark.parametrize("case", ["raw", "from_base64", "direct", "explicit", "file"])
def test_openai_chat_reused_response_audio_is_not_double_encoded(case, tmp_path):
    wav = pcm_to_wav_bytes(b"\x01\x00\x03\x00" * 240)
    encoded = base64.b64encode(wav).decode()
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        now = int(time.time())
        return httpx.Response(
            200,
            json={
                "id": f"chatcmpl_{len(sent)}",
                "object": "chat.completion",
                "created": now,
                "model": "gpt-audio",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "audio": {
                                "id": "audio_123",
                                "data": encoded,
                                "expires_at": now + 3600,
                                "transcript": "Hello",
                            },
                        },
                    }
                ],
            },
        )

    def make_agent() -> Agent:
        return Agent(
            model=OpenAIChat(
                id="gpt-audio",
                api_key="offline",
                http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                modalities=["text", "audio"],
                audio={"voice": "alloy", "format": "wav"},
            ),
            telemetry=False,
        )

    output = make_agent().run("Say hello", stream=False)
    source = output.response_audio
    assert source is not None

    if case == "raw":
        source = Audio(content=wav, format="wav")
    elif case == "from_base64":
        source = Audio.from_base64(encoded, format="wav")
    elif case == "explicit":
        source = source.model_copy(update={"format": "wav"})
    elif case == "file":
        path = tmp_path / "saved.wav"
        write_audio_to_file(source.content, str(path))
        assert path.read_bytes() == wav
        source = Audio(filepath=path, format="wav")

    make_agent().run("Transcribe", audio=[source], stream=False)
    assert len(sent) == 2

    part = next(
        p["input_audio"]
        for m in sent[1]["messages"]
        if m["role"] == "user"
        for p in m["content"]
        if p["type"] == "input_audio"
    )
    assert part["format"] == "wav"

    decoded = base64.b64decode(part["data"], validate=True)
    with wave.open(io.BytesIO(decoded), "rb") as reader:
        assert reader.getnframes() == 480
    assert decoded == wav
