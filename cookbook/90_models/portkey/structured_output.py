"""Turn a story idea into a typed movie script with Portkey.

Replace the integration slug in the model ID with your own Portkey integration."""

from agno.agent import Agent
from agno.models.portkey import Portkey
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
        model=Portkey(id="@first-integrati-707071/gpt-5-nano"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    agent.print_response("New York")
