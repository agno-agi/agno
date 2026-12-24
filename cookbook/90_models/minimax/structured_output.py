"""Request a JSON movie pitch from MiniMax and validate it with Pydantic."""

import json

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
    from agno.models.minimax import MiniMax

    # Ask for plain JSON without relying on provider-side schema enforcement.
    agent = Agent(
        model=MiniMax(id="MiniMax-M3", extra_body={"thinking": {"type": "disabled"}}),
        instructions="Return only a JSON movie pitch matching this schema. "
        + json.dumps(MovieScript.model_json_schema()),
    )
    response = agent.run("Set a mystery in New York.")
    response.raise_for_status()
    if not isinstance(response.content, str):
        raise ValueError("Expected JSON text.")
    script = MovieScript.model_validate_json(response.content)
    print(script.model_dump_json(indent=2))
