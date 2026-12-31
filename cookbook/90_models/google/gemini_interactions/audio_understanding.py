"""Describe a short MP3 clip using the Interactions API."""

from agno.agent import Agent
from agno.media import Audio
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(id="gemini-3.7-flash"),
    )

    result = agent.run(
        "Describe what you hear in this audio clip.",
        audio=[
            Audio(
                url="https://download.samplelib.com/mp3/sample-3s.mp3",
                mime_type="audio/mpeg",
            )
        ],
    )
    result.raise_for_status()
    print(result.content)
