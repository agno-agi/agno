"""Generate two typed movie scripts with Mistral using different execution modes."""

import asyncio

from agno.agent import Agent
from agno.run.agent import RunOutput
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


def print_script(response: RunOutput) -> None:
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))


if __name__ == "__main__":
    from agno.models.mistral import MistralChat
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=MistralChat(id="mistral-large-latest"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        output_schema=MovieScript,
        instructions="Find a real landmark in the requested city and use it as the setting for a movie pitch.",
    )

    print("Synchronous result")
    print_script(agent.run("Set a mystery in New York."))
    print("Asynchronous result")
    print_script(asyncio.run(agent.arun("Set a mystery in London.")))
