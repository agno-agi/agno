"""Get a typed movie pitch from a local picture."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.media import Image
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
    path = parser.parse_args().image or (
        Path(__file__).resolve().parents[2]
        / "11_knowledge/assets/restaurant_invoice.jpeg"
    )
    if (
        not path.is_file()
        or not path.stat().st_size
        or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}
    ):
        parser.error("Provide an existing, nonempty JPEG or PNG file.")

    agent = Agent(model="openai:gpt-6.1-terra", output_schema=MovieScript)
    result = agent.run(
        "Pitch a mystery movie inspired by the details in this picture.",
        images=[Image(filepath=path)],
    )
    result.raise_for_status()
    if not isinstance(result.content, MovieScript):
        raise SystemExit("Expected a structured movie pitch.")
    print(result.content.model_dump_json(indent=2))
