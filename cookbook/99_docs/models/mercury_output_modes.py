"""Request a movie pitch from Mercury 2 using JSON mode or JSON Schema."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.inception import Inception
from pydantic import BaseModel


class MoviePitch(BaseModel):
    title: str
    setting: str
    characters: list[str]
    plot: str


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--schema",
        action="store_true",
        help="Request native JSON Schema on an endpoint that supports it.",
    )
    args = parser.parse_args()

    agent = Agent(
        model=Inception(id="mercury-2", supports_native_structured_outputs=args.schema),
        output_schema=MoviePitch,
        use_json_mode=not args.schema,
    )

    reply = agent.run("Pitch a mystery set in New York. Return a JSON object.")
    reply.raise_for_status()
    if not isinstance(reply.content, MoviePitch):
        raise ValueError("The response did not match MoviePitch.")
    print(reply.content.model_dump_json(indent=2))
