"""Turn a story idea into a typed movie script with IBM watsonx."""

from agno.agent import Agent
from agno.models.ibm import WatsonX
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
        model=WatsonX(id="mistralai/mistral-small-3-1-24b-instruct-2503"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    agent.print_response("New York")
