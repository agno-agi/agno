from dataclasses import dataclass
from typing import Any, AsyncIterator

from agno.utils.audio import pcm_to_wav_bytes
from agno.voice.base import Voice


def _openai_client() -> Any:
    from openai import AsyncOpenAI

    return AsyncOpenAI()


@dataclass(frozen=True)
class OpenAISTT(Voice):
    provider = "OpenAI"
    model: str = "gpt-4o-mini-transcribe"

    async def __call__(self, pcm: bytes) -> str:
        async with self._client(_openai_client) as client:
            result = await client.audio.transcriptions.create(
                model=self.model, file=("speech.wav", pcm_to_wav_bytes(pcm, rate=16000), "audio/wav")
            )
            return result.text


@dataclass(frozen=True)
class OpenAITTS(Voice):
    voice: str = "alloy"
    provider = "OpenAI"
    model: str = "gpt-4o-mini-tts"

    async def __call__(self, text: str) -> AsyncIterator[bytes]:
        async with self._client(_openai_client) as client:
            async with client.audio.speech.with_streaming_response.create(
                model=self.model, voice=self.voice, input=text, response_format="pcm"
            ) as response:
                async for data in response.iter_bytes(chunk_size=960):
                    yield data
