"""Transcribe a short MP3 recording and label each speaker."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.media import Audio


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "recording",
        nargs="?",
        type=Path,
        help="Path to a short MP3 recording.",
    )
    recording = parser.parse_args().recording
    if recording is None:
        recording = (
            Path(__file__).resolve().parents[2]
            / "11_knowledge/testing_resources/agno_description.mp3"
        )
    if not recording.is_file() or recording.suffix.lower() != ".mp3":
        parser.error("Provide a path to an existing MP3 file.")

    from agno.models.google import Gemini

    agent = Agent(model=Gemini(id="gemini-3.5-flash"))
    agent.print_response(
        "Transcribe the recording verbatim. Label each voice Speaker A, Speaker B "
        "and so on. Mark any unclear words as [inaudible].",
        audio=[Audio(content=recording.read_bytes(), mime_type="audio/mpeg")],
        stream=True,
    )


if __name__ == "__main__":
    main()
