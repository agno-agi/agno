"""Generate two typed movie scripts with Claude using different execution modes."""

from agno.agent import Agent
from agno.models.vertexai.claude import Claude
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
        model=Claude(id="claude-sonnet-4@20250514"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    print("Synchronous result")
    response = agent.run("New York")
    if not isinstance(response.content, MovieScript):
        raise RuntimeError(f"Expected a movie script, got {response.content}")
    print(response.content.model_dump_json(indent=2))

    print("Streaming result")
    agent.print_response("New York", stream=True)
