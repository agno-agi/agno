"""Turn a story idea into a typed movie script with Fireworks."""

from agno.agent import Agent
from agno.models.fireworks import Fireworks
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


if __name__ == "__main__":
    agent = Agent(
        model=Fireworks(id="accounts/fireworks/models/llama-v3p1-405b-instruct"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    response = agent.run("New York")
    if not isinstance(response.content, MovieScript):
        raise RuntimeError(f"Expected a movie script, got {response.content}")
    print(response.content.model_dump_json(indent=2))
