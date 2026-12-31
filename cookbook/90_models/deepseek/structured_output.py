"""Ask DeepSeek for a movie pitch and validate the JSON locally."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.deepseek import DeepSeek
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="A three-sentence plot summary.")
    ending: str


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--adapter-default",
        action="store_true",
        help="Let Agno choose the response format for this model.",
    )
    args = parser.parse_args()

    agent = Agent(
        model=DeepSeek(id="deepseek-v4-flash"),
        output_schema=MovieScript,
        use_json_mode=not args.adapter_default,
    )
    result = agent.run("Pitch an original mystery set in New York with a happy ending.")
    result.raise_for_status()
    if not isinstance(result.content, MovieScript):
        raise ValueError("Expected a movie pitch matching MovieScript.")
    print(result.content.model_dump_json(indent=2))
