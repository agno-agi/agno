"""Identify a public landmark and search for a recent update about it."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.xai import xAI
from agno.tools.websearch import WebSearchTools

agent = Agent(
    model=xAI(id="grok-4.5"),
    tools=[WebSearchTools(include_tools=["web_search"])],
    instructions="""\
Identify the landmark in the photo. If you are unsure, say so and stop.
Search by landmark name and give one dated update with a source link.
""",
)

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--jpeg", type=Path, help="Send a local JPEG of a public landmark to xAI."
    )
    photo = parser.parse_args().jpeg
    if photo is None:
        image = Image(
            url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
        )
    else:
        if not photo.is_file() or photo.suffix.lower() not in {".jpg", ".jpeg"}:
            parser.error("Choose an existing JPEG photo.")
        image = Image(content=photo.read_bytes(), format="jpeg", mime_type="image/jpeg")

    agent.print_response("What's new at this landmark?", images=[image], stream=True)
