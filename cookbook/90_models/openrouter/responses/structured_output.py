"""Turn a story idea into a typed movie script with OpenRouter Responses."""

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
    from agno.models.openrouter import OpenRouterResponses

    agent = Agent(
        model=OpenRouterResponses(id="openai/gpt-oss-20b", reasoning={"enabled": True}),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    result = agent.run("New York")
    result.raise_for_status()
    if not isinstance(result.content, MovieScript):
        raise ValueError("OpenRouter did not return a valid MovieScript.")
    print(result.content.model_dump_json(indent=2))
