"""Compare movie script output modes with Cerebras in two requests."""

from agno.agent import Agent
from agno.models.cerebras import Cerebras
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


if __name__ == "__main__":
    structured_output_agent = Agent(
        model=Cerebras(id="gpt-oss-120b"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    guided_output_agent = Agent(
        model=Cerebras(id="gpt-oss-120b", strict_output=False),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    print("Strict output")
    structured_output_agent.print_response("New York")

    print("Guided output")
    guided_output_agent.print_response("New York")
