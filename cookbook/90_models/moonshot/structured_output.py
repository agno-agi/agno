"""Write a Kimi movie pitch with native schema enforcement or JSON mode."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.moonshot import MoonShot
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str = Field(description="Movie title")
    setting: str = Field(description="A specific location in the requested city")
    genre: str
    characters: list[str] = Field(description="Names of the main characters")
    storyline: str = Field(description="The plot in three sentences")
    ending: str = Field(description="How the mystery is solved")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json-mode",
        action="store_true",
        help="Request a JSON object and validate it locally.",
    )
    args = parser.parse_args()

    agent = Agent(
        model=MoonShot(id="kimi-k3", reasoning_effort="low"),
        output_schema=MovieScript,
        use_json_mode=args.json_mode,
    )
    run = agent.run("Pitch a mystery set in New York about a missing subway map.")
    run.raise_for_status()
    if not isinstance(run.content, MovieScript):
        raise ValueError("Expected a movie pitch matching the schema.")
    print(run.content.model_dump_json(indent=2))
