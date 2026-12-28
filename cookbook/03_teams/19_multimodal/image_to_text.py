"""Have an analyst find clues in a picture and a writer turn them into a mystery."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.team import Team

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, help="A local JPEG or PNG.")
    path = parser.parse_args().image
    if path is None:
        path = (
            Path(__file__).resolve().parents[2]
            / "11_knowledge/assets/restaurant_invoice.jpeg"
        )
    if (
        not path.is_file()
        or path.stat().st_size == 0
        or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}
    ):
        parser.error("Provide a nonempty JPEG or PNG file.")

    analyst = Agent(
        name="Image Analyst",
        model="openai:gpt-6.1-terra",
        role="Pick two visible details that could be clues in a mystery.",
    )
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Turn the clues into a three-sentence mystery with a surprise ending.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[analyst, writer],
        instructions="""\
Ask the Image Analyst to find clues in the picture.
Pass the clues to the Writer and return the finished story.
""",
    )

    team.print_response(
        "Write a three-sentence mystery inspired by this picture.",
        images=[Image(filepath=path)],
        stream=True,
    )
