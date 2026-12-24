"""Validate a movie script from Claude on Vertex AI, optionally showing run events."""

from argparse import ArgumentParser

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
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream",
        action="store_true",
        help="Show agent events before the final result.",
    )
    args = parser.parse_args()

    from agno.models.vertexai.claude import Claude

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    if not args.stream:
        print_script(agent.run("Set a mystery in New York."))
    else:
        # Agno streams run events, then validates the complete movie script.
        for event in agent.run(
            "Set a mystery in London.",
            stream=True,
            stream_events=True,
            yield_run_output=True,
        ):
            if isinstance(event, RunStartedEvent):
                print("Started writing the script")
            elif isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content or "The run failed.")
            elif isinstance(event, RunOutput):
                print_script(event)
                break
        else:
            raise RuntimeError("No final script was returned.")
