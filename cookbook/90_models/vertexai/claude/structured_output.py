"""Generate two typed movie scripts with Claude using different execution modes."""

from agno.agent import Agent
from agno.run.agent import RunErrorEvent, RunOutput, RunStartedEvent
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


def print_script(response: RunOutput) -> None:
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))


if __name__ == "__main__":
    from agno.models.vertexai.claude import Claude

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    print("Synchronous result")
    print_script(agent.run("Set a mystery in New York."))

    # Agno streams run events and validates the complete script before returning it.
    for event in agent.run(
        "Set a mystery in London.",
        stream=True,
        stream_events=True,
        yield_run_output=True,
    ):
        if isinstance(event, RunStartedEvent):
            print("Started the second script")
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "The second run failed.")
        elif isinstance(event, RunOutput):
            print_script(event)
            break
    else:
        raise RuntimeError("No final script was returned.")
