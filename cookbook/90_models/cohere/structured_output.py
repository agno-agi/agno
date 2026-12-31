"""Ask Cohere for one typed movie pitch and print the validated fields."""

import asyncio
from argparse import ArgumentParser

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
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    from agno.models.cohere import Cohere

    agent = Agent(
        model=Cohere(id="command-a-03-2025"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )
    prompt = "Set a mystery in New York."
    if args.use_async:
        response = asyncio.run(agent.arun(prompt))
    else:
        response = agent.run(prompt)
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
