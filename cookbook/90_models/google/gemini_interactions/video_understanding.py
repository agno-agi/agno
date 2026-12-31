"""Describe a short MP4 clip using the Interactions API."""

from agno.agent import Agent
from agno.media import Video
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(id="gemini-3.7-flash"),
    )

    result = agent.run(
        "Describe what happens in this video.",
        videos=[
            Video(
                url="https://download.samplelib.com/mp4/sample-5s.mp4",
                mime_type="video/mp4",
            )
        ],
    )
    result.raise_for_status()
    print(result.content)
