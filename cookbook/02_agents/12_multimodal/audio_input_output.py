"""Save a spoken summary of a short WAV recording."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.media import Audio
from agno.models.openai import OpenAIChat
from agno.utils.audio import write_audio_to_file


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "recording",
        nargs="?",
        type=Path,
        help="Path to a short WAV recording.",
    )
    recording = parser.parse_args().recording
    if recording is None:
        recording = (
            Path(__file__).resolve().parents[2]
            / "11_knowledge/testing_resources/agno_description.wav"
        )
    if not recording.is_file() or recording.suffix.lower() != ".wav":
        parser.error("Provide a path to an existing WAV file.")

    # Audio output with a voice and format requires the Chat Completions API.
    agent = Agent(
        model=OpenAIChat(
            id="gpt-audio",
            modalities=["text", "audio"],
            audio={"voice": "sage", "format": "wav"},
        ),
    )
    response = agent.run(
        "Summarize this recording in one spoken sentence.",
        audio=[Audio(content=recording.read_bytes(), format="wav")],
    )
    if response.content:
        print(response.content)
    if not response.response_audio or not response.response_audio.content:
        print("No audio returned.")
        return

    # Give each reply a fresh filename so reruns keep previous recordings.
    with NamedTemporaryFile(
        prefix="reply-", suffix=".wav", dir=".", delete=False
    ) as output:
        filename = output.name
    write_audio_to_file(audio=response.response_audio.content, filename=filename)
    print(f"Saved the spoken reply to {filename}")


if __name__ == "__main__":
    main()
