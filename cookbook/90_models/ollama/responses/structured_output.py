"""Turn a story idea into a typed movie script with Ollama Responses."""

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
    from agno.models.ollama import OllamaResponses

    agent = Agent(
        model=OllamaResponses(
            id="gpt-oss:20b", host="http://localhost:11434", api_key=None
        ),
        instructions="Write a movie script based on the user's story idea.",
        output_schema=MovieScript,
    )

    response = agent.run("Set a mystery in New York.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
