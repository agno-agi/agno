"""Identify a landmark from JPEG bytes and search for a dated news story."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "photo", type=Path, help="A JPEG of a public landmark to share with Meta."
    )
    photo = parser.parse_args().photo
    if not photo.is_file() or photo.suffix.lower() not in {".jpg", ".jpeg"}:
        parser.error("Choose an existing JPEG photo.")

    content = photo.read_bytes()
    if not content.startswith(b"\xff\xd8\xff"):
        parser.error("Expected a JPEG image.")

    from agno.models.meta import Llama
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Llama(id="Llama-4-Maverick-17B-128E-Instruct-FP8"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        instructions="""\
Identify the landmark. If you are unsure, say so and stop.
Search by landmark name and cite a recent news story with a date and a link.
""",
    )
    agent.print_response(
        "What's new at this landmark?",
        images=[Image(content=content, format="jpeg", mime_type="image/jpeg")],
        stream=True,
    )
