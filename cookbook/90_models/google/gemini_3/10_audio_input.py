"""Compare a recording's transcript with a one-sentence summary."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Audio
from agno.models.google import Gemini

if __name__ == "__main__":
    sample = (
        Path(__file__).resolve().parents[3]
        / "07_knowledge/testing_resources/agno_description.mp3"
    )
    agent = Agent(name="Audio Analyst", model=Gemini(id="gemini-3.7-flash"))
    agent.print_response(
        "Transcribe the recording, marking speaker changes. Then summarize it in one sentence.",
        audio=[
            Audio(content=sample.read_bytes(), format="mp3", mime_type="audio/mpeg")
        ],
        stream=True,
    )
