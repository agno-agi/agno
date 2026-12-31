"""Print a transcript as it arrives and write PCM chunks into a WAV stream."""

import base64
import wave
from shutil import copyfileobj
from tempfile import NamedTemporaryFile, TemporaryFile

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.run.agent import RunContentEvent, RunErrorEvent

# This model streams PCM audio through Chat Completions.
agent = Agent(
    model=OpenAIChat(
        id="gpt-audio",
        modalities=["text", "audio"],
        audio={
            "voice": "alloy",
            "format": "pcm16",
        },  # Only pcm16 is supported with streaming
    ),
)

if __name__ == "__main__":
    events = agent.run("Tell me a ten-second story.", stream=True, stream_events=True)
    # Keep partial output private until the stream finishes.
    with TemporaryFile() as buffer:
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(24000)

            for event in events:
                if isinstance(event, RunErrorEvent):
                    raise SystemExit(event.content or "The audio request failed.")
                if not isinstance(event, RunContentEvent) or not event.response_audio:
                    continue
                chunk = event.response_audio
                if chunk.transcript:
                    print(chunk.transcript, end="", flush=True)
                if chunk.content:
                    wav.writeframes(base64.b64decode(chunk.content, validate=True))

            if not wav.getnframes():
                raise SystemExit("The stream returned no audio.")

        buffer.seek(0)
        with NamedTemporaryFile(
            prefix="stream-", suffix=".wav", delete=False
        ) as output:
            copyfileobj(buffer, output)
    print("\nSaved reply to", output.name)
