"""Use a real landmark as the setting for a typed movie pitch."""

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
    parser.add_argument(
        "--model", default="mistral-large-latest", help="Mistral model ID"
    )
    args = parser.parse_args()

    from agno.models.mistral import MistralChat
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=MistralChat(id=args.model),
        tools=[WebSearchTools(include_tools=["web_search"])],
        output_schema=MovieScript,
        instructions="""\
Find a real landmark in the requested city.
Use it as the setting for the movie pitch.
""",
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
