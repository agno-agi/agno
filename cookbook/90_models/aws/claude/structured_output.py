"""Turn a story idea into a typed movie script with Claude."""

from agno.agent import Agent
from agno.models.aws import Claude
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
        model=Claude(id="global.anthropic.claude-sonnet-4-5-20250929-v1:0"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    agent.print_response("New York. Be brief.")
