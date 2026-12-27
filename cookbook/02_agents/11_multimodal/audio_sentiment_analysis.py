"""Ask Gemini how a recording sounds, then ask which words support its interpretation."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Audio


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

    from agno.models.google import Gemini

    agent = Agent(
        model=Gemini(id="gemini-3.5-flash"),
        db=InMemoryDb(),
        add_history_to_context=True,
    )
    agent.print_response(
        "Describe the tone of each speaker in this recording. Use Speaker A, "
        "Speaker B and so on when there are multiple voices. Note any uncertainty.",
        audio=[Audio(content=recording.read_bytes(), mime_type="audio/wav")],
        stream=True,
    )
    agent.print_response(
        "Which phrases support your interpretation? Quote one example per speaker.",
        stream=True,
    )


if __name__ == "__main__":
    main()
