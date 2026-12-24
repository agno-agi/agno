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
            id="openai/gpt-5.6-luna", supports_native_structured_outputs=True
        ),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    structured_output_agent = Agent(
        model=LiteLLM(
            id="openai/gpt-5.6-luna", supports_native_structured_outputs=True
        ),
        output_schema=MovieScript,
        structured_outputs=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    print("JSON mode")
    json_mode_agent.print_response("New York")

    print("Structured output")
    structured_output_agent.print_response("New York")
