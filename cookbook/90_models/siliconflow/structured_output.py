"""Parse a movie script from Siliconflow JSON mode."""

from agno.agent import Agent
from agno.models.siliconflow import Siliconflow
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
        model=Siliconflow(id="openai/gpt-oss-120b"),
        use_json_mode=True,
        output_schema=MovieScript,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    response = agent.run("New York")
    if not isinstance(response.content, MovieScript):
        raise RuntimeError(f"Expected a movie script, got {response.content}")
    print(response.content.model_dump_json(indent=2))
