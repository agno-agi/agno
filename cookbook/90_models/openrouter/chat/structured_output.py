"""Compare movie script output modes with OpenRouter in two requests."""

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
    from agno.models.openrouter import OpenRouter

    json_mode_agent = Agent(
        model=OpenRouter(id="openai/gpt-5.6-luna"),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    structured_output_agent = Agent(
        model=OpenRouter(id="openai/gpt-5.6-luna"),
        output_schema=MovieScript,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    for label, agent in [
        ("JSON mode", json_mode_agent),
        ("Structured output", structured_output_agent),
    ]:
        print(label)
        response = agent.run("Set a mystery in New York.")
        response.raise_for_status()
        if not isinstance(response.content, MovieScript):
            raise ValueError("Expected a movie script matching the schema.")
        print(response.content.model_dump_json(indent=2))
