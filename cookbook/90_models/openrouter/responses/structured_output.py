"""Turn a story idea into a typed movie script with OpenRouter Responses."""

from agno.agent import Agent
from agno.models.openrouter import OpenRouterResponses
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
        model=OpenRouterResponses(id="openai/gpt-oss-20b", reasoning={"enabled": True}),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    agent.print_response("New York")
