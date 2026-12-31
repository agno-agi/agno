"""Parse a movie script from CometAPI JSON mode."""

from agno.agent import Agent
from pydantic import BaseModel


class MovieScript(BaseModel):
    setting: str
    protagonist: str
    antagonist: str
    plot: str
    genre: str
    scenes: list[str]


if __name__ == "__main__":
    from agno.models.cometapi import CometAPI

    agent = Agent(
        model=CometAPI(id="gpt-5.2"),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    response = agent.run("Set a mystery in New York.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
