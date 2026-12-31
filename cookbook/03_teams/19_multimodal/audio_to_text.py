"""Have a team transcribe a short recording and identify the main idea."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.media import Audio
from agno.team import Team

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "recording", nargs="?", type=Path, help="Path to a short MP3 file."
    )
    path = parser.parse_args().recording
    if path is None:
        path = (
            Path(__file__).resolve().parents[2]
            / "11_knowledge/assets/agno_description.mp3"
        )
    if not path.is_file() or path.stat().st_size == 0 or path.suffix.lower() != ".mp3":
        parser.error("Provide a nonempty MP3 file.")

    from agno.models.google import Gemini

    transcriber = Agent(
        name="Transcriber",
        model=Gemini(id="gemini-3.5-flash"),
        role="Transcribe the audio and label each speaker consistently.",
    )
    analyst = Agent(
        name="Analyst",
        model=Gemini(id="gemini-3.5-flash"),
        role="Identify the main idea and one supporting detail in the transcript.",
    )
    team = Team(
        model=Gemini(id="gemini-3.5-flash"),
        members=[transcriber, analyst],
        instructions="""\
When given a recording, ask the Transcriber for a transcript.
Send the transcript to the Analyst and return both results.
""",
    )
    team.print_response(
        "Transcribe this recording and summarize its main idea.",
        audio=[Audio(content=path.read_bytes(), mime_type="audio/mpeg")],
        stream=True,
    )
