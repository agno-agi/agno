"""Parse a movie script from CometAPI JSON mode."""

from agno.agent import Agent
from agno.models.cometapi import CometAPI
from pydantic import BaseModel


class MovieScript(BaseModel):
    setting: str
    protagonist: str
    antagonist: str
    plot: str
    genre: str
    scenes: list[str]


if __name__ == "__main__":
    agent = Agent(
        model=CometAPI(id="gpt-5.2"),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    agent.print_response("Generate a movie script about a time-traveling detective")
