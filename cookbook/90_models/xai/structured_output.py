"""Turn a story idea into a typed movie script with xAI."""

from agno.agent import Agent
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


if __name__ == "__main__":
    from agno.models.xai.xai import xAI

    agent = Agent(
        model=xAI(id="grok-4.3"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    response = agent.run("Pitch a comedy about llamas ruling the world.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
