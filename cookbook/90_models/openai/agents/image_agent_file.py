"""Compare automatic and explicit MIME types for the same local JPEG."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path, help="A JPEG photo to describe")
    photo = parser.parse_args().photo
    if not photo.is_file() or photo.suffix.lower() not in {".jpg", ".jpeg"}:
        parser.error("Provide the path to a local JPEG file.")

    agent = Agent(model="openai:gpt-6.1-terra")
    for label, image in (
        ("From the filename", Image(filepath=photo)),
        ("Explicit MIME type", Image(filepath=photo, mime_type="image/jpeg")),
    ):
        result = agent.run("Describe the main subject in one sentence.", images=[image])
        result.raise_for_status()
        print(f"{label}: {result.content}")
