"""Parse a movie script from Together JSON mode."""

from agno.agent import Agent
from agno.models.together import Together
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
        model=Together(id="meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo"),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    agent.print_response("New York")
