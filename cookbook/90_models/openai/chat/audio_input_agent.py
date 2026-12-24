"""Send WAV bytes to OpenAI and stream a written summary of the recording."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Audio
from agno.models.openai import OpenAIChat
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, help="A short WAV recording of speech")
    recording = parser.parse_args().recording
    if not recording.is_file() or recording.suffix.lower() != ".wav":
        parser.error("Provide the path to a local WAV file.")

    clip = Audio(content=recording.read_bytes(), format="wav")
    agent = Agent(model=OpenAIChat(id="gpt-audio", modalities=["text"]))
    for event in agent.run(
        "Summarize what the speaker said in one sentence.",
        audio=[clip],
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunErrorEvent):
            raise SystemExit(event.content or "The audio request failed.")
        if isinstance(event, RunContentEvent):
            print(event.content or "", end="", flush=True)
    print()
