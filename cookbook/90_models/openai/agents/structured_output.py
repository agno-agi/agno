"""Turn a story idea into a typed film pitch using one of three output modes."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from pydantic import BaseModel


class MoviePitch(BaseModel):
    title: str
    setting: str
    characters: list[str]
    storyline: str


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=["strict", "guided", "json"], default="strict"
    )
    mode = parser.parse_args().mode

    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", strict_output=mode == "strict"),
        output_schema=MoviePitch,
        use_json_mode=mode == "json",
    )
    reply = agent.run(
        "Pitch a mystery set in a New York subway station with two main characters."
    )
    reply.raise_for_status()
    if not isinstance(reply.content, MoviePitch):
        raise ValueError("The reply did not match the movie pitch schema.")

    pitch = reply.content
    print(pitch.title, "set in", pitch.setting)
    print("Characters", ", ".join(pitch.characters))
    print(pitch.storyline)
