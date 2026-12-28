"""Turn a team’s visual notes into a typed movie pitch."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.team import Team
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    characters: list[str]
    storyline: str = Field(
        description="A three-sentence mystery with a surprise ending."
    )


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
Pass the clues to the Writer and return a movie pitch.
""",
        output_schema=MovieScript,
    )
    result = team.run(
        "Pitch a mystery movie inspired by the details in this picture.",
        images=[Image(filepath=path)],
    )
    result.raise_for_status()
    if not isinstance(result.content, MovieScript):
        raise SystemExit("Expected a structured movie pitch.")
    print(result.content.model_dump_json(indent=2))
