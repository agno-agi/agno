"""Identify a landmark in a photograph and check the answer with Google Search."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.google import Gemini

image_agent = Agent(
    name="Image Analyst",
    model=Gemini(id="gemini-3.7-flash", search=True),
)

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path, help="A landmark photo you can share")
    photo = parser.parse_args().photo
    if not photo.is_file():
        parser.error("Choose an existing photograph.")

    image_agent.print_response(
        "Identify the landmark from visible clues. If confident, use Google Search "
        "to find its official website. Distinguish observations from search results.",
        images=[Image(filepath=photo)],
        stream=True,
    )
