"""Turn a story idea into a typed movie script with DashScope."""

from agno.agent import Agent
from agno.models.dashscope import DashScope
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
        model=DashScope(id="qwen-plus"),
        output_schema=MovieScript,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    agent.print_response(
        "Create a movie script about llamas ruling the world. "
        "Return the title, setting, genre, character names, plot and ending as JSON."
    )
