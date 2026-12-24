"""Turn a story idea into a typed movie script with Amazon Bedrock."""

from agno.agent import Agent
from agno.models.aws import AwsBedrock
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
        model=AwsBedrock(id="us.anthropic.claude-3-5-haiku-20241022-v1:0"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    agent.print_response("New York")
