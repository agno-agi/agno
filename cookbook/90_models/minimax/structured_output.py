"""Parse a movie script from MiniMax JSON mode."""

from agno.agent import Agent
from agno.models.minimax import MiniMax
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
        model=MiniMax(id="MiniMax-M3"),
        output_schema=MovieScript,
        use_json_mode=True,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    agent.print_response("New York")
