"""Generate two typed movie scripts with Cohere using different execution modes."""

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
    from agno.models.cohere import Cohere

    agent = Agent(
        model=Cohere(id="command-a-03-2025"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    print("Synchronous result")
    print_script(agent.run("Set a mystery in New York."))
    print("Asynchronous result")
    print_script(asyncio.run(agent.arun("Set a mystery in London.")))
