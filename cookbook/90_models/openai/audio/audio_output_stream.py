"""Print the spoken transcript as it arrives and save the completed reply."""

from base64 import b64decode
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.run.agent import RunCompletedEvent, RunContentEvent, RunErrorEvent
from agno.utils.audio import pcm_to_wav_bytes

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIChat(
            id="gpt-audio",
            modalities=["text", "audio"],
            audio={"voice": "alloy", "format": "pcm16"},
        ),
    )
    frames = bytearray()
    for event in agent.run(
        "Tell me a ten-second story.", stream=True, stream_events=True
    ):
        if isinstance(event, RunErrorEvent):
            raise SystemExit(event.content or "The request failed.")
        if isinstance(event, RunCompletedEvent) and event.metrics:
            print("\nRun metrics", event.metrics)
        if not isinstance(event, RunContentEvent) or not event.response_audio:
            continue

        chunk = event.response_audio
        if chunk.transcript:
            print(chunk.transcript, end="", flush=True)
        if chunk.content:
            frames.extend(b64decode(chunk.content, validate=True))
    print()

    if not frames:
        raise RuntimeError("The stream returned no audio.")

    # Wrap the short PCM stream once, after the request has finished.
    data = pcm_to_wav_bytes(bytes(frames), channels=1, sample_width=2, rate=24000)
    with NamedTemporaryFile(
        prefix="story-stream-", suffix=".wav", delete=False
    ) as output:
        output.write(data)
    print("Saved reply", output.name)
