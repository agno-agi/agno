"""Compare movie script output modes with LiteLLM in two requests."""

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
    from agno.models.litellm import LiteLLM

    json_mode_agent = Agent(
        model=LiteLLM(
            id="openai/gpt-6.1-terra",
            temperature=None,
            top_p=None,
            supports_native_structured_outputs=True,
        ),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    structured_output_agent = Agent(
        model=LiteLLM(
            id="openai/gpt-6.1-terra",
            temperature=None,
            top_p=None,
            supports_native_structured_outputs=True,
        ),
        output_schema=MovieScript,
        structured_outputs=True,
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
