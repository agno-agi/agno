"""Compare JSON mode and two JSON Schema settings with a typed movie pitch."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.utils import get_model
from pydantic import BaseModel, Field


class Rating(BaseModel):
    story: int = Field(description="Rate the story from one to ten.")
    acting: int = Field(description="Rate the acting potential from one to ten.")


class MoviePitch(BaseModel):
    title: str
    setting: str
    characters: list[str]
    storyline: str
    rating: Rating


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("strict", "guided", "json"), default="strict"
    )
    mode = parser.parse_args().mode

    model = get_model("openai-chat:gpt-5.4-mini")
    if model is None or not hasattr(model, "strict_output"):
        raise RuntimeError("Choose a model with a strict_output setting.")
    model.strict_output = mode == "strict"
    agent = Agent(
        model=model,
        output_schema=MoviePitch,
        use_json_mode=mode == "json",
    )
    reply = agent.run("Pitch a New York mystery with two main characters.")
    reply.raise_for_status()
    if not isinstance(reply.content, MoviePitch):
        raise ValueError("The response did not match the movie pitch schema.")
    print(reply.content.model_dump_json(indent=2))
