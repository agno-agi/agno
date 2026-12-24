"""Summarize a local MP3 recording by passing its file path."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Audio
from agno.models.openai import OpenAIChat

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path, help="A local MP3 recording")
    recording = parser.parse_args().recording
    if (
        not recording.is_file()
        or recording.suffix.lower() != ".mp3"
        or not recording.stat().st_size
    ):
        parser.error("Provide a nonempty local MP3 file.")

    agent = Agent(model=OpenAIChat(id="gpt-audio", modalities=["text"]))
    reply = agent.run(
        "Summarize the speaker’s main point in one sentence.",
        audio=[Audio(filepath=recording, format="mp3")],
    )
    reply.raise_for_status()
    print(reply.content)
