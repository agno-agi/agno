"""Turn a story idea into a typed movie script with llmman."""

from agno.agent import Agent
from agno.models.llmman import Llmman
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
        model=Llmman(id="qwen3:0.6b-q4_K_M"),
        instructions="Turn the story idea into a short movie script.",
        output_schema=MovieScript,
    )

    response = agent.run("A New York subway conductor finds a ticket dated tomorrow.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise RuntimeError("The model did not return a valid MovieScript.")
    print(response.content.model_dump_json(indent=2))
