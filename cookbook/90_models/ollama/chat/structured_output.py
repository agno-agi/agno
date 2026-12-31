"""Turn a story idea into a typed movie script with Ollama."""

from os import getenv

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
    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    from agno.models.ollama import Ollama

    agent = Agent(
        model=Ollama(host="http://localhost:11434", id="llama3.2"),
        instructions="Write a movie script based on the user's story idea.",
        output_schema=MovieScript,
    )

    response = agent.run("Set a mystery in New York.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
