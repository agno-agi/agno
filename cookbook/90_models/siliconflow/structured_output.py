"""Parse a movie script from Siliconflow JSON mode."""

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
        "--region",
        required=True,
        choices=["global", "china"],
        help="Match the account that issued your API key.",
    )
    args = parser.parse_args()

    from agno.models.siliconflow import Siliconflow

    endpoint = (
        "https://api.siliconflow.com/v1"
        if args.region == "global"
        else "https://api.siliconflow.cn/v1"
    )
    agent = Agent(
        model=Siliconflow(id="openai/gpt-oss-120b", base_url=endpoint),
        use_json_mode=True,
        output_schema=MovieScript,
        instructions="Write a movie script and return a JSON object matching the schema.",
    )

    response = agent.run("Set a mystery in New York.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
