"""Transcribe a recording from MP3 bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Audio
from agno.models.google import Gemini

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    audio_path = cookbook / "07_knowledge/testing_resources/agno_description.mp3"

    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    agent.print_response(
        "Transcribe this recording and summarize the main idea in one sentence.",
        audio=[
            Audio(content=audio_path.read_bytes(), format="mp3", mime_type="audio/mpeg")
        ],
    )
