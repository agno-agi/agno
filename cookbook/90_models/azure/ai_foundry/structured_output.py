"""Validate a movie pitch locally with the classic Azure AI Foundry adapter."""

from os import environ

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
    from agno.models.azure import AzureAIFoundry

    # This adapter uses the prompt to describe the schema and parses the response locally.
    agent = Agent(
        model=AzureAIFoundry(id=environ["AZURE_FOUNDRY_DEPLOYMENT"]),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    response = agent.run("Set a mystery in New York.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
