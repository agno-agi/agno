"""Turn a New York mystery into a typed movie pitch with Heabsy."""

from agno.agent import Agent
from agno.models.heabsy import Heabsy
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str = Field(description="Movie title")
    setting: str = Field(description="A specific location in the requested city")
    genre: str
    characters: list[str] = Field(description="Names of the main characters")
    storyline: str = Field(description="The plot in three sentences")
    ending: str = Field(description="How the mystery is solved")


if __name__ == "__main__":
    agent = Agent(
        model=Heabsy(id="qwen38"),
        output_schema=MovieScript,
    )
    run = agent.run("Pitch a mystery set in New York about a missing subway map.")
    run.raise_for_status()
    if not isinstance(run.content, MovieScript):
        raise ValueError("Expected a movie pitch matching the schema.")
    print(run.content.model_dump_json(indent=2))
