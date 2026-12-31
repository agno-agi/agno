"""Use a web search to ground a typed movie script in a real location."""

from agno.agent import Agent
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
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools(include_tools=["web_search"])],
        output_schema=MovieScript,
        instructions="Search for a real landmark in the given city and set the movie there.",
    )

    response = agent.run("New York")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
