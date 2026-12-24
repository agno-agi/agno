"""Ask a vision model in LM Studio to describe a photograph downloaded from Wikimedia."""

import httpx
from agno.agent import Agent
from agno.media import Image
from agno.models.lmstudio import LMStudio

if __name__ == "__main__":
    agent = Agent(model=LMStudio(id="llama3.2-vision"))
    response = httpx.get(
        "https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg",
        follow_redirects=True,
        timeout=30,
    )
    response.raise_for_status()

    agent.print_response(
        "Describe this image. Which landmark can you identify?",
        images=[Image(content=response.content, mime_type="image/jpeg")],
        stream=True,
    )
