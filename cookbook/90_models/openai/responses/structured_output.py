"""Compare movie script output modes with OpenAI Responses in three requests."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


if __name__ == "__main__":
    json_mode_agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    structured_output_agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        output_schema=MovieScript,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    guided_output_agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", strict_output=False),
        output_schema=MovieScript,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    print("JSON mode")
    json_mode_agent.print_response("New York")

    print("Strict output")
    structured_output_agent.print_response("New York")

    print("Guided output")
    guided_output_agent.print_response("New York")
