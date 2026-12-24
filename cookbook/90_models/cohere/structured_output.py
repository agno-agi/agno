"""Generate two typed movie scripts with Cohere using different execution modes."""

import asyncio

from agno.agent import Agent
from agno.models.cohere import Cohere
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
        model=Cohere(id="command-a-03-2025"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    print("Synchronous result")
    response = agent.run("New York")
    if not isinstance(response.content, MovieScript):
        raise RuntimeError(f"Expected a movie script, got {response.content}")
    print(response.content.model_dump_json(indent=2))

    print("Async result")
    asyncio.run(
        agent.aprint_response("Find a cool movie idea about London and write it.")
    )
