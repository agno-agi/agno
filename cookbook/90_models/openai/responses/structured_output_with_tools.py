"""Use a web search to ground a typed movie script in a real location."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.websearch import WebSearchTools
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
        model=OpenAIResponses(id="gpt-5-mini"),
        tools=[WebSearchTools()],
        output_schema=MovieScript,
        instructions="Search for a real landmark in the given city and set the movie there.",
    )

    agent.print_response("New York", stream=True)
