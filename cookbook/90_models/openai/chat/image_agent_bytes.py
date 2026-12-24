"""Write alt text for a local JPEG using its bytes."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path, help="A local JPEG photo")
    photo = parser.parse_args().photo
    if (
        not photo.is_file()
        or photo.suffix.lower() not in {".jpg", ".jpeg"}
        or not photo.stat().st_size
    ):
        parser.error("Provide a nonempty local JPEG file.")

    agent = Agent(model="openai:gpt-6.1-terra")
    reply = agent.run(
        "Write one sentence of alt text for this photo. Focus on what is visible.",
        images=[
            Image(content=photo.read_bytes(), format="jpeg", mime_type="image/jpeg")
        ],
    )
    reply.raise_for_status()
    print(reply.content)
