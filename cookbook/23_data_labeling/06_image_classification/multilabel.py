"""Assign any subset of N tags to an image. Useful for scene tagging and
content categorization.
"""

from typing import List, Literal

from agno.agent import Agent
from agno.media import Image
from pydantic import BaseModel, Field

SceneTag = Literal[
    "outdoor",
    "indoor",
    "daytime",
    "nighttime",
    "people",
    "vehicle",
    "nature",
    "architecture",
]


class Tagging(BaseModel):
    tags: List[SceneTag] = Field(
        ..., description="All scene tags that apply; empty if none"
    )


instructions = """\
Tag the image with every scene attribute that clearly applies. Include a
tag only if it is unambiguously present in the image - skip tags that are
inferred or implied.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=Tagging,
    )
    samples = [
        "https://agno-public.s3.amazonaws.com/images/krakow_mariacki.jpg",
        "https://storage.googleapis.com/generativeai-downloads/images/generated_elephants_giraffes_zebras_sunset.jpg",
    ]
    for url in samples:
        run = agent.run("Tag this image.", images=[Image(url=url)])
        run.raise_for_status()
        if not isinstance(run.content, Tagging):
            raise ValueError("Expected a Tagging result.")
        print(url)
        print(run.content.model_dump_json(indent=2))
