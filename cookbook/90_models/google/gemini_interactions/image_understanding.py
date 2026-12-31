"""Describe an image from its URL using the Interactions API."""

from agno.agent import Agent
from agno.media import Image
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(id="gemini-3.7-flash"),
    )

    result = agent.run(
        "What do you see in this image? Describe it in detail.",
        images=[
            Image(url="https://picsum.photos/id/237/400/300", mime_type="image/jpeg")
        ],
    )
    result.raise_for_status()
    print(result.content)
