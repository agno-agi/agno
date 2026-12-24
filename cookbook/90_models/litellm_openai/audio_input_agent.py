"""Transcribe a recording from MP3 bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Audio

if __name__ == "__main__":
    from agno.models.litellm import LiteLLMOpenAI

    cookbook = Path(__file__).resolve().parents[2]
    audio_path = cookbook / "11_knowledge/testing_resources/agno_description.mp3"

    agent = Agent(
        model=LiteLLMOpenAI(id="gpt-audio", base_url="http://127.0.0.1:4000/v1")
    )

    agent.print_response(
        "Transcribe this recording and summarize the main idea in one sentence.",
        audio=[
            Audio(content=audio_path.read_bytes(), format="mp3", mime_type="audio/mpeg")
        ],
        stream=True,
    )
