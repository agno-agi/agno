"""Turn a story idea into a typed movie script with Llama via the OpenAI-compatible API."""

from agno.agent import Agent
from agno.models.meta import LlamaOpenAI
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
        model=LlamaOpenAI(id="Llama-4-Maverick-17B-128E-Instruct-FP8", temperature=0.1),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    agent.print_response("New York")
