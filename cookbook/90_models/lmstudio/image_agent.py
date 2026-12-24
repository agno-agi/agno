"""Ask a vision model in LM Studio to describe a photograph downloaded from Wikimedia."""

from argparse import ArgumentParser

import httpx
from agno.agent import Agent
from agno.media import Image
from agno.models.lmstudio import LMStudio

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default="llama3.2-vision",
        help="A vision model identifier from LM Studio.",
    )
    args = parser.parse_args()

    agent = Agent(model=LMStudio(id=args.model))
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
