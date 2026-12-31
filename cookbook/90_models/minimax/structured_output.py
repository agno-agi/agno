"""Request a JSON movie pitch from MiniMax and validate it with Pydantic."""

import json
from argparse import ArgumentParser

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
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json-mode",
        action="store_true",
        help="Request JSON object mode on endpoints that support it.",
    )
    args = parser.parse_args()

    from agno.models.minimax import MiniMax

    # The default works without provider-side JSON format controls.
    instructions = "Write a short movie pitch."
    if not args.json_mode:
        instructions += " Return only JSON matching this schema. " + json.dumps(
            MovieScript.model_json_schema()
        )

    agent = Agent(
        model=MiniMax(id="MiniMax-M3", extra_body={"thinking": {"type": "disabled"}}),
        instructions=instructions,
        output_schema=MovieScript if args.json_mode else None,
        use_json_mode=args.json_mode,
    )
    response = agent.run("Set a mystery in New York.")
    response.raise_for_status()
    if isinstance(response.content, MovieScript):
        script = response.content
    elif isinstance(response.content, str):
        script = MovieScript.model_validate_json(response.content)
    else:
        raise ValueError("Expected a JSON movie pitch.")
    print(script.model_dump_json(indent=2))
