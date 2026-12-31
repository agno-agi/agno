"""Classify one image using a fixed set of scene labels."""

from argparse import ArgumentParser
from typing import Literal

from agno.agent import Agent
from agno.media import Image
from pydantic import BaseModel


class Classification(BaseModel):
    label: Literal["wildlife", "landscape", "sports", "architecture", "other"]


SAMPLES = {
    "animals": "https://storage.googleapis.com/generativeai-downloads/images/generated_elephants_giraffes_zebras_sunset.jpg",
    "gallery1": "https://www.gstatic.com/webp/gallery/1.jpg",
    "gallery2": "https://www.gstatic.com/webp/gallery/2.jpg",
    "krakow": "https://agno-public.s3.amazonaws.com/images/krakow_mariacki.jpg",
}

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--sample", choices=SAMPLES, default="animals")
    args = parser.parse_args()
    agent = Agent(model="google:gemini-3.5-flash", output_schema=Classification)
    result = agent.run(
        "Label the main scene in the image.", images=[Image(url=SAMPLES[args.sample])]
    )
    result.raise_for_status()
    if not isinstance(result.content, Classification):
        raise ValueError("Expected a scene label.")
    print(args.sample, result.content.label)
