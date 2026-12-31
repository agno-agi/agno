"""Interpret the tone of a recording and ask for supporting quotes."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Audio
from agno.team import Team

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "recording", nargs="?", type=Path, help="Path to a short WAV file."
    )
    path = parser.parse_args().recording
    if path is None:
        path = (
            Path(__file__).resolve().parents[2]
            / "11_knowledge/assets/agno_description.wav"
        )
    if not path.is_file() or path.stat().st_size == 0 or path.suffix.lower() != ".wav":
        parser.error("Provide a nonempty WAV file.")

    from agno.models.google import Gemini

    transcriber = Agent(
        name="Transcriber",
        model=Gemini(id="gemini-3.5-flash"),
        role="Transcribe the audio and label each speaker consistently.",
    )
    analyst = Agent(
        name="Analyst",
        model=Gemini(id="gemini-3.5-flash"),
        role="Describe the tone of each speaker. Quote evidence and flag uncertainty.",
    )
    team = Team(
        model=Gemini(id="gemini-3.5-flash"),
        members=[transcriber, analyst],
        db=InMemoryDb(),
        add_history_to_context=True,
        instructions="""\
When given a recording, ask the Transcriber for a transcript.
Send the transcript to the Analyst and return both results.
Use the conversation history for follow-up questions.
""",
    )
    team.print_response(
        "Transcribe this recording and describe each speaker’s tone.",
        audio=[Audio(content=path.read_bytes(), mime_type="audio/wav")],
        stream=True,
    )
    team.print_response("Which phrases best support that interpretation?", stream=True)
