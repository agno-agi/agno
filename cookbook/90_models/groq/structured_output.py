"""Parse a movie script from Groq JSON mode."""

from agno.agent import Agent
from agno.models.groq import Groq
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
        model=Groq(id="openai/gpt-oss-120b"),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    response = agent.run("New York")
    if not isinstance(response.content, MovieScript):
        raise RuntimeError(f"Expected a movie script, got {response.content}")
    print(response.content.model_dump_json(indent=2))
