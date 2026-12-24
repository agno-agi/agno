"""Compare movie script output modes with Azure AI Foundry in two requests."""

from agno.agent import Agent
from agno.models.azure import AzureAIFoundry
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
        model=AzureAIFoundry(id="gpt-5.6-luna"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    guided_output_agent = Agent(
        model=AzureAIFoundry(id="gpt-5.6-luna", strict_output=False),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    print("Strict output")
    structured_output_agent.print_response("New York")

    print("Guided output")
    guided_output_agent.print_response("New York")
